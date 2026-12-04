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


# 2026-12-04, owner: nothing in the email may read as AI-written (the no-llm-tells rules). Every hand-written line in
# text.yaml is checked; the agencies' abstracts, which are quoted, are not. No Claude-written text exists in this
# topic (the email is code only); if summaries are added, run summary text through the same TELLS check.
import re

TELLS = re.compile(
    r"\b(delve|tapestry|intricate|pivotal|crucial|vital|robust|seamless\w*|leverag\w+|foster\w*|realm|testament|"
    r"underscor\w+|elevat\w+|streamlin\w+|comprehensive|transformative|game-changer|cutting-edge|ever-evolving|"
    r"holistic|synergy|empower\w*|unlock\w*|harness\w*|showcas\w+|highlighting|paving the way|notably|striking|"
    r"furthermore|moreover|additionally|overall|in conclusion|in summary)\b"
    r"|it's (?:important|worth) (?:to )?not|\bnot only\b|\bnot just\b|\bisn't just\b|\bfrom [^,.;]{1,40} to [^,.;]{1,40}\b(?:teams|users)",
    re.I)


def _strings(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for v in x.values():
            yield from _strings(v)
    elif isinstance(x, list):
        for v in x:
            yield from _strings(v)


def test_hand_written_text_has_no_llm_tells():
    bad = [(s[:60], m.group(0)) for s in _strings(YAML) for m in [TELLS.search(s)] if m]
    assert not bad, bad


def test_the_tells_check_catches_examples():
    for s in ("a pivotal rule", "not only X but Y", "Furthermore, the rule", "highlighting the change", "robust and seamless"):
        assert TELLS.search(s), s
