"""Reads text.yaml, where every word a reader sees lives (the footer line's words are topic-mail's). Code fills the
{placeholders}."""
from __future__ import annotations

from pathlib import Path

import yaml
from topic_mail import how_url

YAML = yaml.safe_load((Path(__file__).parent / "text.yaml").read_text(encoding="utf-8"))
TOPIC = YAML["topic"]
SLUG = "oira"         # posts/oira/ and the hub page data-stories.abigailhaddad.com/oira/
HOW = how_url(SLUG)   # the methods page every email links to (the style check requires it)
TEXT = YAML["text"]
# OIRA's name for each agency code (scripts/agency_names.py writes it from reginfo.gov's search page).
AGENCIES = yaml.safe_load((Path(__file__).parent / "agencies.yaml").read_text(encoding="utf-8"))


def t(key: str, **kw) -> str:
    return TEXT[key].format(**kw)


def count(key: str, n: int) -> str:
    one, many = TEXT[key]
    return (one if n == 1 else many).format(n=n)
