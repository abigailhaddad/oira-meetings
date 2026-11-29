"""Every word a reader sees lives in oira_digest/text.yaml (the footer line's words are topic-mail's): none of it is
typed into the code too, and every text key is used. The topic name (the Buttondown tag) appears in the yaml only."""
from pathlib import Path

from topic_mail import checks

from oira_digest.text import TEXT, YAML

ROOT = Path(__file__).resolve().parents[1]
CODE = sorted((ROOT / "oira_digest").rglob("*.py"))


def test_no_text_typed_into_code():
    assert not checks.text_in_code_problems(TEXT, CODE)


def test_every_text_key_is_used():
    assert not checks.unused_text_keys(TEXT, CODE)


def test_topic_name_and_settings_are_in_the_yaml_only():
    code = {p: p.read_text(encoding="utf-8") for p in CODE}
    for k in ("topic", "repo_url", "archive_start"):
        for p, src in code.items():
            assert YAML[k][:40] not in src, f"{p.name} repeats text.yaml {k}: {YAML[k]!r}"
