// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2025-2026 Epsilon Records
// Find and stop a job's processes, also those that left its process group.
import { spawn } from "node:child_process";
import { readdirSync, readFileSync } from "node:fs";
import process from "node:process";

/** Kill every process whose environment holds the marker. Only Linux has /proc. */
export function killMarked(marker) {
  // Again until none is left, because a process can start another one meanwhile.
  for (let round = 0; round < 5; round++) {
    let found = false;
    let names;
    try {
      names = readdirSync("/proc");
    } catch {
      return;
    }
    for (const pid of names) {
      if (!/^\d+$/.test(pid) || Number(pid) === process.pid) continue;
      try {
        if (!readFileSync(`/proc/${pid}/environ`).includes(marker)) continue;
        process.kill(Number(pid), "SIGKILL");
        found = true;
      } catch {
        // Another user's process, or one that just ended.
      }
    }
    if (!found) return;
  }
}

// Waits until its input closes, which happens however Pi ends. Then it does what
// killMarked does, and removes the logs.
const GUARD = `
cat >/dev/null
for round in 1 2 3; do
  grep -lsF -- "$1" /proc/[0-9]*/environ | while IFS=/ read -r _ _ pid _; do
    kill -9 "$pid"
  done
done
rm -rf -- "$2"
`;

/** Start a small shell that cleans up even if Pi is killed. Returns a function to end it. */
export function startGuard(marker, folder) {
  const guard = spawn("/bin/sh", ["-c", GUARD, "sh", marker, folder], {
    cwd: "/",
    detached: true,
    stdio: ["pipe", "ignore", "ignore"],
  });
  guard.on("error", () => {});
  guard.stdin.on("error", () => {});
  // Do not keep Pi running for it.
  guard.unref();
  guard.stdin.unref();
  return () => guard.stdin.end();
}
