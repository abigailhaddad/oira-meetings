"""Read two revisions of the Hugging Face dataset: the newest one and the baseline the week is compared with.

The dataset has no "first seen" column, so "newly posted this week" means: in the newest revision but not in the
baseline. The baseline is the revision the previous sent edition was built on (oira_digest/sent.json) when that
edition was last week's; otherwise the newest revision committed before this week's Monday (00:00 UTC).
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pandas as pd

REPO = "abigailhaddad/oira-eo12866-meetings"
TABLES = ("meetings", "attendees", "documents")


def commits() -> list[dict]:
    """Newest first: {"rev", "at" (aware UTC datetime), "title"}."""
    from huggingface_hub import HfApi
    return [{"rev": c.commit_id, "at": c.created_at.astimezone(dt.timezone.utc), "title": c.title}
            for c in HfApi().list_repo_commits(REPO, repo_type="dataset")]


def monday(d: dt.date) -> dt.date:
    return d - dt.timedelta(days=d.weekday())


def pick(cs: list[dict], sent: list[dict]) -> dict:
    """Head = newest commit; week = the Monday of the head's UTC date; baseline as in the module docstring."""
    head = cs[0]
    week = monday(head["at"].date())
    start = dt.datetime.combine(week, dt.time(0), dt.timezone.utc)
    before = [c for c in cs if c["at"] < start]
    if not before:
        raise SystemExit("no dataset revision before this week to compare with")
    base, why = before[0], "newest revision before the week's Monday"
    revs = {c["rev"]: c for c in cs}
    last = sent[-1] if sent else None
    if last and last["week"] == (week - dt.timedelta(days=7)).isoformat() and last["head_rev"] in revs:
        base, why = revs[last["head_rev"]], "revision the previous sent edition was built on"
    return {"week": week, "head": head, "base": base, "base_rule": why}


def load(rev: str) -> dict[str, pd.DataFrame]:
    b = f"https://huggingface.co/datasets/{REPO}/resolve/{rev}/data/"
    return {t: pd.read_parquet(b + f"{t}.parquet").astype(str) for t in TABLES}


def read_sent(root: Path) -> list[dict]:
    p = root / "oira_digest" / "sent.json"
    return json.loads(p.read_text()) if p.exists() else []


def record_sent(root: Path, week: str, head_rev: str, base_rev: str) -> None:
    p = root / "oira_digest" / "sent.json"
    s = [x for x in read_sent(root) if x["week"] != week]
    s.append({"week": week, "head_rev": head_rev, "base_rev": base_rev})
    p.write_text(json.dumps(s, indent=1) + "\n")
