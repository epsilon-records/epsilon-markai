"""Check the published snapshots against the Python reference parser."""
import json
import re
import struct
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
import runpy
from pathlib import Path
from urllib.robotparser import RobotFileParser

ROOT = Path(__file__).resolve().parents[3]


def test_examples_match_parser():
    generator = runpy.run_path(str(ROOT / "tools/site_examples.py"))
    published = (ROOT / "website/examples.js").read_text(encoding="utf-8")
    assert published == generator["render"](), "Run python tools/site_examples.py"


SITE = ROOT / "website"
HOME = "https://markai.tools/"
DOCS = "https://github.com/epsilon-records/markai/blob/main/"


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


def test_discovery():
    html = (SITE / "index.html").read_text()
    page = Page()
    page.feed(html)
    assert [a["href"] for _, a in page.tags if a.get("rel") == "canonical"] == [HOME]
    meta = {a.get("property") or a.get("name"): a["content"]
            for tag, a in page.tags if tag == "meta" and "content" in a}
    title = re.search(r"<title>(.*?)</title>", html).group(1)
    data = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S).group(1))
    assert data["@context"] == "https://schema.org"
    nodes = {node["@type"]: node for node in data["@graph"]}
    assert set(nodes) == {"WebSite", "Organization", "SoftwareSourceCode"}
    site, code = nodes["WebSite"], nodes["SoftwareSourceCode"]
    assert site["name"] == code["name"] == "MarkAI"
    assert site["url"] == code["url"] == meta["og:url"] == HOME
    assert site["description"] == meta["description"]
    assert code["description"] in html.split("<body>")[1]
    assert code["codeRepository"] == DOCS.split("/blob")[0]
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
    assert struct.unpack(">II", png[16:24]) == tuple(
        int(meta["og:image:" + key]) for key in ("width", "height")
    ) == (1200, 630)

    robots = (SITE / "robots.txt").read_text()
    assert "Disallow" not in robots
    assert "Sitemap: " + HOME + "sitemap.xml" in robots.splitlines()
    rules = RobotFileParser()
    rules.parse(robots.splitlines())
    named = re.findall(r"^User-agent: (.+)$", robots, re.M)
    assert {"*", "GPTBot", "ClaudeBot", "PerplexityBot", "Google-Extended", "CCBot"} <= set(named)
    assert len(named) == len(set(named))
    assert all(rules.can_fetch(agent, HOME) for agent in named)
    ns = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
    tree = ET.parse(SITE / "sitemap.xml").getroot()
    assert tree.tag == ns + "urlset"
    assert [url.findtext(ns + "loc") for url in tree] == [HOME]
    guide = (SITE / "llms.txt").read_text()
    assert guide.startswith("# MarkAI\n\n> ")
    links = re.findall(r"\]\((.*?)\)", guide)
    assert set(links) == {HOME, DOCS + "SPEC.md", DOCS + "tools/ma/README.md"}
    ids = {a["id"] for _, a in page.tags if "id" in a}
    for _, attrs in page.tags:
        link = attrs.get("href") or attrs.get("src")
        if not link or link in ("#", "./", HOME, DOCS.split("/blob")[0]):
            continue
        if link.startswith("#"):
            assert link[1:] in ids
        elif link.startswith(DOCS):
            assert (ROOT / link[len(DOCS):]).is_file()
        elif not link.startswith("https://"):
            assert (SITE / link.lstrip("/")).is_file()
    for link in links[1:]:
        assert (ROOT / link.removeprefix(DOCS)).is_file()


def test_static_example():
    html = (SITE / "index.html").read_text()
    first = json.loads((SITE / "examples.js").read_text().split(" = ", 1)[1].strip().rstrip(";"))[0]
    for element, field in (("input", "source"), ("output", "prose"), ("note", "note"), ("filename", "filename")):
        assert re.search(fr'id="{element}"[^>]*>(.*?)<', html, re.S).group(1) == first[field]


def png_size(name):
    data = (SITE / name).read_bytes()
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    return struct.unpack(">II", data[16:24])


def test_icons_and_manifest():
    manifest = json.loads((SITE / "site.webmanifest").read_text())
    assert manifest["name"] == "MarkAI" and manifest["start_url"] == "/"
    for icon in manifest["icons"]:
        size = tuple(map(int, icon["sizes"].split("x")))
        assert png_size(icon["src"].lstrip("/")) == size
    assert png_size("apple-touch-icon.png") == (180, 180)
    assert (SITE / "favicon.ico").read_bytes().startswith(b"\0\0\1\0")
    for name in ("index.html", "404.html"):
        page = Page()
        page.feed((SITE / name).read_text())
        colors = [a["content"] for _, a in page.tags if a.get("name") == "theme-color"]
        assert colors == [manifest["theme_color"]]


def test_humans():
    text = (SITE / "humans.txt").read_bytes().decode("utf-8")
    assert re.findall(r"^/\* (.+) \*/$", text, re.M) == ["TEAM", "SITE"]
    team, site = text.split("/* SITE */")
    for value in ("Nathaniel Houk", "Epsilon Records", "hello@epsilonrecords.com", "MarkAI"):
        assert value in team
    assert re.search(r"^\tLast update: \d{4}/\d\d/\d\d$", site, re.M)
    for name in ("index.html", "404.html"):
        page = Page()
        page.feed((SITE / name).read_text())
        authors = [a for _, a in page.tags if a.get("rel") == "author"]
        assert authors == [{"rel": "author", "href": "/humans.txt", "type": "text/plain"}]


def test_page_structure():
    titles = []
    for name in ("index.html", "404.html"):
        html = (SITE / name).read_text()
        page = Page()
        page.feed(html)
        titles.append(re.search(r"<title>(.+?)</title>", html).group(1))
        names = [tag for tag, _ in page.tags]
        assert names.count("h1") == names.count("main") == 1
        levels = [int(tag[1]) for tag in names if re.fullmatch("h[1-6]", tag)]
        assert levels[0] == 1 and all(b - a <= 1 for a, b in zip(levels, levels[1:]))
        for tag, attrs in page.tags:
            if tag == "img":
                assert "alt" in attrs and attrs["width"] and attrs["height"]
        robots = [a["content"] for _, a in page.tags if a.get("name") == "robots"]
        assert robots == (["noindex"] if name == "404.html" else [])
        if name == "index.html":
            links = [a["href"] for tag, a in page.tags if tag == "a"]
            main = next(a for tag, a in page.tags if tag == "main")
            assert links[0] == "#" + main["id"]
    assert len(set(titles)) == len(titles)


def test_security_headers():
    rules, path = {}, None
    for line in (SITE / "_headers").read_text().splitlines():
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
    assert csp["script-src"] == csp["style-src"] == csp["img-src"] == csp["manifest-src"] == "'self'"
    # The policy blocks inline code, so the pages must not contain any.
    for name in ("index.html", "404.html"):
        page = Page()
        page.feed((SITE / name).read_text())
        for tag, attrs in page.tags:
            assert tag != "style" and "style" not in attrs
            assert not any(key.startswith("on") for key in attrs)
            if tag == "script":
                assert "src" in attrs or attrs["type"] == "application/ld+json"
