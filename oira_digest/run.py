"""Build (and optionally send) this topic's weekly email (topic name and all wording: text.yaml).

    python -m oira_digest.run --mode dry-run                      # this week's edition, files in out/ only
    python -m oira_digest.run --week 2026-11-23 --mode draft --example --preview-to you@example.org

The week is the Monday of the newest Hugging Face revision (the weekly refresh commits one only when something
changed). --week builds an earlier week from the revisions as they stood at the end of that week.

Scheduled runs (--scheduled) do nothing (and fail if no refresh succeeded this week) unless the newest revision was committed this week (UTC) and the week has no
post in posts/oira/ yet; a week with no newly posted meetings sends nothing (OIRA's review queue alone never sends
one). If reginfo.gov's review XML or its economically-significant search can't be read, a send is held (the draft
is saved, the run exits 3 and the notify job opens an issue): the email never goes out without those sections
(reviews.py). A draft or dry run still builds without them, and says so in the log.
mode=send is refused for anything but that: an --example, a --week, or a manual run. No AI is used: the descriptions are reginfo.gov's own abstracts, trimmed to whole sentences.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path

from topic_mail import HELD_EXIT, HeldSend, LLMCheck, posts, quiet_exit

from . import abstracts, data, facts, rank, render, reviews
from .text import AGENCIES, SLUG, TOPIC, t


def log(x) -> None:
    print(json.dumps(x, default=str), file=sys.stderr)


def refresh_problems(this: dt.date, last_refresh=None) -> list[str]:
    """Why the meetings data can't be called current this week: no successful refresh run since Monday (UTC) of
    `this` week, or the run history can't be read."""
    since = dt.datetime.combine(this, dt.time(0), dt.timezone.utc)
    try:
        last = (last_refresh or data.last_refresh)(os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN"))
    except Exception as exc:
        return [f"can't tell whether this week's refresh ran (run history unreadable): {type(exc).__name__}: {exc}"]
    if last is None or last < since:
        return [f"no successful refresh run since {since:%Y-%m-%d} (newest: {last}); the dataset may be stale"]
    return []


def build(cs: list[dict], sent: list[dict], abstract_cache: Path | None = None, get=abstracts.fetch_page,
          llm: LLMCheck | None = None) -> dict:
    llm = llm or LLMCheck(env=None)   # no model here: it only records sources that couldn't be read
    p = data.pick(cs, sent)
    cur, base = data.load(p["head"]["rev"]), data.load(p["base"]["rev"])
    f = facts.compute(cur, base, p["head"]["at"].date())
    rv, rv_log = reviews.load(p["week"])   # also in a quiet week: it shows whether the sources can be read
    log(rv_log)
    # Each of these would send an email without sections its readers expect, with the reason only in this log.
    if rv_log.get("reviews_omitted"):
        llm.source_down("reginfo.gov review XML", rv_log["reviews_omitted"])
    if rv_log.get("es_omitted"):
        llm.source_down("reginfo.gov ES search", rv_log["es_omitted"])
    ranked = rank.build(f, rv) if f["meetings"] else []
    feats = rank.featured(ranked)
    ab, ab_log = abstracts.fetch_all([it["rin"] for it in feats], abstract_cache, get) if feats else ({}, {})
    log(ab_log)   # a rule with no abstract is shown with its title and reasons only
    subj = render.subject(f, rv)
    text = render.body(f, rv, ab) if f["meetings"] else ""
    return {"pick": p, "facts": f, "reviews": rv, "subject": subj, "body": text, "abstracts": ab,
            "ranked": [{k: it[k] for k in ("rin", "title", "stage", "es", "major", "week", "score")} for it in ranked],
            "featured": [it["rin"] for it in feats],
            "problems": render.style_problems(f, subj, text, rv) if text else []}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="oira-digest")
    ap.add_argument("--week", help="Monday of an earlier week to build (default: the newest revision's week)")
    ap.add_argument("--mode", choices=["dry-run", "draft", "send"], default="dry-run")
    ap.add_argument("--scheduled", action="store_true", help="scheduled-job rules (the only way mode=send runs)")
    ap.add_argument("--out", type=Path, default=Path("out"))
    ap.add_argument("--root", type=Path, default=Path("."), help="repo root holding posts/ and oira_digest/sent.json")
    ap.add_argument("--preview-to", action="append", default=[])
    ap.add_argument("--abstract-cache", type=Path, help="JSON file of reginfo.gov abstracts already read (local testing)")
    ap.add_argument("--example", action="store_true", help="label the draft as an example (subject and edition)")
    a = ap.parse_args(argv)
    if a.preview_to and a.mode != "draft":
        ap.error("--preview-to needs --mode draft")
    if a.mode == "send" and (a.example or a.week or not a.scheduled):
        ap.error("send only runs as the scheduled job (--scheduled, no --week, no --example)")

    cs = data.commits()
    if a.week:
        end = dt.datetime.combine(dt.date.fromisoformat(a.week) + dt.timedelta(days=7), dt.time(0), dt.timezone.utc)
        cs = [c for c in cs if c["at"] < end]
    sent = data.read_sent(a.root)
    week = data.monday(cs[0]["at"].date())
    if a.week and week.isoformat() != a.week:
        log({"nothing_to_do": f"no dataset revision in the week of {a.week} (newest before it: {cs[0]['at']})"})
        return 1
    if a.scheduled:
        this = data.monday(dt.datetime.now(dt.timezone.utc).date())
        if week != this:
            # The refresh uploads only when something changed, so an old head is normal in a quiet week. It is
            # also what a refresh that failed before its upload looks like: only a successful run this week tells them apart.
            problems = refresh_problems(this)
            log({"nothing_to_do": f"newest revision {cs[0]['rev'][:10]} is from {cs[0]['at']:%Y-%m-%d}, before this week ({this})",
                 "problems": problems})
            return quiet_exit(problems, TOPIC)
        if posts.post_path(a.root, SLUG, week.isoformat()).exists():
            log({"nothing_to_do": f"week {week} already posted"})
            return 0

    llm = LLMCheck(env=None)
    e = build(cs, sent, a.abstract_cache, llm=llm)
    p, f = e["pick"], e["facts"]
    log({"week": p["week"], "head": [p["head"]["rev"][:10], p["head"]["at"], p["head"]["title"]],
         "base": [p["base"]["rev"][:10], p["base"]["at"], p["base"]["title"]], "base_rule": p["base_rule"],
         "new_meetings": f["n_new"], "updated_meetings": f["n_updated"], "rules": len(f["rules"])})
    rv = e["reviews"] or {}
    unnamed = sorted({r["agency"] for r in f["rules"] + rv.get("arrived", []) + rv.get("cleared", [])
                      if r["agency_code"] not in AGENCIES})
    if unnamed:   # shown by the data's acronym instead; rerun scripts/agency_names.py
        log({"agencies_not_in_agencies_yaml": unnamed})
    a.out.mkdir(parents=True, exist_ok=True)
    stem = f"{p['week']}_oira"
    (a.out / f"{stem}_facts.json").write_text(json.dumps(
        {**f, "pick": p, "reviews": e["reviews"], "ranked": e["ranked"], "featured": e["featured"],
         "abstracts": e["abstracts"]}, indent=1, default=str))
    if not f["meetings"]:
        log({"quiet_week": "no newly posted meetings; nothing written or sent"})
        return quiet_exit(llm.problems, TOPIC)
    (a.out / f"{stem}.md").write_text(e["subject"] + "\n\n" + e["body"])
    if e["problems"]:
        log({"style_problems": e["problems"]})
        return 1
    log({"subject": e["subject"], "file": str(a.out / f"{stem}.md")})
    if a.mode == "dry-run":
        return 0
    from topic_mail import send
    subj = (t("example_prefix") if a.example else "") + e["subject"]
    edition = p["week"].isoformat() + ("-example" if a.example else "")
    try:
        r = send(TOPIC, subj[:250], e["body"], edition=edition, mode=a.mode, preview_to=a.preview_to or None, llm=llm)
    except HeldSend as held:   # the draft is saved; the failed run is the alert
        log({"HELD": held.problems})
        return HELD_EXIT
    log({"topic": TOPIC, "edition": edition, **{x: r.get(x) for x in ("action", "id", "status")}})
    if a.mode == "send" and posts.was_sent(r):
        s_subject, s_body, s_at = posts.sent_copy(r, e["subject"], e["body"])   # what Buttondown has, on a rerun
        log({"post": str(posts.write_post(a.root, TOPIC, SLUG, p["week"].isoformat(), s_subject, s_body, sent_at=s_at))})
        data.record_sent(a.root, p["week"].isoformat(), p["head"]["rev"], p["base"]["rev"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
