// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2025-2026 Epsilon Records
// The decisions, without Pi. index.mjs connects them to Pi's virtual model API.
import {
  EVERYDAY,
  EXPECTED,
  MAX_FAILURES,
  MAX_ROUTINE_CHARS,
  MAX_TOOL_ERRORS,
  NEXT_TASK,
  RISKY,
  ROUTINE,
  SYSTEMS,
  TIERS,
} from "./rules.mjs";

export const PROVIDER = "anthropic";
const BASE_URL = "https://api.anthropic.com";
const HAIKU = 0;
const SONNET = 1;
const OPUS = TIERS.length - 1;

/** The tier a message needs, and the name of the rule that says so. Never its words. */
export function classify(text, hasImage = false) {
  for (const [name, pattern] of Object.entries(RISKY)) {
    if (pattern.test(text)) return { tier: OPUS, reason: `risky: ${name}` };
  }
  let rest = text;
  let routine;
  for (const [name, pattern] of Object.entries(ROUTINE)) {
    if (!pattern.test(rest)) continue;
    routine ??= name;
    rest = rest.replace(new RegExp(pattern, "gi"), " ");
  }
  if (EVERYDAY.test(rest)) {
    return SYSTEMS.test(text)
      ? { tier: OPUS, reason: "work on a system" }
      : { tier: SONNET, reason: "everyday" };
  }
  if (!routine || NEXT_TASK.test(rest))
    return { tier: OPUS, reason: "unclear" };
  if (hasImage || text.length > MAX_ROUTINE_CHARS)
    return { tier: SONNET, reason: `large ${routine}` };
  return { tier: HAIKU, reason: `routine: ${routine}` };
}

const blocks = ({ content }) =>
  typeof content === "string" ? [{ type: "text", text: content }] : content;

/** Everything the user wrote since the last answer. */
function newUserInput(messages) {
  const last = messages.findLastIndex(({ role }) => role === "assistant");
  const recent = messages.slice(last + 1);
  const input = recent.filter(({ role }) => role === "user").flatMap(blocks);
  return {
    text: input.flatMap((block) => block.text ?? []).join("\n"),
    hasImage: input.some(({ type }) => type === "image"),
    // The user wrote while tools were running, so the earlier task is not finished.
    steering: recent.some(({ role }) => role === "toolResult"),
    chars: JSON.stringify(recent.flatMap(blocks)).length,
  };
}

const tierOf = (model) =>
  model?.provider === PROVIDER
    ? TIERS.findIndex(({ id }) => id === model.id)
    : -1;

const promptTokens = ({ usage }) =>
  usage.input + usage.cacheRead + usage.cacheWrite;

/** Prices per million tokens for a prompt of this size. Haiku has two price levels. */
function pricesFor(cost, prompt) {
  const level = (cost.tiers ?? [])
    .filter(({ inputTokensAbove }) => prompt > inputTokensAbove)
    .sort((a, b) => b.inputTokensAbove - a.inputTokensAbove)[0];
  return level ?? cost;
}

/**
 * Estimated list price of the next message on a model: read what it has cached, write
 * the rest to its cache once, then read it all for each later request.
 */
export function messageCost(model, prompt, cached, longCache = false) {
  const price = pricesFor(model.cost, prompt);
  const write = longCache ? price.input * 2 : price.cacheWrite;
  const read = Math.min(cached, prompt);
  return (
    (read * price.cacheRead +
      (prompt - read) * write +
      (EXPECTED.requests - 1) * prompt * price.cacheRead +
      EXPECTED.outputTokens * price.output) /
    1e6
  );
}

/**
 * The cheapest tier for the next message, from the one needed upwards. A larger model
 * that still has the chat cached can cost less than a smaller one that does not. It
 * never returns a smaller tier than the one needed.
 */
export function cheapestTier(needed, messages, models, options) {
  const { now, longCache, newChars } = options;
  const answers = messages.filter(
    ({ role, usage, stopReason }) =>
      role === "assistant" && usage && !/error|aborted/.test(stopReason),
  );
  const latest = answers.at(-1);
  if (!latest) return needed;
  const prompt =
    promptTokens(latest) + latest.usage.output + Math.ceil(newChars / 4);
  const cost = (tier) => {
    const model = models[tier];
    const lifetime = model.promptCache?.[longCache ? "long" : "short"] ?? 300;
    const warm = answers.findLast(
      (answer) =>
        tierOf({ provider: answer.provider, id: answer.model }) === tier &&
        now - answer.timestamp < lifetime * 1000,
    );
    return messageCost(model, prompt, warm ? promptTokens(warm) : 0, longCache);
  };
  let best = needed;
  for (let tier = needed + 1; tier <= OPUS; tier++) {
    if (cost(tier) < cost(best)) best = tier;
  }
  return best;
}

/** Failed tool calls in a row at the end of this turn, after the first `skip` calls. */
function toolCalls(messages, skip) {
  const start = messages.findLastIndex(({ role }) => role === "user") + 1;
  const results = messages
    .slice(start)
    .filter(({ role }) => role === "toolResult");
  const lastSuccess = results.findLastIndex(({ isError }) => !isError);
  return {
    total: results.length,
    errors: results.length - Math.max(lastSuccess + 1, skip),
  };
}

/**
 * Decide on one request. `models` holds the physical model of each tier. The state is
 * { tier, reason, failures, checkedCalls }, and Pi keeps it on the session branch.
 */
export function decide(request, models, options = {}) {
  const { now = Date.now(), longCache = false } = options;
  const { messages, reason, state, failed } = request;

  // Compaction summaries carry the whole chat, risky parts included.
  if (reason === "direct") return { tier: OPUS, reason: "outside the chat" };

  if (reason === "user") {
    const input = newUserInput(messages);
    const needed = classify(input.text, input.hasImage);
    const next = { ...needed, failures: 0, checkedCalls: 0 };
    if (input.steering) {
      // Pi can be in the middle of a task that needs the larger model.
      const running = state?.tier ?? OPUS;
      return running > needed.tier
        ? { ...next, tier: running, reason: "message during a task" }
        : next;
    }
    const tier = cheapestTier(needed.tier, messages, models, {
      now,
      longCache,
      newChars: input.chars,
    });
    return tier === needed.tier
      ? next
      : { ...next, tier, reason: `${needed.reason}, but a switch costs more` };
  }

  // The virtual model was selected in the middle of a turn: nothing was decided yet.
  if (!state)
    return { tier: OPUS, reason: "unclear", failures: 0, checkedCalls: 0 };

  if (reason === "retry") {
    const failures = state.failures + 1;
    if (failures > MAX_FAILURES) {
      throw new Error(
        `claude-router: gave up after ${failures} failed requests in a row`,
      );
    }
    // Without `failed`, the router itself failed and no model is to blame.
    const tier = failed ? Math.min(state.tier + 1, OPUS) : state.tier;
    const moved = tier > state.tier ? "moved up: request failed" : state.reason;
    return { ...state, tier, failures, reason: moved };
  }

  const { total, errors } = toolCalls(messages, state.checkedCalls);
  if (state.tier < OPUS && errors >= MAX_TOOL_ERRORS) {
    return {
      tier: state.tier + 1,
      reason: "moved up: tool calls failed",
      failures: 0,
      checkedCalls: total,
    };
  }
  return state.failures ? { ...state, failures: 0 } : state;
}

/** Throw unless requests to this model use the Claude subscription sign-in. */
export async function requireSubscription(registry, model) {
  const refuse = (problem) => {
    throw new Error(
      `claude-router: ${problem}. It only uses the Claude subscription. Run /login and choose Anthropic (Claude Pro/Max).`,
    );
  };
  // `runtime` is --api-key, `environment` is ANTHROPIC_API_KEY and its relatives.
  const { source } = registry.getProviderAuthStatus(PROVIDER);
  if (source && source !== "stored")
    refuse("the Anthropic credential is an API key");
  if (!source) refuse("there is no Anthropic sign-in");
  if (!registry.isUsingOAuth(model))
    refuse("the stored Anthropic credential is an API key or does not work");
  const resolved = await registry.getProviderAuth(PROVIDER);
  if (resolved?.source !== "OAuth")
    refuse("the Anthropic credential is not a subscription sign-in");
  // models.json can add headers, and one of these would replace the sign-in.
  const { headers } = await registry.getApiKeyAndHeaders(model);
  if (
    Object.keys(headers ?? {}).some((name) =>
      /^(x-api-key|authorization)$/i.test(name),
    )
  )
    refuse("a header in models.json replaces the sign-in");
  const url = resolved.auth.baseUrl ?? model.baseUrl;
  if (model.provider !== PROVIDER || url !== BASE_URL)
    refuse("Anthropic requests are redirected to another address");
}

/** The physical model of each tier, from Pi's own registry. */
export function findModels(registry) {
  return TIERS.map(({ id }) => {
    const model = registry.find(PROVIDER, id);
    if (!model)
      throw new Error(`claude-router: Pi has no model ${PROVIDER}/${id}`);
    return model;
  });
}
