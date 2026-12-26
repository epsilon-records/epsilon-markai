// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2025-2026 Epsilon Records
// Search backends. Each has a name and search(query, { limit, signal }), which returns
// [{ title, url, snippet }]. To change the service, add one here and use it below.

const TIMEOUT_MS = 20_000;
const MAX_ANSWER_CHARS = 1_000_000;

/** Read Exa's answer: blocks of "Title:", "URL:" and "Highlights:" between "---" lines. */
export function parseExaText(text) {
  return text.split(/\n\n---\n\n(?=Title: )/).flatMap((block) => {
    const url = /^URL: (https?:\/\/\S+)$/m.exec(block)?.[1];
    if (!url) return [];
    const title = /^Title: (.*)$/m.exec(block)?.[1] ?? url;
    const start = block.indexOf("\nHighlights:\n");
    const snippet = start < 0 ? "" : block.slice(start + 13);
    return [{ title, url, snippet }];
  });
}

/** Exa's hosted server. Its docs allow search without an account, at a limited rate. */
export const exa = {
  name: "Exa",
  async search(query, { limit, signal, fetch = globalThis.fetch }) {
    const deadline = AbortSignal.timeout(TIMEOUT_MS);
    const response = await fetch("https://mcp.exa.ai/mcp", {
      method: "POST",
      redirect: "error",
      signal: signal ? AbortSignal.any([signal, deadline]) : deadline,
      headers: {
        "content-type": "application/json",
        accept: "application/json, text/event-stream",
        "user-agent": "pi-web-search/1.0",
      },
      body: JSON.stringify({
        jsonrpc: "2.0",
        id: 1,
        method: "tools/call",
        params: {
          name: "web_search_exa",
          arguments: { query, objective: query, numResults: limit },
        },
      }),
    });
    if (response.status === 429) {
      throw new Error(
        "The free search limit is reached. Wait a few minutes, or read a known page.",
      );
    }
    if (!response.ok) throw new Error(`Exa answered HTTP ${response.status}`);
    const answer = (await response.text()).slice(0, MAX_ANSWER_CHARS);
    // The answer is JSON, or one server-sent event that holds it.
    const json = /^data: (.*)$/m.exec(answer)?.[1] ?? answer;
    let message;
    try {
      message = JSON.parse(json);
    } catch {
      throw new Error("Exa sent an answer that is not JSON");
    }
    const text = message.result?.content?.[0]?.text ?? "";
    if (message.error || message.result?.isError) {
      const reason = message.error?.message ?? text;
      throw new Error(`Exa refused the search: ${reason.slice(0, 300)}`);
    }
    return parseExaText(text);
  },
};

export const backend = exa;
