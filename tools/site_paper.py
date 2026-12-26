# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""Render website/paper/index.html from website/paper/native-ai-ecosystem.md.

Run from the repository root:

    python3 tools/site_paper.py

The generated file is committed, like the pages from tools/site_pages.py.
The paper is English only, so it does not share the language machinery.
"""

from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "website" / "paper" / "native-ai-ecosystem.md"
TARGET = ROOT / "website" / "paper" / "index.html"
URL = "https://markai.tools/paper/"
REPO = "https://github.com/epsilon-records/markai"
TITLE = "MarkAI in the native-AI ecosystem · MarkAI"
DESCRIPTION = (
    "How Epsilon uses MarkAI, the instruction markup for Markdown, across "
    "EpsilonKit, Epsilon Code, Epsilon CEO and a shared model router."
)


def body():
    text = SOURCE.read_text(encoding="utf-8")
    return markdown.markdown(text, extensions=["extra", "sane_lists"])


def page(rendered):
    return f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>{TITLE}</title>
    <meta name="description" content="{DESCRIPTION}" />
    <meta name="theme-color" content="#fbf9f2" />
    <link rel="canonical" href="{URL}" />
    <meta property="og:type" content="article" />
    <meta property="og:site_name" content="MarkAI" />
    <meta property="og:url" content="{URL}" />
    <meta property="og:title" content="{TITLE}" />
    <meta property="og:description" content="{DESCRIPTION}" />
    <meta property="og:image" content="https://markai.tools/share.png" />
    <meta property="og:image:width" content="1200" />
    <meta property="og:image:height" content="630" />
    <meta property="og:image:alt" content="MarkAI — Write AI instructions in Markdown" />
    <meta name="twitter:card" content="summary_large_image" />
    <meta name="twitter:title" content="{TITLE}" />
    <meta name="twitter:description" content="{DESCRIPTION}" />
    <meta name="twitter:image" content="https://markai.tools/share.png" />
    <meta name="twitter:image:alt" content="MarkAI — Write AI instructions in Markdown" />
    <link rel="icon" href="/favicon.ico" sizes="32x32" />
    <link rel="icon" href="/mark.svg" type="image/svg+xml" />
    <link rel="apple-touch-icon" href="/apple-touch-icon.png" />
    <link rel="manifest" href="/site.webmanifest" />
    <link rel="author" href="/humans.txt" type="text/plain" />
    <link rel="stylesheet" href="/style.css" />
    <link rel="stylesheet" href="/paper/paper.css" />
  </head>
  <body>
    <a class="skip" href="#main">Skip to content</a>
    <header>
      <nav class="wrap" aria-label="Main">
        <a class="brand" href="/"
          ><img src="/mark.svg" alt="" width="34" height="34" />MarkAI</a
        ><a href="/#examples">Examples</a><a href="/#start">Quickstart</a
        ><a href="/paper/" aria-current="page">Paper</a
        ><a
          class="spec"
          href="https://github.com/epsilon-records/markai/blob/main/SPEC.md"
          hreflang="en"
          >Specification ↗</a
        ><a class="github" href="https://github.com/epsilon-records/markai"
          >GitHub ↗</a
        >
      </nav>
    </header>
    <main id="main" tabindex="-1" class="wrap paper">
{rendered}
      <hr />
      <p>
        This page is generated from
        <a href="/paper/native-ai-ecosystem.md">native-ai-ecosystem.md</a> with
        <code>python3 tools/site_paper.py</code>. The
        <a href="{REPO}">markai repository</a> is the source of truth.
      </p>
    </main>
    <footer class="wrap">
      <a class="brand" href="/"
        ><img src="/mark.svg" alt="" width="28" height="28" />MarkAI</a
      ><a
        href="https://github.com/epsilon-records/markai/blob/main/LICENSE"
        hreflang="en"
        >MIT License ↗</a
      ><a
        href="https://epsilon.fail"
        target="_blank"
        rel="noopener"
        aria-label="System status (opens in new tab)"
        >System status</a
      ><a href="https://madebyepsilon.com/">Made with ❤️ by Epsilon</a>
    </footer>
  </body>
</html>
"""


def render():
    return page(body())


if __name__ == "__main__":
    TARGET.write_text(render(), encoding="utf-8")
