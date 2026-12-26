// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2025-2026 Epsilon Records
// Offline: no network, no credentials, no Pi.
import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, rmSync, statSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import process from "node:process";
import { test } from "node:test";
import extension from "../index.mjs";
import {
  cheapestTier,
  classify,
  decide,
  findModels,
  messageCost,
  requireSubscription,
} from "../router.mjs";
import { MAX_ROUTINE_CHARS, TIERS } from "../rules.mjs";

const [HAIKU, SONNET, OPUS] = [0, 1, 2];
const NOW = 1_800_000_000_000;

// List prices on 2026-12-24, as in Pi 1.11.0's catalog.
const model = (id, input, output, cacheRead, cacheWrite, tiers) => ({
  id,
  provider: "anthropic",
  baseUrl: "https://api.anthropic.com",
  cost: { input, output, cacheRead, cacheWrite, tiers },
  promptCache: { short: 300, long: 3600 },
});
const MODELS = [
  model("claude-haiku-5-5", 0.1, 0.5, 0.01, 0.125, [
    {
      inputTokensAbove: 100_000,
      input: 0.5,
      output: 2.5,
      cacheRead: 0.05,
      cacheWrite: 0.625,
    },
  ]),
  model("claude-sonnet-5-6", 2, 10, 0.1, 2.5),
  model("claude-opus-5-6", 4, 20, 0.2, 5),
];

const user = (content) => ({ role: "user", content });
const tool = (isError = false) => ({
  role: "toolResult",
  toolName: "bash",
  isError,
  content: [{ type: "text", text: "output" }],
});
const answer = (tier, prompt, { age = 10, stopReason = "stop" } = {}) => ({
  role: "assistant",
  provider: "anthropic",
  model: TIERS[tier].id,
  stopReason,
  timestamp: NOW - age * 1000,
  content: [],
  usage: { input: 0, output: 0, cacheRead: prompt, cacheWrite: 0 },
});
const run = (request) =>
  decide({ reason: "user", ...request }, MODELS, { now: NOW });
/** A new user message in a chat that a tier has been answering. */
const chat = (tier, prompt, text, options) =>
  run({
    messages: [user("Hello"), answer(tier, prompt, options), user(text)],
  });

const expectTier = (tier, texts) => {
  for (const text of texts) {
    assert.equal(
      classify(text).tier,
      tier,
      `${text}: ${classify(text).reason}`,
    );
  }
};

test("Haiku gets notices, status mail, lookups, filing and summaries", () => {
  expectTier(HAIKU, [
    "Write a short status mail: the backup finished at 03:00.",
    "Send a reminder that the office is closed on Friday.",
    "Look up the opening hours in hours.txt.",
    "How many lines does notes.txt have?",
    "File this under Travel, Office or Music.",
    "Label the message as spam or not spam.",
    "Summarize the notes below in two sentences.",
    "Give me a quick recap.",
  ]);
});

test("Sonnet gets everyday work", () => {
  expectTier(SONNET, [
    "Translate this paragraph to Dutch.",
    "Draft a reply to the venue about the stage size.",
    "Fix the typos in README.md.",
    "Compare these two hotels.",
    "Write a script that renames photos by date.",
  ]);
});

test("Opus gets risky and hard work", () => {
  expectTier(OPUS, [
    "Delete the old backups.",
    "Clean up the folder.",
    "Run rm -rf on the cache.",
    "Merge the branch.",
    "Push it.",
    "Deploy the site.",
    "Rotate the API key.",
    "Give Sam permission to read the folder.",
    "Pay the invoice.",
    "Is $40 right?",
    "Debug the race condition.",
    "Refactor the parser.",
    "It is somehow slower, write down why.",
    "test_split.py fails. Find out why and fix it.",
    "Make the sync safe when two workers write at the same time.",
    "Summarize the plan and then ship it.",
    "Rows are wrong. Sort it out.",
  ]);
});

test("Opus gets everyday work on a system, but Haiku may mention one", () => {
  expectTier(OPUS, [
    "Rewrite the scheduler so jobs never run twice.",
    "Add a retry to the importer.",
  ]);
  expectTier(HAIKU, ["Send a notice that the server is back."]);
});

test("Opus gets anything unclear", () => {
  expectTier(OPUS, ["", "ok", "Yes, go ahead.", "Doe het maar.", "Hmm?"]);
  // Verbs that say nothing about risk need a harmless object.
  expectTier(OPUS, [
    "Fix it.",
    "Make checkout faster.",
    "Add Kim to the owners group.",
    "Change the retention so old recordings go after 7 days.",
    "Write to all fans that the show is off.",
  ]);
});

test("one risky word in a short routine message is enough", () => {
  expectTier(OPUS, [
    "Summarize this, then delete it.",
    "Quick status: did you merge it?",
    "Look up the password.",
    "Send a notice that the refund is out.",
    "DELETE the summary",
  ]);
});

test("when signals conflict, the larger model wins", () => {
  expectTier(SONNET, ["Summarize this and draft a reply to it."]);
  expectTier(OPUS, [
    "Translate this and pay the invoice.",
    "Look up the date and restart the machine.",
    "Look up the date, then call Eva.",
  ]);
});

test("ordinary words that contain a risky word stay cheap", () => {
  expectTier(HAIKU, ["Summarize the author biography about skills."]);
});

test("routine work with a lot of text or a picture goes to Sonnet", () => {
  const long = `Summarize this: ${"la ".repeat(MAX_ROUTINE_CHARS / 3)}`;
  assert.equal(classify(long).tier, SONNET);
  assert.equal(classify("Summarize this.", true).tier, SONNET);
});

test("the reason names the rule and never quotes the message", () => {
  assert.equal(classify("Delete invoice 8841").reason, "risky: delete");
});

test("the model stays for the tool steps that follow", () => {
  const messages = [user("Look up the date in notes.txt.")];
  const first = run({ messages });
  assert.equal(first.tier, HAIKU);
  // The tool output is risky wording, but the user did not write it.
  messages.push(answer(HAIKU, 5000, { stopReason: "toolUse" }));
  messages.push({ ...tool(), content: "delete the production database" });
  const second = run({ reason: "continuation", messages, state: first });
  assert.equal(second, first);
});

test("a tool step without a decision goes to Opus", () => {
  assert.equal(run({ reason: "continuation", messages: [] }).tier, OPUS);
});

test("a message sent during a task can move up but not down", () => {
  const during = (tier, text) =>
    run({
      messages: [
        user("Start"),
        answer(tier, 5000, { stopReason: "toolUse" }),
        tool(),
        user(text),
      ],
      state: { tier, reason: "", failures: 0, checkedCalls: 0 },
    });
  assert.equal(during(OPUS, "Summarize it too.").tier, OPUS);
  assert.equal(during(HAIKU, "Delete it too.").tier, OPUS);
});

test("a failed request moves up one model, and the router gives up in the end", () => {
  const messages = [user("Look up the date.")];
  let state = run({ messages });
  const tiers = [state.tier];
  for (let i = 0; i < 3; i++) {
    const failed = { model: MODELS[state.tier], message: {} };
    state = run({ reason: "retry", messages, state, failed });
    tiers.push(state.tier);
  }
  assert.deepEqual(tiers, [HAIKU, SONNET, OPUS, OPUS]);
  const failed = { model: MODELS[OPUS], message: {} };
  assert.throws(
    () => run({ reason: "retry", messages, state, failed }),
    /gave up after 4/,
  );
});

test("an answer resets the count of failures, and the larger model stays", () => {
  const state = { tier: SONNET, reason: "", failures: 2, checkedCalls: 0 };
  const next = run({ reason: "continuation", messages: [], state });
  assert.deepEqual([next.tier, next.failures], [SONNET, 0]);
});

test("three failed tool calls in a row move up one model", () => {
  let state = run({ messages: [user("Look up the date.")] });
  const step = (...results) => {
    const messages = [user("Look up the date."), ...results.map(tool)];
    state = run({ reason: "continuation", messages, state });
    return state.tier;
  };
  assert.equal(step(true, true), HAIKU);
  assert.equal(step(true, true, false, true, true), HAIKU);
  assert.equal(step(true, true, false, true, true, true), SONNET);
  // The same failures do not count twice.
  assert.equal(step(true, true, false, true, true, true, true), SONNET);
  const six = [true, true, false, true, true, true, true, true, true];
  assert.equal(step(...six), OPUS);
  assert.equal(step(...six, true, true, true), OPUS);
});

test("requests outside the chat go to Opus", () => {
  assert.equal(run({ reason: "direct", messages: [] }).tier, OPUS);
});

test("a switch from Opus to Sonnet has to pay for its new cache", () => {
  const text = "Translate this to Dutch.";
  assert.equal(chat(OPUS, 1000, text).tier, SONNET);
  const long = chat(OPUS, 60_000, text);
  assert.equal(long.tier, OPUS);
  assert.match(long.reason, /switch costs more/);
});

test("without a warm cache a switch down is always cheaper", () => {
  const text = "Translate this to Dutch.";
  assert.equal(chat(OPUS, 60_000, text, { age: 301 }).tier, SONNET);
});

test("Haiku writes its cache for less than Opus reads its own", () => {
  const text = "Summarize this.";
  assert.equal(chat(OPUS, 90_000, text).tier, HAIKU);
  // Above 100,000 tokens Haiku costs five times as much.
  assert.equal(chat(OPUS, 150_000, text).tier, OPUS);
});

test("a model that still has the chat cached is cheap to go back to", () => {
  const messages = [
    user("a"),
    answer(SONNET, 60_000, { age: 60 }),
    user("b"),
    answer(OPUS, 61_000),
    user("Translate this."),
  ];
  assert.equal(run({ messages }).tier, SONNET);
});

test("after a Haiku answer, a warm Opus beats a cold Sonnet", () => {
  const messages = [
    user("a"),
    answer(OPUS, 17_000, { age: 20 }),
    user("b"),
    answer(HAIKU, 17_200),
    user("Translate this."),
  ];
  assert.equal(run({ messages }).tier, OPUS);
  messages[1].timestamp = NOW - 301_000;
  assert.equal(run({ messages }).tier, SONNET);
});

test("the cost rule never picks a smaller model than the message needs", () => {
  const texts = ["Delete it.", "Go ahead.", "Translate this.", "Summarize it."];
  for (const text of texts) {
    for (const tier of [HAIKU, SONNET, OPUS]) {
      for (const prompt of [100, 5000, 99_000, 101_000, 900_000]) {
        for (const age of [1, 299, 301]) {
          const chosen = chat(tier, prompt, text, { age }).tier;
          assert.ok(chosen >= classify(text).tier, `${text} ${prompt} ${age}`);
        }
      }
    }
  }
});

test("another Claude model before the router does not count as a cache", () => {
  const messages = [answer(OPUS, 60_000), user("Translate this.")];
  messages[0].model = "claude-fable-5-2";
  assert.equal(run({ messages }).tier, SONNET);
});

test("costs use list prices, and one-hour caches cost more to write", () => {
  // One write of 10,000 tokens, one read of them, 400 tokens of output.
  assert.equal(
    messageCost(MODELS[OPUS], 10_000, 0).toFixed(4),
    (0.05 + 0.002 + 0.008).toFixed(4),
  );
  assert.ok(
    messageCost(MODELS[OPUS], 10_000, 0, true) >
      messageCost(MODELS[OPUS], 10_000, 0),
  );
  const options = { now: NOW, longCache: false, newChars: 0 };
  assert.equal(cheapestTier(HAIKU, [], MODELS, options), HAIKU);
});

/** Pi's registry with one kind of Anthropic credential. */
const registry = ({
  status = "stored",
  oauth = true,
  source = "OAuth",
  baseUrl,
  headers,
  models = MODELS,
} = {}) => ({
  find: (provider, id) =>
    provider === "anthropic" ? models.find((m) => m.id === id) : undefined,
  getProviderAuthStatus: () => ({ source: status }),
  isUsingOAuth: () => oauth,
  getProviderAuth: async () =>
    source && { source, auth: { apiKey: "test-credential", baseUrl } },
  getApiKeyAndHeaders: async () => ({ ok: true, headers }),
});

test("the subscription sign-in is accepted", async () => {
  await requireSubscription(registry(), MODELS[OPUS]);
});

test("API keys, no sign-in and other addresses are refused", async () => {
  const cases = [
    [{ status: "runtime", oauth: false }, /is an API key/],
    [{ status: "environment", oauth: false }, /is an API key/],
    [{ status: "models_json_key", oauth: false }, /is an API key/],
    [{ status: undefined, oauth: false }, /no Anthropic sign-in/],
    [{ oauth: false }, /is an API key/],
    [{ source: "stored credential" }, /not a subscription/],
    [{ source: undefined }, /not a subscription/],
    [{ baseUrl: "https://proxy.example" }, /another address/],
    [{ headers: { "X-Api-Key": "test-credential" } }, /header in models.json/],
  ];
  for (const [credential, message] of cases) {
    // An undefined status must not fall back to the default.
    const fake = registry(credential);
    if ("status" in credential)
      fake.getProviderAuthStatus = () => ({ source: credential.status });
    if ("source" in credential && !credential.source)
      fake.getProviderAuth = async () => undefined;
    await assert.rejects(requireSubscription(fake, MODELS[OPUS]), (error) => {
      assert.match(error.message, message);
      assert.doesNotMatch(error.message, /test-credential/);
      return true;
    });
  }
});

test("models of other providers are refused", async () => {
  const other = { ...MODELS[OPUS], provider: "openrouter" };
  await assert.rejects(requireSubscription(registry(), other));
  const moved = { ...MODELS[OPUS], baseUrl: "https://openrouter.ai/api" };
  await assert.rejects(requireSubscription(registry(), moved));
});

test("a model missing from Pi's registry is an error", () => {
  const models = MODELS.slice(1);
  assert.throws(
    () => findModels(registry({ models })),
    /no model anthropic\/claude-haiku-5-5/,
  );
});

/** Load the extension into a stand-in for Pi. */
function load() {
  const loaded = { handlers: {} };
  extension({
    registerVirtualModel: (definition) => (loaded.model = definition),
    on: (event, handler) => (loaded.handlers[event] = handler),
  });
  return loaded;
}

test("Pi gets the physical model at low effort, or an error", async () => {
  const { model: auto } = load();
  assert.equal(`${auto.provider}/${auto.id}`, "claude-router/auto");
  const request = { reason: "user", messages: [user("Delete the folder.")] };
  const route = await auto.route(request, { modelRegistry: registry() });
  assert.equal(route.model, MODELS[OPUS]);
  assert.equal(route.thinkingLevel, "low");
  const apiKey = registry({ oauth: false });
  await assert.rejects(auto.route(request, { modelRegistry: apiKey }));
});

test("the log has the decision and tokens, but no text", async (t) => {
  const folder = mkdtempSync(join(tmpdir(), "claude-router-"));
  const file = join(folder, "log.jsonl");
  process.env.CLAUDE_ROUTER_LOG = file;
  t.after(() => {
    delete process.env.CLAUDE_ROUTER_LOG;
    rmSync(folder, { recursive: true });
  });
  const { model: auto, handlers } = load();
  const messages = [user("Summarize the zebra notes.")];
  await auto.route({ reason: "user", messages }, { modelRegistry: registry() });
  const message = {
    ...answer(HAIKU, 1200),
    content: [{ type: "text", text: "zebra" }],
    errorMessage: "zebra",
  };
  handlers.message_end({ message }, { model: { provider: "claude-router" } });
  // Bots on a model of their own are none of the router's business.
  handlers.message_end({ message }, { model: MODELS[HAIKU] });

  const log = readFileSync(file, "utf8");
  assert.doesNotMatch(log, /zebra|test-credential/);
  const [decision, tokens, ...rest] = log.trim().split("\n").map(JSON.parse);
  assert.equal(rest.length, 0);
  assert.equal(decision.model, "claude-haiku-5-5");
  assert.equal(decision.reason, "routine: summary");
  assert.equal(tokens.cacheRead, 1200);
  assert.equal(statSync(file).mode & 0o777, 0o600);
});
