"""Save each sent edition as posts/oira/<Monday>.md for the Federal Data Stories site (data-stories.abigailhaddad.com,
repo abigailhaddad/data-stories), which reads this folder. Only real sends are saved, never dry runs, drafts or
examples. The body is exactly what was emailed. A week with a post here is never emailed again."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from .text import TOPIC

SENT = {"about_to_send", "in_flight", "sent", "scheduled", "imported"}
SLUG = "oira"


def post_path(root: Path, week: str) -> Path:
    return root / "posts" / SLUG / f"{week}.md"


def write_post(root: Path, week: str, subject: str, body: str, sent_at: str | None = None) -> Path:
    sent_at = sent_at or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    path = post_path(root, week)
    path.parent.mkdir(parents=True, exist_ok=True)
    front = "\n".join(["---", f"topic: {json.dumps(TOPIC, ensure_ascii=False)}", f"slug: {SLUG}", f"week: {week}",
                       f"subject: {json.dumps(subject, ensure_ascii=False)}", f"sent_at: {sent_at}", "---"])
    path.write_text(front + "\n" + body.rstrip("\n") + "\n", encoding="utf-8")
    return path


def was_sent(result: dict) -> bool:
    return (result.get("status") in SENT) or str(result.get("action", "")).startswith("skipped: already sent")
