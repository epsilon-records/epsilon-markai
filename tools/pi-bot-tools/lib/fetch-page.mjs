// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2025-2026 Epsilon Records
// Read one public page over HTTP(S), with address, redirect, size and time limits.
import { Buffer } from "node:buffer";
import { lookup as dnsLookup } from "node:dns";
import http from "node:http";
import https from "node:https";
import { isIP } from "node:net";
import { createBrotliDecompress, createGunzip, createInflate } from "node:zlib";
import { isPublicAddress } from "./public-address.mjs";

const MAX_BYTES = 2 * 1024 * 1024;
const TIMEOUT_MS = 20_000;
const MAX_REDIRECTS = 5;
const TEXT_TYPE =
  /^(text\/|application\/(json|xml|javascript|yaml|x-yaml|x-ndjson)$|application\/[\w.-]+\+(json|xml)$)/;
const DECODERS = {
  gzip: createGunzip,
  "x-gzip": createGunzip,
  deflate: createInflate,
  br: createBrotliDecompress,
};

/** Parse a URL and refuse what no public page needs. */
function parseUrl(text, base) {
  let url;
  try {
    url = new URL(text, base);
  } catch {
    throw new Error(`Not a valid URL: ${text}`);
  }
  if (url.protocol !== "http:" && url.protocol !== "https:") {
    throw new Error(
      `Only http and https URLs can be read, not ${url.protocol}`,
    );
  }
  if (url.username || url.password) {
    throw new Error("URLs with a user name or password are refused");
  }
  url.hash = "";
  return url;
}

function refuse(host) {
  return new Error(
    `Refused: ${host} is not a public address (loopback, private, link-local or metadata)`,
  );
}

/** One request. The connection uses the very addresses that were checked. */
function request(url, { signal, lookup, isAllowed }) {
  const host = url.hostname.replace(/^\[|\]$/g, "");
  // Node does not call lookup for a literal address.
  if (isIP(host) && !isAllowed(host)) return Promise.reject(refuse(host));
  const checkedLookup = (name, options, done) => {
    lookup(name, { ...options, all: true }, (error, addresses) => {
      if (error) return done(error);
      if (!addresses.length || !addresses.every((a) => isAllowed(a.address))) {
        return done(refuse(name));
      }
      if (options.all) return done(null, addresses);
      done(null, addresses[0].address, addresses[0].family);
    });
  };
  const client = url.protocol === "https:" ? https : http;
  return new Promise((resolve, reject) => {
    client
      .get(url, {
        // No shared connections and no proxy, which would skip the check.
        agent: false,
        lookup: checkedLookup,
        signal,
        headers: {
          accept: "text/html,text/plain,application/json;q=0.9,*/*;q=0.5",
          "accept-encoding": "gzip, deflate, br",
          "user-agent": "Mozilla/5.0 (compatible; pi-web-read/1.0)",
        },
      })
      .on("response", resolve)
      .on("error", reject);
  });
}

/** Read at most maxBytes, counted after decompression. */
async function readBody(response, maxBytes) {
  const encoding = (response.headers["content-encoding"] ?? "identity")
    .trim()
    .toLowerCase();
  let stream = response;
  if (encoding !== "identity") {
    const decoder = DECODERS[encoding];
    if (!decoder) throw new Error(`Unsupported content encoding: ${encoding}`);
    stream = response.pipe(decoder());
    response.on("error", (error) => stream.destroy(error));
  }
  const chunks = [];
  let size = 0;
  try {
    for await (const chunk of stream) {
      chunks.push(chunk);
      size += chunk.length;
      if (size > maxBytes) break;
    }
  } finally {
    response.destroy();
  }
  return {
    body: Buffer.concat(chunks).subarray(0, maxBytes),
    cut: size > maxBytes,
  };
}

function decode(body, contentType) {
  const charset =
    /charset=["']?([\w-]+)/i.exec(contentType)?.[1] ??
    /<meta[^>]{0,200}charset=["']?([\w-]+)/i.exec(
      body.subarray(0, 2048).toString("latin1"),
    )?.[1] ??
    "utf-8";
  try {
    return new TextDecoder(charset).decode(body);
  } catch {
    return new TextDecoder().decode(body);
  }
}

/**
 * Fetch a page and return { url, type, text, cut }. `url` is the address after
 * redirects, and `cut` says that the page was larger than the limit. The tests
 * replace the last options.
 */
export async function fetchPage(
  address,
  {
    signal,
    maxBytes = MAX_BYTES,
    timeoutMs = TIMEOUT_MS,
    lookup = dnsLookup,
    isAllowed = isPublicAddress,
  } = {},
) {
  // One deadline for the name lookups, all redirects and the body.
  const deadline = AbortSignal.timeout(timeoutMs);
  const either = signal ? AbortSignal.any([signal, deadline]) : deadline;
  try {
    let url = parseUrl(address);
    for (let redirects = 0; ; redirects++) {
      const response = await request(url, {
        signal: either,
        lookup,
        isAllowed,
      });
      // An error after the headers, such as the deadline, must not crash Pi.
      response.on("error", () => {});
      const { statusCode, headers } = response;
      if (statusCode >= 300 && statusCode < 400 && headers.location) {
        response.destroy();
        if (redirects === MAX_REDIRECTS) throw new Error("Too many redirects");
        url = parseUrl(headers.location, url);
        continue;
      }
      if (statusCode < 200 || statusCode >= 300) {
        response.destroy();
        throw new Error(`The server answered HTTP ${statusCode} for ${url}`);
      }
      const contentType = headers["content-type"] ?? "text/plain";
      const type = contentType.split(";")[0].trim().toLowerCase();
      if (!TEXT_TYPE.test(type)) {
        response.destroy();
        throw new Error(`Not a text page: ${url} is ${type}`);
      }
      const { body, cut } = await readBody(response, maxBytes);
      return { url: url.href, type, text: decode(body, contentType), cut };
    }
  } catch (error) {
    if (signal?.aborted) throw new Error("Cancelled", { cause: error });
    if (deadline.aborted) {
      throw new Error(`No complete answer within ${timeoutMs / 1000} seconds`, {
        cause: error,
      });
    }
    throw error;
  }
}
