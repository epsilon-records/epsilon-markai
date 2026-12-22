"""Check the published snapshots against the Python reference parser."""
import runpy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def test_examples_match_parser():
    generator = runpy.run_path(str(ROOT / "tools/site_examples.py"))
    published = (ROOT / "website/examples.js").read_text(encoding="utf-8")
    assert published == generator["render"](), "Run python tools/site_examples.py"
