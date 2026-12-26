// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2025-2026 Epsilon Records
import assert from "node:assert/strict";
import { test } from "node:test";
import { extension, startPi } from "./real-pi.mjs";

// The most characters that each extension may add to every model request.
const LIMITS = { background: 1_300, "web-search": 500, "web-read": 500 };

async function requestSize(extensions) {
  const pi = await startPi({ extensions });
  try {
    pi.prompt("hi");
    await pi.runs(1);
    const { messages, tools } = pi.requests[0];
    // The system prompt also names Pi's temporary folder, which has a fixed length.
    return JSON.stringify(tools).length + JSON.stringify(messages[0]).length;
  } finally {
    await pi.close();
  }
}

test("the tools add little to each request", async (t) => {
  const names = Object.keys(LIMITS);
  const [none, ...sizes] = await Promise.all([
    requestSize([]),
    ...names.map((name) => requestSize([extension(name)])),
  ]);
  names.forEach((name, i) => {
    const added = sizes[i] - none;
    t.diagnostic(`${name} adds ${added} characters`);
    assert.ok(added > 0 && added <= LIMITS[name], `${name}: ${added}`);
  });
});
