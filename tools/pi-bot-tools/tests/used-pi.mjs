// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2025-2026 Epsilon Records
// Pi extension for check-pi-version.mjs. It adds nothing to the chat. It writes down
// which Pi is running, which proves that the tests did not use another one.
import { appendFileSync, realpathSync } from "node:fs";
import process from "node:process";
import { VERSION } from "@earendil-works/pi-coding-agent";

export default function () {
  const path = realpathSync(process.argv[1]);
  const line = JSON.stringify({ version: VERSION, path });
  appendFileSync(process.env.PI_USED_LOG, `${line}\n`);
}
