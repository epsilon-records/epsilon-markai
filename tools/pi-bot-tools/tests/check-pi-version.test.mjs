// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2025-2026 Epsilon Records
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdtempSync, readdirSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import process from "node:process";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const command = fileURLToPath(
  new URL("../check-pi-version.mjs", import.meta.url),
);

test("the version check refuses anything but one exact version", () => {
  const home = mkdtempSync(join(tmpdir(), "pi-bot-tools-home-"));
  try {
    for (const args of [
      ...["", "latest", "1", "1.11", "^1.11.0", "~1.11.0", "1.x", ">=1.11.0"],
      ...["1.11.0 || 1.10.0", "v1.11.0", "1.11.0\n", "../pi", "/tmp/pi.tgz"],
      ...["https://example.com/pi.tgz", "npm:pi@1.11.0", "--help", "1.11.0-"],
      ["1.11.0", "1.10.0"],
    ].map((arg) => [arg].flat())) {
      const { status, stderr } = spawnSync(
        process.execPath,
        [command, ...args],
        { encoding: "utf8", env: { PATH: "", HOME: home } },
      );
      assert.equal(status, 1, String(args));
      assert.match(stderr, /^FAILED: Give one exact version/, String(args));
    }
    // It stopped before it made a folder or ran npm.
    assert.deepEqual(readdirSync(home), []);
  } finally {
    rmSync(home, { recursive: true, force: true });
  }
});
