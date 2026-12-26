# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""Check the published snapshots against the Python reference parser."""

import itertools
import json
import re
import runpy
import struct
import tomllib
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.robotparser import RobotFileParser

import pytest

ROOT = Path(__file__).resolve().parents[3]
SITE = ROOT / "website"
HOME = "https://markai.tools/"
FOLDERS = {"en": "", "nl": "nl/", "de": "de/"}
LOCALES = {"en": "en_US", "nl": "nl_NL", "de": "de_DE"}
ALTERNATES = {lang: HOME + folder for lang, folder in FOLDERS.items()} | {"x-default": HOME}
PAGES = [folder + name for folder in FOLDERS.values() for name in ("index.html", "404.html")]
each_language = pytest.mark.parametrize("lang", FOLDERS)


def messages(lang):
    return json.loads((ROOT / f"tools/site/messages/{lang}.json").read_text(encoding="utf-8"))


@each_language
def test_examples_match_parser(lang):
    generator = runpy.run_path(str(ROOT / "tools/site_examples.py"))
    published = (SITE / FOLDERS[lang] / "examples.js").read_text(encoding="utf-8")
    assert published == generator["render"](lang), "Run python tools/site_examples.py"


def test_pages_match_generator():
    files = runpy.run_path(str(ROOT / "tools/site_pages.py"))["render"]()
    assert set(files) == {*PAGES, "sitemap.xml"}
    for name, text in files.items():
        assert "{{" not in text
        assert (SITE / name).read_text(encoding="utf-8") == text, "Run python tools/site_pages.py"


def test_paper_matches_generator():
    generator = runpy.run_path(str(ROOT / "tools/site_paper.py"))
    published = (SITE / "paper" / "index.html").read_text(encoding="utf-8")
    assert published == generator["render"](), "Run python3 tools/site_paper.py"


def test_paper_source_published():
    assert (SITE / "paper" / "native-ai-ecosystem.md").is_file()
    html = (SITE / "index.html").read_text(encoding="utf-8")
    assert 'href="/paper/"' in html


def test_catalogs():
    english = messages("en")
    templates = "".join(
        (ROOT / "tools/site" / name).read_text(encoding="utf-8")
        for name in ("index.html", "404.html")
    )
    used = set(re.findall(r"\{\{(\w+)", templates)) | {
        key for key in english if key.startswith("example_")
    }
    assert set(english) == used - {
        "lang",
        "languages",
        "path",
        "url",
        "hreflang",
        "og_locale",
        "selector",
    }
    for lang in FOLDERS:
        catalog = messages(lang)
        assert list(catalog) == list(english)
        for key, value in catalog.items():
            assert value.strip() == value != ""
            # Names and syntax stay as they are in every language.
            for term in (
                "MarkAI",
                "Markdown",
                "@ai:",
                "/review",
                "cmd",
                "JSON",
                "Python 3.11+",
                "Poetry",
            ):
                assert value.count(term) == english[key].count(term), (lang, key, term)


DOCS = "https://github.com/epsilon-records/markai/blob/main/"


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


class Copy(HTMLParser):
    """Collect what visitors read or hear, leaving out the language selector."""

    def __init__(self):
        super().__init__()
        self.lines, self.skip = [], None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ("script", "style") or "languages" in attrs.get("class", ""):
            self.skip = tag
        if not self.skip:
            self.lines += [attrs[key] for key in ("alt", "aria-label") if attrs.get(key)]
            if attrs.get("name") == "description":
                self.lines.append(attrs["content"])

    def handle_endtag(self, tag):
        if tag == self.skip:
            self.skip = None

    def handle_data(self, data):
        if not self.skip and data.strip():
            self.lines.append(data.strip())


def test_english_copy_is_unchanged():
    copy = Copy()
    for name in ("index.html", "404.html"):
        copy.feed((SITE / name).read_text(encoding="utf-8"))
    # Update this file only when the English copy is meant to change.
    expected = (Path(__file__).parent / "english_copy.txt").read_text(encoding="utf-8")
    assert "\n".join(copy.lines) + "\n" == expected


@each_language
def test_language_metadata(lang):
    html = (SITE / FOLDERS[lang] / "index.html").read_text(encoding="utf-8")
    page = Page()
    page.feed(html)
    assert next(a for tag, a in page.tags if tag == "html")["lang"] == lang
    links = [a for tag, a in page.tags if tag == "link"]
    assert {a["hreflang"]: a["href"] for a in links if a["rel"] == "alternate"} == ALTERNATES
    metas = [(a.get("property"), a.get("content")) for tag, a in page.tags if tag == "meta"]
    assert [value for key, value in metas if key == "og:locale"] == [LOCALES[lang]]
    assert {value for key, value in metas if key == "og:locale:alternate"} == set(
        LOCALES.values()
    ) - {LOCALES[lang]}
    choices = [a for _, a in page.tags if "data-lang" in a]
    assert [(a["data-lang"], a["lang"], a["hreflang"], a["href"]) for a in choices] == [
        (code, code, code, "/" + folder) for code, folder in FOLDERS.items()
    ]
    assert [a["data-lang"] for a in choices if a.get("aria-current") == "page"] == [lang]
    for name in ("English", "Nederlands", "Deutsch"):
        assert html.count(f">{name}</a>") == 1
    assert html.count(">Made with ❤️ by Epsilon</a>") == 1
    assert '<script src="/lang.js"></script>' in html.split("<title>")[0]
    missing = (SITE / FOLDERS[lang] / "404.html").read_text(encoding="utf-8")
    assert f'<html lang="{lang}">' in missing
    assert f'<a href="/{FOLDERS[lang]}">' in missing


def test_language_choice():
    script = (SITE / "lang.js").read_text(encoding="utf-8")
    assert "`eps_lang=${lang}; Path=/; Max-Age=31536000; SameSite=Lax${secure}`" in script
    assert 'location.protocol === "https:" ? "; Secure" : ""' in script
    assert 'localStorage.setItem("eps_lang", lang)' in script
    assert "Domain=" not in script
    assert json.loads(re.search(r"const languages = (\[.*?\]);", script).group(1)) == list(FOLDERS)
    other = (SITE / "site.js").read_text(encoding="utf-8")
    assert "document.cookie" not in other and "localStorage" not in other
    rules = [
        line.split()
        for line in (SITE / "_redirects").read_text(encoding="utf-8").splitlines()
        if line[:1] == "/"
    ]
    assert rules == [[f"/{lang}/*", f"/{lang}/404.html", "404"] for lang in FOLDERS if lang != "en"]


@each_language
def test_discovery(lang):
    home = ALTERNATES[lang]
    html = (SITE / FOLDERS[lang] / "index.html").read_text(encoding="utf-8")
    page = Page()
    page.feed(html)
    assert [a["href"] for _, a in page.tags if a.get("rel") == "canonical"] == [home]
    meta = {
        a.get("property") or a.get("name"): a["content"]
        for tag, a in page.tags
        if tag == "meta" and "content" in a
    }
    title = re.search(r"<title>(.*?)</title>", html).group(1)
    data = json.loads(
        re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.DOTALL).group(1)
    )
    assert data["@context"] == "https://schema.org"
    nodes = {node["@type"]: node for node in data["@graph"]}
    assert set(nodes) == {"WebSite", "WebPage", "Organization", "SoftwareSourceCode"}
    site, code = nodes["WebSite"], nodes["SoftwareSourceCode"]
    assert site["name"] == code["name"] == "MarkAI"
    assert site["url"] == code["url"] == HOME
    assert site["inLanguage"] == list(FOLDERS)
    webpage = nodes["WebPage"]
    assert webpage["url"] == meta["og:url"] == home
    assert webpage["inLanguage"] == lang
    assert webpage["name"] == title == messages(lang)["title"]
    assert webpage["description"] == meta["description"]
    assert webpage["isPartOf"] == {"@id": site["@id"]}
    assert site["description"] == meta["description"]
    assert code["description"] in html.split("<body>")[1]
    assert code["codeRepository"] == DOCS.split("/blob", maxsplit=1)[0]
    assert code["license"] == DOCS + "LICENSE"
    for node in (site, code):
        assert node["publisher"] == {"@id": nodes["Organization"]["@id"]}
    assert meta["twitter:card"] == "summary_large_image"
    assert meta["og:type"] == "website"
    for prefix in ("og:", "twitter:"):
        assert meta[prefix + "title"] == title
        assert meta[prefix + "description"] == meta["description"]
        assert meta[prefix + "image"] == HOME + "share.png"
        assert meta[prefix + "image:alt"]
    png = (SITE / "share.png").read_bytes()
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    assert (
        struct.unpack(">II", png[16:24])
        == tuple(int(meta["og:image:" + key]) for key in ("width", "height"))
        == (1200, 630)
    )

    robots = (SITE / "robots.txt").read_text(encoding="utf-8")
    assert "Disallow" not in robots
    assert "Sitemap: " + HOME + "sitemap.xml" in robots.splitlines()
    rules = RobotFileParser()
    rules.parse(robots.splitlines())
    named = re.findall(r"^User-agent: (.+)$", robots, re.MULTILINE)
    assert {"*", "GPTBot", "ClaudeBot", "PerplexityBot", "Google-Extended", "CCBot"} <= set(named)
    assert len(named) == len(set(named))
    assert all(rules.can_fetch(agent, HOME) for agent in named)
    ns = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
    tree = ET.parse(SITE / "sitemap.xml").getroot()  # noqa: S314 - our own file.
    assert tree.tag == ns + "urlset"
    assert [url.findtext(ns + "loc") for url in tree] == [
        HOME + folder for folder in FOLDERS.values()
    ]
    for url in tree:
        alternates = url.findall("{http://www.w3.org/1999/xhtml}link")
        assert all(link.get("rel") == "alternate" for link in alternates)
        assert {link.get("hreflang"): link.get("href") for link in alternates} == ALTERNATES
    guide = (SITE / "llms.txt").read_text(encoding="utf-8")
    assert guide.startswith("# MarkAI\n\n> ")
    links = re.findall(r"\]\((.*?)\)", guide)
    assert set(links) == {*ALTERNATES.values(), DOCS + "SPEC.md", DOCS + "tools/ma/README.md"}
    ids = {a["id"] for _, a in page.tags if "id" in a}
    for _, attrs in page.tags:
        link = attrs.get("href") or attrs.get("src")
        if not link or link in ("#", *ALTERNATES.values(), DOCS.split("/blob", maxsplit=1)[0]):
            continue
        if link.startswith("#"):
            assert link[1:] in ids
        elif link.startswith(DOCS):
            assert (ROOT / link[len(DOCS) :]).is_file()
        elif not link.startswith("https://"):
            assert link.startswith("/")
            target = SITE / link.lstrip("/")
            assert (target / "index.html" if link.endswith("/") else target).is_file()
    for link in set(links) - set(ALTERNATES.values()):
        assert (ROOT / link.removeprefix(DOCS)).is_file()


@each_language
def test_static_example(lang):
    html = (SITE / FOLDERS[lang] / "index.html").read_text(encoding="utf-8")
    first = json.loads(
        (SITE / FOLDERS[lang] / "examples.js")
        .read_text(encoding="utf-8")
        .split(" = ", 1)[1]
        .strip()
        .rstrip(";")
    )[0]
    for element, field in (
        ("input", "source"),
        ("output", "prose"),
        ("note", "note"),
        ("filename", "filename"),
    ):
        # HTML ignores a newline straight after <pre>.
        assert (
            re.search(rf'id="{element}"[^>]*>\n?(.*?)<', html, re.DOTALL).group(1) == first[field]
        )


def png_size(name):
    data = (SITE / name).read_bytes()
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    return struct.unpack(">II", data[16:24])


def test_icons_and_manifest():
    manifest = json.loads((SITE / "site.webmanifest").read_text(encoding="utf-8"))
    assert manifest["name"] == "MarkAI" and manifest["start_url"] == "/"
    for icon in manifest["icons"]:
        size = tuple(map(int, icon["sizes"].split("x")))
        assert png_size(icon["src"].lstrip("/")) == size
    assert png_size("apple-touch-icon.png") == (180, 180)
    assert (SITE / "favicon.ico").read_bytes().startswith(b"\0\0\1\0")
    for name in PAGES:
        page = Page()
        page.feed((SITE / name).read_text(encoding="utf-8"))
        colors = [a["content"] for _, a in page.tags if a.get("name") == "theme-color"]
        assert colors == [manifest["theme_color"]]


def test_humans():
    text = (SITE / "humans.txt").read_bytes().decode("utf-8")
    assert re.findall(r"^/\* (.+) \*/$", text, re.MULTILINE) == ["TEAM", "SITE"]
    team, site = text.split("/* SITE */")
    for value in ("Nathaniel Houk", "Epsilon Records", "hello@epsilonrecords.com", "MarkAI"):
        assert value in team
    assert re.search(r"^\tLast update: \d{4}/\d\d/\d\d$", site, re.MULTILINE)
    for name in PAGES:
        page = Page()
        page.feed((SITE / name).read_text(encoding="utf-8"))
        authors = [a for _, a in page.tags if a.get("rel") == "author"]
        assert authors == [{"rel": "author", "href": "/humans.txt", "type": "text/plain"}]


def test_page_structure():
    titles = []
    for name in PAGES:
        html = (SITE / name).read_text(encoding="utf-8")
        page = Page()
        page.feed(html)
        titles.append(re.search(r"<title>(.+?)</title>", html).group(1))
        names = [tag for tag, _ in page.tags]
        assert names.count("h1") == names.count("main") == 1
        levels = [int(tag[1]) for tag in names if re.fullmatch("h[1-6]", tag)]
        assert levels[0] == 1 and all(b - a <= 1 for a, b in itertools.pairwise(levels))
        for tag, attrs in page.tags:
            if tag == "img":
                assert "alt" in attrs and attrs["width"] and attrs["height"]
        robots = [a["content"] for _, a in page.tags if a.get("name") == "robots"]
        assert robots == (["noindex"] if name.endswith("404.html") else [])
        if name.endswith("index.html"):
            links = [a["href"] for tag, a in page.tags if tag == "a"]
            main = next(a for tag, a in page.tags if tag == "main")
            assert links[0] == "#" + main["id"]
    assert len(set(titles)) == len(titles)


def test_security_headers():
    rules, path = {}, None
    for line in (SITE / "_headers").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        if line[0].isspace():
            key, value = line.strip().split(": ", 1)
            assert key not in rules[path]
            rules[path][key] = value
        else:
            path = line
            rules[path] = {}
    headers = rules["/*"]
    assert rules["/site.webmanifest"]["Content-Type"] == "application/manifest+json"
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["X-Frame-Options"] == "DENY"
    assert headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert "camera=()" in headers["Permissions-Policy"]
    assert "Strict-Transport-Security" not in headers  # Netlify sends it.
    csp = dict(part.strip().split(" ", 1) for part in headers["Content-Security-Policy"].split(";"))
    assert csp["default-src"] == csp["base-uri"] == csp["frame-ancestors"] == "'none'"
    assert (
        csp["script-src"] == csp["style-src"] == csp["img-src"] == csp["manifest-src"] == "'self'"
    )
    # The policy blocks inline code, so the pages must not contain any.
    for name in PAGES:
        page = Page()
        page.feed((SITE / name).read_text(encoding="utf-8"))
        for tag, attrs in page.tags:
            assert tag != "style" and "style" not in attrs
            assert not any(key.startswith("on") for key in attrs)
            if tag == "script":
                assert "src" in attrs or attrs["type"] == "application/ld+json"


def test_lighthouse_gate():
    config = tomllib.loads((ROOT / "netlify.toml").read_text(encoding="utf-8"))
    # Everything else, such as the publish directory, stays in the Netlify UI.
    assert config == {"build": {"command": "bash tools/lighthouse/run.sh"}}
    rules = (ROOT / "tools/lighthouse/lighthouserc.cjs").read_text(encoding="utf-8")
    assert '["error", { minScore: 1, aggregationMethod: "median" }]' in rules
    assert "numberOfRuns: 3," in rules
    assert 'url: ["/", "/nl/", "/de/"]' in rules
    for category in ("performance", "accessibility", "best-practices", "seo"):
        assert f'"categories:{category}": median100' in rules
