// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2025-2026 Epsilon Records
// Pi extension: the virtual model claude-router/auto. See README.md.
import { appendFileSync } from "node:fs";
import process from "node:process";
import { decide, findModels, requireSubscription } from "./router.mjs";
import { TIERS } from "./rules.mjs";

const ROUTER = "claude-router";

/** Append one line to $CLAUDE_ROUTER_LOG. Only pass names and numbers, never text. */
function log(entry) {
  const file = process.env.CLAUDE_ROUTER_LOG;
  if (!file) return;
  const line = JSON.stringify({ time: new Date().toISOString(), ...entry });
  try {
    appendFileSync(file, `${line}\n`, { mode: 0o600 });
  } catch (error) {
    process.stderr.write(`${ROUTER}: cannot write the log: ${error.code}\n`);
  }
}

export default function (pi) {
  pi.registerVirtualModel({
    provider: ROUTER,
    id: "auto",
    name: "Claude, smallest that fits",
    thinkingLevels: ["low"],
    contextWindow: 1_000_000,
    maxTokens: 128_000,
    async route(request, ctx) {
      const models = findModels(ctx.modelRegistry);
      const state = decide(request, models, {
        longCache: process.env.PI_CACHE_RETENTION === "long",
      });
      const model = models[state.tier];
      await requireSubscription(ctx.modelRegistry, model);
      log({
        event: "decision",
        request: request.reason,
        model: model.id,
        reason: state.reason,
      });
      return {
        model,
        thinkingLevel: TIERS[state.tier].thinkingLevel,
        state,
      };
    },
  });

  pi.on("message_end", ({ message }, ctx) => {
    if (message.role !== "assistant" || ctx.model?.provider !== ROUTER) return;
    const { input, output, cacheRead, cacheWrite } = message.usage;
    log({
      event: "answer",
      model: message.model,
      stopReason: message.stopReason,
      input,
      output,
      cacheRead,
      cacheWrite,
    });
  });
}
