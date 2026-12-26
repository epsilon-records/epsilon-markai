// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2025-2026 Epsilon Records
// Pi extension: the web_search tool. See README.md.
import { backend } from "./lib/search.mjs";
import { untrusted } from "./lib/untrusted.mjs";

const RESULTS = 8;
const SNIPPET_CHARS = 300;

const short = (text, limit) => {
  const flat = text.replace(/\s+/g, " ").trim();
  return flat.length > limit ? `${flat.slice(0, limit)}…` : flat;
};

export default function (pi) {
  pi.registerTool({
    name: "web_search",
    label: "Web search",
    description:
      "Search the public web. Returns titles, URLs and snippets. The query goes to an outside service, so leave out private details.",
    promptSnippet: "Search the web",
    parameters: {
      type: "object",
      properties: { query: { type: "string", minLength: 1, maxLength: 500 } },
      required: ["query"],
    },
    async execute(_id, { query }, signal) {
      const found = await backend.search(query, { limit: RESULTS, signal });
      const results = found
        .slice(0, RESULTS)
        .map(({ title, url, snippet }) => ({
          title: short(title, 150),
          url: short(url, 500),
          snippet: short(snippet, SNIPPET_CHARS),
        }));
      const text = results
        .map((r, i) => `${i + 1}. ${r.title}\n${r.url}\n${r.snippet}`)
        .join("\n\n");
      return {
        content: [
          { type: "text", text: text ? untrusted(text) : "No results." },
        ],
        details: { backend: backend.name, count: results.length },
      };
    },
  });
}
