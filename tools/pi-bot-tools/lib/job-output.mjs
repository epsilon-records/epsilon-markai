// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2025-2026 Epsilon Records
// A job's output: all of it in a log of limited size, and the end in memory.
import { Buffer } from "node:buffer";
import { closeSync, openSync, renameSync, writeSync } from "node:fs";
import { stripVTControlCharacters } from "node:util";

const LOG_BYTES = 8 * 1024 * 1024;
const TAIL_BYTES = 64 * 1024;
const LINE_CHARS = 500;

export class JobOutput {
  #fd;
  #logged = 0;
  #chunks = [];
  #held = 0;
  total = 0;
  rotated = false;

  constructor(path, logBytes = LOG_BYTES) {
    this.path = path;
    this.logBytes = logBytes;
    this.#fd = openSync(path, "wx", 0o600);
  }

  // Writes at once: a job that prints faster than the disk then waits, instead of
  // filling Pi's memory.
  add(data) {
    this.total += data.length;
    this.#chunks.push(data);
    this.#held += data.length;
    if (this.#held > 2 * TAIL_BYTES) this.#trim();
    if (this.#fd === undefined) return;
    try {
      if (this.#logged + data.length > this.logBytes) {
        closeSync(this.#fd);
        renameSync(this.path, `${this.path}.old`);
        this.#fd = openSync(this.path, "wx", 0o600);
        this.#logged = 0;
        this.rotated = true;
      }
      writeSync(this.#fd, data);
      this.#logged += data.length;
    } catch {
      // A full disk must not stop the job or Pi. The end stays in memory.
      this.#fd = undefined;
    }
  }

  #trim() {
    // A copy, so that the larger buffer can be freed.
    const tail = Buffer.from(Buffer.concat(this.#chunks).subarray(-TAIL_BYTES));
    this.#chunks = [tail];
    this.#held = tail.length;
  }

  /** The last lines, as a terminal would show them, in at most maxChars. */
  tail(lines, maxChars) {
    this.#trim();
    const all = stripVTControlCharacters(this.#chunks[0].toString("utf8"))
      .trimEnd()
      .split("\n")
      // A progress bar redraws its line after \r.
      .map((line) => line.trimEnd().split("\r").at(-1))
      .map((line) =>
        line.length > LINE_CHARS ? `${line.slice(0, LINE_CHARS)}…` : line,
      );
    const text = all.slice(-lines).join("\n").slice(-maxChars);
    // eslint-disable-next-line no-control-regex -- binary output
    return text.replace(/[\0-\x08\x0b-\x1f\x7f]/g, "") || "(no output)";
  }

  close() {
    if (this.#fd !== undefined) closeSync(this.#fd);
    this.#fd = undefined;
  }
}
