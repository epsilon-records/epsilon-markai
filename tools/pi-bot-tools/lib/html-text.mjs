// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2025-2026 Epsilon Records
// Turn HTML into readable text. One pass, so a hostile page cannot make it slow.

const SKIPPED = new Set([
  "canvas",
  "iframe",
  "noscript",
  "script",
  "style",
  "svg",
  "template",
  "textarea",
]);
const BLOCKS = new Set(
  (
    "address article aside blockquote br dd div dl dt fieldset figcaption figure footer " +
    "form h1 h2 h3 h4 h5 h6 header hr li main nav ol p pre section table tr ul"
  ).split(" "),
);
const ENTITIES = {
  amp: "&",
  apos: "'",
  bull: "•",
  copy: "©",
  euro: "€",
  gt: ">",
  hellip: "…",
  laquo: "«",
  ldquo: "“",
  lsquo: "‘",
  lt: "<",
  mdash: "—",
  middot: "·",
  nbsp: " ",
  ndash: "–",
  pound: "£",
  quot: '"',
  raquo: "»",
  rdquo: "”",
  reg: "®",
  rsquo: "’",
  times: "×",
  trade: "™",
};
// These start a new line, but need no empty line around them.
const LINES = new Set(["dd", "div", "dt", "li", "tr"]);
// A part of the page with less text than this is not where the page keeps its text.
const MIN_CHARS = 200;
// Later links keep only their text. Reading an address is the slowest step.
const MAX_LINKS = 5_000;

function decodeEntities(text) {
  return text.replace(
    /&(?:#(\d{1,7})|#x([\da-f]{1,6})|([a-z]{2,8}));/gi,
    (whole, decimal, hex, name) => {
      if (name) return ENTITIES[name.toLowerCase()] ?? whole;
      const code = decimal ? Number(decimal) : parseInt(hex, 16);
      return code > 0 && code <= 0x10ffff ? String.fromCodePoint(code) : "";
    },
  );
}

/** The absolute address of a link, if a reader could follow it. */
function linkTarget(tag, base) {
  const href = /\shref\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))/i.exec(tag);
  const value = decodeEntities(href?.[1] ?? href?.[2] ?? href?.[3] ?? "");
  if (!value || value.startsWith("#") || !URL.canParse(value, base)) return "";
  const url = new URL(value, base);
  return /^https?:$/.test(url.protocol) ? url.href : "";
}

function tidy(text) {
  return text
    .split("\n")
    .map((line) => line.trimEnd())
    .join("\n")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

/**
 * Return { title, text }. Links become [text](address). The text is that of <main>, or
 * else that of the page without its menus, or else all of it.
 */
export function htmlToText(html, base) {
  const all = [];
  const noMenus = [];
  const main = [];
  let title = "";
  let inMain = 0;
  let inNav = 0;
  let inPre = 0;
  let link = "";
  let links = 0;
  const write = (text) => {
    if (!text) return;
    all.push(text);
    if (inNav) return;
    noMenus.push(text);
    if (inMain) main.push(text);
  };
  const atLineStart = () => all.at(-1)?.endsWith("\n") ?? true;
  const writeText = (raw) => {
    const text = decodeEntities(raw);
    if (inPre) return write(text);
    const flat = text.replace(/\s+/g, " ");
    // No space at the start of a line.
    write(atLineStart() ? flat.trimStart() : flat);
  };

  let at = 0;
  while (at < html.length) {
    const open = html.indexOf("<", at);
    if (open < 0) {
      writeText(html.slice(at));
      break;
    }
    if (open > at) writeText(html.slice(at, open));
    if (html.startsWith("<!--", open)) {
      const end = html.indexOf("-->", open + 4);
      if (end < 0) break;
      at = end + 3;
      continue;
    }
    if (!/[a-z/!?]/i.test(html[open + 1] ?? "")) {
      writeText("<");
      at = open + 1;
      continue;
    }
    const close = html.indexOf(">", open);
    if (close < 0) break;
    const tag = html.slice(open, close + 1);
    at = close + 1;
    const [, slash, rawName] = /^<(\/?)([a-z][a-z\d-]{0,30})/i.exec(tag) ?? [];
    if (!rawName) continue;
    const name = rawName.toLowerCase();

    if (!slash && (SKIPPED.has(name) || name === "title")) {
      const end = new RegExp(`</${name}`, "gi");
      end.lastIndex = at;
      const found = end.exec(html);
      if (!found) break;
      if (name === "title") {
        title ||= decodeEntities(html.slice(at, found.index))
          .replace(/\s+/g, " ")
          .trim();
      }
      at = found.index;
      continue;
    }
    if (name === "a") {
      if (link) write(`](${link})`);
      link = slash || ++links > MAX_LINKS ? "" : linkTarget(tag, base);
      if (link) write("[");
      continue;
    }
    if (name === "main") inMain = Math.max(0, inMain + (slash ? -1 : 1));
    if (name === "nav") inNav = Math.max(0, inNav + (slash ? -1 : 1));
    if (name === "pre") inPre = Math.max(0, inPre + (slash ? -1 : 1));
    if (BLOCKS.has(name) && !(LINES.has(name) && atLineStart())) write("\n");
    if (!slash) {
      if (/^h[1-6]$/.test(name)) write(`\n${"#".repeat(Number(name[1]))} `);
      else if (name === "li") write("- ");
    }
    if (name === "td" || name === "th") write(" ");
  }
  const choices = [main, noMenus].map((part) => tidy(part.join("")));
  return {
    title,
    text:
      choices.find((text) => text.length >= MIN_CHARS) ?? tidy(all.join("")),
  };
}
