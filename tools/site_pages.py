# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""Regenerate the static pages and sitemap from tools/site/ with the standard library."""

import json
import re
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "tools" / "site"
HOME = "https://markai.tools/"
# Language: (path, Open Graph locale, name in the language itself). English stays at /.
LANGUAGES = {
    "en": ("/", "en_US", "English"),
    "nl": ("/nl/", "nl_NL", "Nederlands"),
    "de": ("/de/", "de_DE", "Deutsch"),
}


def url(lang):
    return HOME.rstrip("/") + LANGUAGES[lang][0]


ALTERNATES = [(lang, url(lang)) for lang in LANGUAGES] + [("x-default", HOME)]


def markup(lang):
    """Return the values that come from LANGUAGES rather than a catalog."""
    path, locale, _ = LANGUAGES[lang]
    locales = [f'<meta property="og:locale" content="{locale}">'] + [
        f'<meta property="og:locale:alternate" content="{other}">'
        for _, other, _ in LANGUAGES.values()
        if other != locale
    ]
    return {
        "lang": lang,
        "path": path,
        "url": url(lang),
        "languages": json.dumps(list(LANGUAGES)),
        "hreflang": "\n".join(
            f'<link rel="alternate" hreflang="{code}" href="{href}">' for code, href in ALTERNATES
        ),
        "og_locale": "\n".join(locales),
        "selector": "".join(
            f'<a href="{target}" lang="{code}" hreflang="{code}" data-lang="{code}"'
            + (' aria-current="page"' if code == lang else "")
            + f">{name}</a>"
            for code, (target, _, name) in LANGUAGES.items()
        ),
    }


def render_page(name, lang):
    messages = json.loads((SOURCE / f"messages/{lang}.json").read_text(encoding="utf-8"))
    generated = markup(lang)

    def fill(match):
        key, as_json = match.groups()
        if key in generated:
            return generated[key]
        if as_json:
            return json.dumps(messages[key], ensure_ascii=False)[1:-1].replace("<", "\\u003c")
        return escape(messages[key])

    template = (SOURCE / name).read_text(encoding="utf-8")
    return re.sub(r"\{\{(\w+)(\|json)?\}\}", fill, template)


def render_sitemap():
    links = "".join(
        f'    <xhtml:link rel="alternate" hreflang="{code}" href="{href}"/>\n'
        for code, href in ALTERNATES
    )
    urls = "".join(f"  <url>\n    <loc>{url(lang)}</loc>\n{links}  </url>\n" for lang in LANGUAGES)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"'
        ' xmlns:xhtml="http://www.w3.org/1999/xhtml">\n' + urls + "</urlset>\n"
    )


def render():
    """Map each path under website/ to its generated text."""
    files = {
        LANGUAGES[lang][0].lstrip("/") + name: render_page(name, lang)
        for lang in LANGUAGES
        for name in ("index.html", "404.html")
    }
    return {**files, "sitemap.xml": render_sitemap()}


if __name__ == "__main__":
    for name, text in render().items():
        (ROOT / "website" / name).write_text(text, encoding="utf-8")
