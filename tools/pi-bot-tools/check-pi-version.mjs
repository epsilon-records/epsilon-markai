#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2025-2026 Epsilon Records
// Test these extensions against one exact version of Pi, in a temporary folder:
//
//   node tools/pi-bot-tools/check-pi-version.mjs            the recorded version
//   node tools/pi-bot-tools/check-pi-version.mjs 1.12.0     another version
//
// It changes neither the Pi that is installed nor pi-version.txt. See README.md.
import { spawn } from "node:child_process";
import { once } from "node:events";
import {
  existsSync,
  mkdirSync,
  mkdtempSync,
  readdirSync,
  readFileSync,
  realpathSync,
  rmSync,
} from "node:fs";
import { homedir } from "node:os";
import { delimiter, dirname, join, sep } from "node:path";
import process from "node:process";

const PACKAGE = "@earendil-works/pi-coding-agent";
const STEP_MS = 5 * 60_000;
const EXACT = /^\d+\.\d+\.\d+(-[\da-z]+([.-][\da-z]+)*)?$/i;
const here = import.meta.dirname;

let folder;
let child;

/** Run a program without this shell's environment, and return its exit code and output. */
async function run(command, args, env) {
  // Its own process group, so that stop() also reaches what it starts.
  child = spawn(command, args, {
    cwd: folder,
    env,
    detached: true,
    stdio: ["ignore", "pipe", "pipe"],
  });
  const started = child;
  let output = "";
  for (const stream of [child.stdout, child.stderr]) {
    stream.setEncoding("utf8").on("data", (data) => (output += data));
  }
  const timer = setTimeout(() => {
    output += `\nStopped after ${STEP_MS / 60_000} minutes.`;
    stop(started);
  }, STEP_MS);
  try {
    const [code] = await once(started, "close");
    return { code, output };
  } finally {
    clearTimeout(timer);
    child = undefined;
  }
}

function stop(running) {
  try {
    process.kill(-running.pid, "SIGKILL");
  } catch {
    // It has ended.
  }
}

function cleanUp() {
  if (child) stop(child);
  if (folder) rmSync(folder, { recursive: true, force: true, maxRetries: 5 });
}

async function install(version, env) {
  const { code, output } = await run(
    "npm",
    [
      ...["install", "--prefix", folder, "--save-exact", "--ignore-scripts"],
      ...["--no-audit", "--no-fund", "--registry=https://registry.npmjs.org/"],
      `${PACKAGE}@${version}`,
    ],
    env,
  );
  if (code !== 0) {
    throw new Error(`npm could not install Pi ${version}:\n${output.trim()}`);
  }
  const { version: installed } = JSON.parse(
    readFileSync(join(folder, "node_modules", PACKAGE, "package.json"), "utf8"),
  );
  const reported = (await run("pi", ["--version"], env)).output.trim();
  if (installed !== version || reported !== version) {
    throw new Error(
      `Asked for Pi ${version}, but the package is ${installed} and it reports "${reported}"`,
    );
  }
}

/** Every Pi that the tests started wrote its version and path to the log. */
function checkUsed(log, version) {
  const uses = existsSync(log)
    ? readFileSync(log, "utf8").trim().split("\n").map(JSON.parse)
    : [];
  const root = realpathSync(folder) + sep;
  const wrong = uses.find(
    (use) => use.version !== version || !use.path.startsWith(root),
  );
  if (wrong) {
    throw new Error(`A test used another Pi: ${wrong.version}, ${wrong.path}`);
  }
  if (uses.length === 0) throw new Error("No test started Pi");
  return uses.length;
}

async function runTests(version, env) {
  const log = join(folder, "used.jsonl");
  const tests = readdirSync(join(here, "tests"))
    .filter((name) => name.endsWith(".test.mjs"))
    .map((name) => join(here, "tests", name));
  const { code, output } = await run(
    process.execPath,
    ["--test", "--test-reporter=tap", ...tests],
    { ...env, PI_USED_LOG: log },
  );
  const count = (name) =>
    Number(new RegExp(`^# ${name} (\\d+)$`, "m").exec(output)?.[1] ?? 0);
  const [total, passed] = [count("tests"), count("pass")];
  if (code !== 0 || total === 0 || passed !== total) {
    throw new Error(
      `${passed} of ${total} tests passed, ${count("skipped")} skipped:\n${output.trim()}`,
    );
  }
  return { passed, starts: checkUsed(log, version) };
}

async function main(args) {
  const recorded = readFileSync(join(here, "pi-version.txt"), "utf8").trim();
  const version = args[0] ?? recorded;
  if (args.length > 1 || !EXACT.test(version)) {
    throw new Error(
      `Give one exact version, such as ${recorded}. No range, tag, URL or path.`,
    );
  }
  const parent = join(homedir(), ".cache", "agent", "tmp");
  mkdirSync(parent, { recursive: true, mode: 0o700 });
  folder = mkdtempSync(join(parent, "pi-version-check-"));
  const temporary = join(folder, "tmp");
  mkdirSync(temporary);
  // Nothing else is passed on, so no key or setting of this user reaches npm or Pi.
  const env = {
    PATH: [
      join(folder, "node_modules", ".bin"),
      dirname(process.execPath),
      "/usr/local/bin",
      "/usr/bin",
      "/bin",
    ].join(delimiter),
    HOME: folder,
    TMPDIR: temporary,
    PI_CODING_AGENT_DIR: join(folder, "agent"),
    PI_OFFLINE: "1",
  };
  console.log(`Installing Pi ${version} in a temporary folder.`);
  await install(version, env);
  console.log("Running the extension tests against it.");
  const { passed, starts } = await runTests(version, env);
  console.log(
    `PASSED: all ${passed} tests passed on Pi ${version}. ` +
      `They started Pi ${starts} times, always this copy.`,
  );
}

for (const [signal, code] of [
  ["SIGHUP", 129],
  ["SIGINT", 130],
  ["SIGTERM", 143],
]) {
  process.on(signal, () => {
    cleanUp();
    process.exit(code);
  });
}

try {
  await main(process.argv.slice(2));
} catch (error) {
  console.error(`FAILED: ${error.message}`);
  process.exitCode = 1;
} finally {
  cleanUp();
}
