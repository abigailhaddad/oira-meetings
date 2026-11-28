"""Every word a reader sees lives in oira_digest/text.yaml: none of it is typed into the code too, and every text
key is used. The topic name (the Buttondown tag) appears in the yaml only."""
import re
from pathlib import Path

from oira_digest.text import TEXT, YAML

ROOT = Path(__file__).resolve().parents[1]
CODE = {p: p.read_text(encoding="utf-8") for p in (ROOT / "oira_digest").rglob("*.py")}


def _values():
    for k, v in TEXT.items():
        yield from ((k, x) for x in (v if isinstance(v, list) else [v]))
    for k in ("topic", "how_url", "repo_url", "archive_start"):
        yield k, YAML[k]


def test_no_text_typed_into_code():
    for k, v in _values():
        head = v[:40]
        for p, text in CODE.items():
            assert head not in text, f"{p.name} repeats text.yaml {k}: {head!r}"


def test_every_text_key_is_used():
    code = "\n".join(CODE.values())
    for k in TEXT:
        assert re.search(rf"""(?:\bt|count)\(["']{k}["']""", code), k
