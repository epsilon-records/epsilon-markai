// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2025-2026 Epsilon Records
// Pi extension: the web_read tool. See README.md.
import { fetchPage } from "./lib/fetch-page.mjs";
import { htmlToText } from "./lib/html-text.mjs";
import { clean, untrusted } from "./lib/untrusted.mjs";

const PAGE_CHARS = 20_000;

/** The part of a page that one call returns. */
export function pagePart({ url, type, text, cut }, offset = 0) {
  const isHtml = type === "text/html" || type === "application/xhtml+xml";
  const page = isHtml ? htmlToText(text, url) : { title: "", text };
  // Clean first, so that offsets count what the model sees.
  const body = clean(page.text);
  const end = Math.min(body.length, offset + PAGE_CHARS);
  const notes = [];
  if (offset >= body.length) {
    notes.push(`No text at offset ${offset}; the page has ${body.length}.`);
  } else if (end < body.length) {
    notes.push(
      `Characters ${offset} to ${end} of ${body.length}. Continue with offset ${end}.`,
    );
  }
  if (cut) notes.push("The page was too large and is cut at 2 MB.");
  const head = `${clean(url)}\n${clean(page.title).slice(0, 300)}`.trim();
  const content = untrusted(`${head}\n\n${body.slice(offset, end)}`);
  return [content, ...notes].join("\n");
}

export default function (pi) {
  pi.registerTool({
    name: "web_read",
    label: "Read web page",
    description: "Read a public web page as text. No files, PDFs or logins.",
    promptSnippet: "Read a public web page",
    parameters: {
      type: "object",
      properties: {
        url: { type: "string" },
        offset: {
          type: "integer",
          minimum: 0,
          description: "Character to continue a long page from",
        },
      },
      required: ["url"],
    },
    async execute(_id, { url, offset }, signal) {
      const page = await fetchPage(url, { signal });
      return {
        content: [{ type: "text", text: pagePart(page, offset) }],
        details: { url: page.url, type: page.type },
      };
    },
  });
}
