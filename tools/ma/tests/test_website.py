"""Check the published snapshots against the Python reference parser."""
import json
import re
import struct
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
import runpy
from pathlib import Path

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
    assert data["@type"] == "WebSite" and data["name"] == "MarkAI"
    assert data["url"] == meta["og:url"] == HOME
    assert data["description"] == meta["description"]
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

    robots = (SITE / "robots.txt").read_text().splitlines()
    assert list(filter(None, robots)) == ["User-agent: *", "Allow: /", "Sitemap: " + HOME + "sitemap.xml"]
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
            assert (SITE / link).is_file()
    for link in links[1:]:
        assert (ROOT / link.removeprefix(DOCS)).is_file()


def test_static_example():
    html = (SITE / "index.html").read_text()
    first = json.loads((SITE / "examples.js").read_text().split(" = ", 1)[1].strip().rstrip(";"))[0]
    for element, field in (("input", "source"), ("output", "prose"), ("note", "note"), ("filename", "filename")):
        assert re.search(fr'id="{element}"[^>]*>(.*?)<', html, re.S).group(1) == first[field]
