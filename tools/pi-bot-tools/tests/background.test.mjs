// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2025-2026 Epsilon Records
import assert from "node:assert/strict";
import {
  existsSync,
  mkdtempSync,
  readdirSync,
  readFileSync,
  rmSync,
  statSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import process from "node:process";
import { describe, test } from "node:test";
import { setTimeout as sleep } from "node:timers/promises";
import { extension, startPi, until } from "./real-pi.mjs";

const background = extension("background");
const start = (command) => ["background", { action: "start", command }];

const alive = (pid) => {
  try {
    // A zombie has ended. It only waits to be collected.
    return !/^State:\s+Z/m.test(readFileSync(`/proc/${pid}/status`, "utf8"));
  } catch {
    return false;
  }
};

const pidIn = (path) =>
  until(() => existsSync(path) && Number(readFileSync(path, "utf8")), path);

async function withPi(options, run) {
  const pi = await startPi({ extensions: [background], ...options });
  try {
    await run(pi);
  } finally {
    await pi.close();
  }
}

// Each test has its own Pi and folder.
describe("background", { concurrency: 4 }, () => {
  test("a finished job wakes the idle session with its result", async () => {
    const steps = [
      { calls: [start("sleep 1; echo all done")] },
      { text: "Started, I will wait." },
      { text: "The job is done." },
    ];
    await withPi({ steps }, async (pi) => {
      pi.prompt("go");
      await pi.runs(1);
      // The turn ended while the job was still running.
      assert.equal(pi.requests.length, 2);
      assert.match(pi.lastSent(2), /^Started bg1\. Log: /);
      // Nobody sends anything here. The next run starts by itself.
      await pi.runs(2);
      assert.equal(pi.requests.length, 3);
      assert.match(pi.lastSent(3), /Background job ended\. bg1: exit code 0/);
      assert.match(pi.lastSent(3), /\nall done$/);
    });
  });

  test("a failing job reports its exit code and its errors", async () => {
    const steps = [
      { calls: [start("sleep 0.3; echo broken >&2; exit 7")] },
      { text: "waiting" },
    ];
    await withPi({ steps }, async (pi) => {
      pi.prompt("go");
      await pi.runs(2);
      assert.match(pi.lastSent(), /bg1: exit code 7/);
      assert.match(pi.lastSent(), /\nbroken$/);
    });
  });

  test("two jobs run at once and each reports its own result", async () => {
    const steps = [
      { calls: [start("sleep 2; echo slow"), start("sleep 1; echo fast")] },
      { text: "waiting" },
    ];
    await withPi({ steps }, async (pi) => {
      pi.prompt("go");
      await pi.runs(3);
      assert.match(pi.lastSent(3), /bg2: exit code 0[^]*\nfast$/);
      assert.match(pi.lastSent(4), /bg1: exit code 0[^]*\nslow$/);
    });
  });

  test("a job that ends during a run joins that run", async () => {
    const steps = [
      { calls: [start("echo quick")] },
      { calls: [["bash", { command: "sleep 1" }]] },
      { text: "finished" },
    ];
    await withPi({ steps }, async (pi) => {
      pi.prompt("go");
      await pi.runs(1);
      assert.match(pi.allSent(3), /bg1: exit code 0[^]*\nquick/);
      await sleep(300);
      assert.equal(pi.count("agent_start"), 1);
    });
  });

  test("status shows progress, and stop ends the job without a wake", async () => {
    const steps = [
      // The second process leaves the job's process group.
      {
        calls: [
          start(
            "echo $$ > a.pid; setsid sh -c 'echo $$ > b.pid; sleep 60' & echo working; sleep 60",
          ),
        ],
      },
      { calls: [["bash", { command: "sleep 0.7" }]] },
      { calls: [["background", { action: "status", id: "bg1" }]] },
      { calls: [["background", { action: "status" }]] },
      { calls: [["background", { action: "stop", id: "bg1" }]] },
      { calls: [["background", { action: "stop", id: "bg9" }]] },
      { text: "stopped it" },
    ];
    await withPi({ steps }, async (pi) => {
      pi.prompt("go");
      const pids = [
        await pidIn(join(pi.folder, "a.pid")),
        await pidIn(join(pi.folder, "b.pid")),
      ];
      assert.deepEqual(pids.map(alive), [true, true]);
      await pi.runs(1);
      assert.match(pi.lastSent(4), /^bg1: running[^]*\nworking$/);
      assert.match(pi.lastSent(5), /^bg1: running/);
      assert.match(pi.lastSent(6), /^bg1: stopped/);
      assert.match(pi.lastSent(7), /No job bg9\. Known: bg1/);
      assert.deepEqual(pids.map(alive), [false, false]);
      await sleep(500);
      assert.equal(pi.count("agent_start"), 1);
    });
  });

  test("very large output stays small in the chat and on disk", async () => {
    // 40 MB in lines, then one line of 5 MB.
    const command =
      "yes 0123456789012345678901234567890123456789 | head -c 40000000; head -c 5000000 /dev/zero | tr '\\0' x; echo; echo the end";
    const steps = [
      { calls: [start(command)] },
      { text: "waiting" },
      { calls: [["background", { action: "status", id: "bg1" }]] },
    ];
    await withPi({ steps }, async (pi) => {
      pi.prompt("go");
      await pi.runs(2);
      assert.match(pi.lastSent(3), /bg1: exit code 0, \d+s, 45000009 bytes/);
      assert.match(pi.lastSent(3), /\nthe end$/);
      assert.ok(pi.lastSent(3).length < 5_000, `${pi.lastSent(3).length}`);
      assert.ok(pi.lastSent(4).length < 17_000, `${pi.lastSent(4).length}`);
      const logs = join(
        pi.folder,
        readdirSync(pi.folder).find((name) =>
          name.startsWith("pi-background-"),
        ),
      );
      assert.equal(statSync(logs).mode & 0o777, 0o700);
      const files = readdirSync(logs).map((name) => statSync(join(logs, name)));
      assert.equal(files.length, 2);
      for (const file of files) {
        assert.equal(file.mode & 0o777, 0o600);
        assert.ok(file.size <= 8 * 1024 * 1024);
      }
    });
  });

  test("at most 8 jobs run at once, and the last 20 ended jobs are kept", async () => {
    const steps = [];
    await withPi({ steps }, async (pi) => {
      // Let the bot make these calls, and wait until every job has reported.
      const round = async (calls, reports) => {
        steps.push({ calls });
        pi.prompt("go");
        await until(
          () =>
            pi.requests.length > 0 &&
            pi.allSent().split("Background job ended.").length - 1 ===
              reports &&
            pi.count("agent_end") === pi.count("agent_start"),
          `${reports} reports`,
        );
      };
      await round(Array(9).fill(start("sleep 0.5")), 8);
      assert.match(pi.allSent(), /8 jobs are running\. Stop one first/);
      await round(Array(8).fill(start("true")), 16);
      await round(Array(8).fill(start("true")), 24);
      steps.push({ calls: [["background", { action: "status" }]] });
      const before = pi.requests.length;
      pi.prompt("list");
      await until(() => pi.requests.length === before + 2, "the list");
      const ids = pi.lastSent().match(/^bg\d+/gm);
      assert.equal(ids.length, 20);
      assert.deepEqual([ids[0], ids.at(-1)], ["bg5", "bg24"]);
    });
  });

  // Orca closes the input first, then sends SIGTERM. SIGKILL stands for a crash.
  for (const how of ["closed input", "SIGTERM", "SIGKILL"]) {
    test(`no process or log is left after ${how}`, async () => {
      const outside = mkdtempSync(join(tmpdir(), "pi-bot-tools-pids-"));
      const file = (name) => join(outside, name);
      const steps = [
        {
          calls: [
            start(
              `echo $$ > ${file("a")}; setsid sh -c 'echo $$ > ${file("b")}; sleep 60' & sleep 60`,
            ),
            // This job ends at once, but leaves a process behind.
            start(
              `setsid sh -c 'echo $$ > ${file("c")}; sleep 60' >/dev/null 2>&1 &`,
            ),
          ],
        },
        { text: "waiting" },
      ];
      const pi = await startPi({ extensions: [background], steps });
      try {
        pi.prompt("go");
        const pids = [];
        for (const name of ["a", "b", "c"]) pids.push(await pidIn(file(name)));
        // The second job may end during the first run or after it.
        await until(
          () =>
            pi.requests.length === 3 &&
            pi.count("agent_end") === pi.count("agent_start"),
          "the second job's report",
        );
        assert.deepEqual(pids.map(alive), [true, true, true]);
        const logs = readdirSync(pi.folder).filter((name) =>
          name.startsWith("pi-background-"),
        );
        assert.equal(logs.length, 1);
        if (how === "closed input") pi.child.stdin.end();
        else pi.child.kill(how);
        await pi.exited;
        await until(() => !pids.some(alive), "the processes to end", 5_000);
        await until(
          () => !existsSync(join(pi.folder, logs[0])),
          "the logs to go",
          5_000,
        );
        // The guard process ends too. Its command line holds the log folder.
        await until(
          () =>
            !readdirSync("/proc").some((pid) => {
              try {
                return (
                  Number(pid) !== process.pid &&
                  readFileSync(`/proc/${pid}/cmdline`, "utf8").includes(logs[0])
                );
              } catch {
                return false;
              }
            }),
          "the guard to end",
          5_000,
        );
      } finally {
        await pi.close();
        rmSync(outside, { recursive: true, force: true });
      }
    });
  }

  test("a reopened chat learns that its job was stopped", async () => {
    const folder = mkdtempSync(join(tmpdir(), "pi-bot-tools-session-"));
    const session = join(folder, "chat.jsonl");
    try {
      const steps = [{ calls: [start("sleep 60")] }, { text: "waiting" }];
      await withPi({ steps, session, cwd: folder }, async (pi) => {
        pi.prompt("go");
        await pi.runs(1);
      });
      const next = [{ calls: [start("echo again")] }, { text: "waiting" }];
      await withPi({ steps: next, session, cwd: folder }, async (pi) => {
        await sleep(500);
        // The notice does not start a run by itself.
        assert.equal(pi.requests.length, 0);
        pi.prompt("hello");
        await until(() => pi.requests.length >= 2, "two requests");
        assert.match(
          pi.allSent(1),
          /were stopped, unfinished[^]*bg1: \$ sleep 60/,
        );
        assert.match(pi.allSent(2), /Started bg2/);
      });
    } finally {
      rmSync(folder, { recursive: true, force: true });
    }
  });

  test("Orca sees the running jobs in both of its signals", async () => {
    const folder = mkdtempSync(join(tmpdir(), "pi-bot-tools-orca-"));
    // Orca's own extension installs this registry. Here a small copy shows its answer.
    const bridge = join(folder, "bridge.mjs");
    writeFileSync(
      bridge,
      `const providers = new Set();
globalThis[Symbol.for("@agegr/pi-web/session-liveness/v1")] = {
  version: 1,
  register(provider) { providers.add(provider); return () => providers.delete(provider); },
};
export default (pi) => pi.registerCommand("live", {
  handler: async (_args, ctx) =>
    ctx.ui.setStatus("live", String([...providers].some((p) => p.isActive()))),
});
`,
    );
    try {
      const steps = [{ calls: [start("sleep 1.5")] }, { text: "waiting" }];
      await withPi({ steps, extensions: [bridge, background] }, async (pi) => {
        const statuses = (key) =>
          pi.events.filter((e) => e.statusKey === key).map((e) => e.statusText);
        pi.prompt("go");
        await pi.runs(1);
        pi.prompt("/live");
        await until(() => statuses("live").length === 1, "the first answer");
        await pi.runs(2);
        pi.prompt("/live");
        await until(() => statuses("live").length === 2, "the second answer");
        assert.deepEqual(statuses("live"), ["true", "false"]);
        for (const app of ["orca", "epsilonkit"]) {
          const lists = statuses(`${app}-background-commands`).map(JSON.parse);
          assert.equal(lists[0].commands[0].id, "bg1");
          assert.equal(lists[0].commands[0].state, "working");
          assert.deepEqual(lists[1], {
            commands: [],
            ended: { bg1: "completed" },
          });
        }
      });
    } finally {
      rmSync(folder, { recursive: true, force: true });
    }
  });
});
