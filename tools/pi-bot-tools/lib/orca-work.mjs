// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2025-2026 Epsilon Records
// Tell Orca that jobs are running, so that it does not stop an idle chat that waits for
// one. Orca reads two signals: a status line that lists the commands, and a shared
// registry that it asks before it stops the chat. Without Orca, neither does anything.

const REGISTRY = Symbol.for("@agegr/pi-web/session-liveness/v1");
// Orca's name for the status line, and EpsilonKit's since its rename.
const STATUS_KEYS = [
  "orca-background-commands",
  "epsilonkit-background-commands",
];

/** Ask Orca to keep this session while isActive() is true. Returns a function to undo it. */
export function holdSession(ctx, isActive) {
  const registry = globalThis[REGISTRY];
  if (registry?.version !== 1) return () => {};
  const sessionFile = ctx.sessionManager.getSessionFile();
  return registry.register({
    name: "background-jobs",
    sessionId: ctx.sessionManager.getSessionId(),
    ...(sessionFile ? { sessionFile } : {}),
    isActive,
  });
}

/** List the running jobs, and how others ended: { id: "completed" | "failed" | "aborted" }. */
export function showJobs(ctx, running, ended = {}) {
  // A terminal would show the text to the user.
  if (ctx.mode !== "rpc") return;
  const commands = running.map(({ id, command, started }) => ({
    id,
    state: "working",
    startedAt: started,
    description: command.slice(0, 200),
  }));
  const text = JSON.stringify({ commands, ended });
  for (const key of STATUS_KEYS) ctx.ui.setStatus(key, text);
}
