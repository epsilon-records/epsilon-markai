// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2025-2026 Epsilon Records
// Run the real Pi in RPC mode, as Orca does, against a scripted model on this machine.
// It uses a temporary folder for Pi's settings, so no sign-in or key is involved.
import { spawn } from "node:child_process";
import { once } from "node:events";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import http from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import process from "node:process";
import { createInterface } from "node:readline";
import { setTimeout as sleep } from "node:timers/promises";
import { fileURLToPath } from "node:url";

// check-pi-version.mjs sets this. Each Pi then writes down its version and path.
const usedLog = process.env.PI_USED_LOG;

export const extension = (name) =>
  fileURLToPath(new URL(`../${name}.mjs`, import.meta.url));

export async function until(check, what, ms = 15_000) {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    const value = await check();
    if (value) return value;
    await sleep(25);
  }
  throw new Error(`Timed out waiting for ${what}`);
}

/** Answer each request with the next scripted step: { text } or { calls: [[tool, args]] }. */
async function startModel(requests, steps) {
  const server = http.createServer(async (request, response) => {
    // Some machines run a program that sends GET / to every new port.
    if (request.method !== "POST") return response.writeHead(404).end();
    let body = "";
    try {
      for await (const chunk of request) body += chunk;
    } catch {
      return; // A test ended Pi during a request.
    }
    requests.push(JSON.parse(body));
    let step = steps.shift() ?? { text: "ok" };
    if (typeof step === "function") step = step(requests.at(-1));
    const delta = step.calls
      ? {
          tool_calls: step.calls.map(([name, args], index) => ({
            index,
            id: `call_${requests.length}_${index}`,
            type: "function",
            function: { name, arguments: JSON.stringify(args) },
          })),
        }
      : { content: step.text };
    const send = (choice) =>
      response.write(
        `data: ${JSON.stringify({ id: "x", object: "chat.completion.chunk", created: 1, model: "scripted", choices: [{ index: 0, ...choice }] })}\n\n`,
      );
    response.writeHead(200, { "content-type": "text/event-stream" });
    send({ delta: { role: "assistant", ...delta }, finish_reason: null });
    send({ delta: {}, finish_reason: step.calls ? "tool_calls" : "stop" });
    response.end("data: [DONE]\n\n");
  });
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  return server;
}

const text = (message) =>
  typeof message.content === "string"
    ? message.content
    : (message.content ?? []).map((part) => part.text ?? "").join("");

/** Start Pi with these extensions. The caller must close() it. A saved session needs a cwd that stays. */
export async function startPi({ extensions, steps = [], session, cwd, env }) {
  const folder = mkdtempSync(join(tmpdir(), "pi-bot-tools-test-"));
  const requests = [];
  const model = await startModel(requests, steps);
  writeFileSync(
    join(folder, "models.json"),
    JSON.stringify({
      providers: {
        local: {
          baseUrl: `http://127.0.0.1:${model.address().port}/v1`,
          api: "openai-completions",
          apiKey: "none",
          models: [{ id: "scripted" }],
        },
      },
    }),
  );
  // Only what Pi needs, so that no key in the environment can reach it.
  const childEnv = {
    PATH: process.env.PATH,
    HOME: folder,
    TMPDIR: folder,
    ...(usedLog ? { PI_USED_LOG: usedLog } : {}),
    ...env,
  };
  const child = spawn(
    "pi",
    [
      ...["--mode", "rpc", "--offline", "--agent-dir", folder],
      ...["--provider", "local", "--model", "scripted"],
      ...(session ? ["--session", session] : ["--no-session"]),
      ...["--no-extensions", "--no-skills", "--no-context-files"],
      ...[
        ...extensions,
        ...(usedLog
          ? [fileURLToPath(new URL("used-pi.mjs", import.meta.url))]
          : []),
      ].flatMap((path) => ["--extension", path]),
    ],
    { cwd: cwd ?? folder, env: childEnv, stdio: ["pipe", "pipe", "pipe"] },
  );
  const events = [];
  let errors = "";
  child.stderr.on("data", (data) => (errors += data));
  createInterface({ input: child.stdout }).on("line", (line) => {
    try {
      events.push(JSON.parse(line));
    } catch {
      errors += `${line}\n`;
    }
  });
  const exited = once(child, "exit");
  const send = (command) => child.stdin.write(`${JSON.stringify(command)}\n`);
  const count = (type) => events.filter((event) => event.type === type).length;
  return {
    folder,
    child,
    requests,
    events,
    send,
    count,
    errors: () => errors,
    prompt: (message) => send({ type: "prompt", message }),
    /** Wait until Pi has finished this many runs and is idle. */
    runs: (n) =>
      until(
        () => count("agent_end") >= n && count("agent_start") === n,
        `run ${n}; errors: ${errors}`,
      ),
    /** The text of the last message that the model was sent. */
    lastSent: (n = requests.length) => text(requests[n - 1].messages.at(-1)),
    allSent: (n = requests.length) =>
      requests[n - 1].messages.map(text).join("\n"),
    async close() {
      child.stdin.end();
      const timer = setTimeout(() => child.kill("SIGKILL"), 5_000);
      await exited;
      clearTimeout(timer);
      model.closeAllConnections();
      model.close();
      rmSync(folder, { recursive: true, force: true });
    },
    exited,
  };
}
