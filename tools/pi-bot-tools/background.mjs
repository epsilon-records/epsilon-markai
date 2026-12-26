// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2025-2026 Epsilon Records
// Pi extension: the background tool. See README.md.
import { randomUUID } from "node:crypto";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import process from "node:process";
import { createLocalBashOperations } from "@earendil-works/pi-coding-agent";
import { JobOutput } from "./lib/job-output.mjs";
import { holdSession, showJobs } from "./lib/orca-work.mjs";
import { killMarked, startGuard } from "./lib/processes.mjs";

const TOOL = "background";
const REPORT = "background-job";
const MAX_RUNNING = 8;
const MAX_HOURS = 12;
// Ended jobs beyond this number are forgotten, oldest first, with their logs.
const MAX_ENDED = 20;
const REPORT_LINES = 40;
const REPORT_CHARS = 4_000;
const STATUS_CHARS = 16_000;

const quote = (command) =>
  command.length > 200 ? `${command.slice(0, 200)}…` : command;

function describe(job) {
  const seconds = Math.round(((job.ended ?? Date.now()) - job.started) / 1000);
  return `${job.id}: ${job.state}, ${seconds}s, ${job.output.total} bytes of output. $ ${quote(job.command)}`;
}

/** The jobs that this chat started and never saw end, and the number of the last job. */
function readHistory(entries) {
  const open = new Map();
  let last = 0;
  for (const entry of entries) {
    const details =
      entry.type === "custom_message" && entry.customType === REPORT
        ? entry.details
        : entry.message?.toolName === TOOL
          ? entry.message.details
          : undefined;
    if (details?.started) {
      open.set(details.started, details.command);
      last = Math.max(last, Number(details.started.slice(2)));
    }
    for (const id of details?.ended ?? []) open.delete(id);
  }
  return { open, last };
}

export default function (pi) {
  const marker = `PI_BACKGROUND_SESSION=${randomUUID()}`;
  const jobs = new Map();
  const running = () => [...jobs.values()].filter((job) => !job.ended);
  let last = 0;
  let context;
  let folder;
  let endGuard;
  let release;

  function start(command, cwd) {
    if (context.mode === "print" || context.mode === "json") {
      throw new Error("This run ends with your answer. Use bash instead.");
    }
    if (running().length >= MAX_RUNNING) {
      throw new Error(`${MAX_RUNNING} jobs are running. Stop one first.`);
    }
    if (!folder) {
      folder = mkdtempSync(join(tmpdir(), "pi-background-"));
      endGuard = startGuard(marker, folder);
    }
    const id = `bg${++last}`;
    const mark = `PI_BACKGROUND_JOB=${randomUUID()}`;
    const job = {
      id,
      command,
      mark,
      state: "running",
      started: Date.now(),
      output: new JobOutput(join(folder, `${id}.log`)),
      abort: new AbortController(),
    };
    jobs.set(id, job);
    // Pi's own shell, with the user's shell settings. It gives the job a process group.
    const { shellPath, shellCommandPrefix } = pi.getSettings();
    const env = Object.fromEntries([marker, mark].map((m) => m.split("=")));
    job.done = createLocalBashOperations({ shellPath })
      .exec([shellCommandPrefix, command].filter(Boolean).join("\n"), cwd, {
        onData: (data) => job.output.add(data),
        signal: job.abort.signal,
        env: { ...process.env, ...env },
      })
      .then(
        ({ exitCode }) => (job.state = `exit code ${exitCode}`),
        (error) => {
          job.state = job.stopped ?? `failed: ${error.message}`;
        },
      )
      .then(() => finish(job));
    job.limit = setTimeout(
      () => stop(job, `stopped after ${MAX_HOURS} hours`),
      MAX_HOURS * 3_600_000,
    );
    job.limit.unref();
    showJobs(context, running());
    return job;
  }

  function stop(job, reason) {
    job.stopped = reason;
    job.abort.abort();
    killMarked(job.mark);
    return job.done;
  }

  function finish(job) {
    job.ended = Date.now();
    clearTimeout(job.limit);
    job.output.close();
    const ended = [...jobs.values()].filter((item) => item.ended);
    for (const old of ended.slice(0, -MAX_ENDED)) {
      jobs.delete(old.id);
      rmSync(old.output.path, { force: true });
      rmSync(`${old.output.path}.old`, { force: true });
    }
    // The session is gone.
    if (!context) return;
    const outcome =
      job.state === "exit code 0"
        ? "completed"
        : job.stopped
          ? "aborted"
          : "failed";
    showJobs(context, running(), { [job.id]: outcome });
    // The agent stopped it and already has the answer.
    if (job.quiet) return;
    pi.sendMessage(
      {
        customType: REPORT,
        content: `Background job ended. ${describe(job)}\nEnd of the output (log: ${job.output.path}):\n${job.output.tail(REPORT_LINES, REPORT_CHARS)}`,
        display: true,
        details: { ended: [job.id], state: job.state },
      },
      // Starts a turn in an idle chat, and joins the current one in a busy chat.
      { triggerTurn: true, deliverAs: "steer" },
    );
  }

  pi.on("session_start", (_event, ctx) => {
    context = ctx;
    release = holdSession(ctx, () => running().length > 0);
    const history = readHistory(ctx.sessionManager.getBranch());
    last = history.last;
    if (history.open.size === 0) return;
    const list = [...history.open].map(([id, cmd]) => `${id}: $ ${quote(cmd)}`);
    pi.sendMessage(
      {
        customType: REPORT,
        content: `These background jobs were stopped, unfinished, when Pi last closed:\n${list.join("\n")}`,
        display: true,
        details: { ended: [...history.open.keys()] },
      },
      { triggerTurn: false },
    );
  });

  pi.on("session_shutdown", async () => {
    const ended = running();
    context = undefined;
    release?.();
    for (const job of ended) job.abort.abort();
    // Also what a finished job left behind.
    if (folder) killMarked(marker);
    await Promise.all(ended.map((job) => job.done));
    endGuard?.();
    if (folder) rmSync(folder, { recursive: true, force: true });
    folder = endGuard = undefined;
    jobs.clear();
  });

  pi.registerTool({
    name: TOOL,
    label: "Background job",
    description:
      "Run a long shell command in the background. start returns at once, and a message with the exit code and the end of the output wakes you when it ends.",
    promptSnippet: "Run long shell commands without waiting",
    promptGuidelines: [
      "Use background instead of bash for commands that take over a minute. Then do other work or end your turn; never sleep or poll for the result.",
    ],
    parameters: {
      type: "object",
      properties: {
        action: { type: "string", enum: ["start", "status", "stop"] },
        command: { type: "string", description: "For start" },
        id: {
          type: "string",
          description: "Job, for stop and status; status without it lists all",
        },
      },
      required: ["action"],
    },
    // A job must see the files that earlier calls in the same answer wrote.
    executionMode: "sequential",
    async execute(_callId, { action, command, id }, _signal, _update, ctx) {
      const answer = (text, details = {}) => ({
        content: [{ type: "text", text }],
        details,
      });
      if (action === "start") {
        if (!command?.trim()) throw new Error("start needs a command");
        const job = start(command, ctx.cwd);
        return answer(`Started ${job.id}. Log: ${job.output.path}`, {
          started: job.id,
          command: quote(command),
        });
      }
      if (action === "status" && !id) {
        return answer(
          [...jobs.values()].map(describe).join("\n") || "No jobs.",
        );
      }
      const job = jobs.get(id);
      if (!job) {
        const known = [...jobs.keys()].join(", ") || "none";
        throw new Error(`No job ${id ?? "id given"}. Known: ${known}`);
      }
      if (action === "stop" && !job.ended) {
        job.quiet = true;
        await stop(job, "stopped");
      }
      const older = job.output.rotated ? ` and ${job.output.path}.old` : "";
      return answer(
        `${describe(job)}\nEnd of the output (log: ${job.output.path}${older}):\n${job.output.tail(200, STATUS_CHARS)}`,
        job.ended ? { ended: [job.id] } : {},
      );
    },
  });
}
