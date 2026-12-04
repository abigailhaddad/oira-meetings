"""Which rules matter most this week, from fields already in the data. Pure code, no I/O.

One item per rule (RIN) from everything the email covers: the meetings newly posted this week (facts.compute) and the
reviews that arrived at OIRA or concluded in the week before (reviews.compute). Each gets a score from the fields
below; the highest is the Top item, up to MAX_FEATURED with at least MIN_FEATURED_SCORE are described in "Worth
knowing", and everything else is listed compactly (render.py). The score only orders; it is never shown.

- economically significant (reginfo.gov's review search; Section 3(f)(1) of Executive Order 12866) and major rule
  (OIRA's MAJOR field): the strongest signals, because those are the rules expected to matter most to the economy
- stage: a final rule is about to bind, a proposed rule is about to open for comment, a notice is routine
- review outcome: a rule withdrawn from review or returned to its agency, or cleared with changes, is news; a rule
  under a statutory or judicial deadline is on a clock
- days under review: a long review (LONG_REVIEW_DAYS or more) says the rule was contested or complicated
- meetings posted this week, how many outside organizations attended or asked, and whether they are the rule's first
  on record
"""
from __future__ import annotations

from .facts import MANY, rule_url

ES_POINTS, MAJOR_POINTS = 40, 25
STAGE_POINTS = {"Final Rule": 10, "Interim Final Rule": 10, "Proposed Rule": 8, "Final Rule No Material Change": 5,
                "Prerule": 4, "Notice": 0}
DECISION_POINTS = {"Consistent with Change": 5, "Withdrawn": 5, "Returned for Reconsideration": 5}
DEADLINE_POINTS = 3
LONG_REVIEW_DAYS, LONG_REVIEW_POINTS = 90, 5
MEETING_POINTS, MEETING_CAP = 4, 5          # per meeting, up to this many
ORG_POINTS, ORG_CAP = 1, 5                  # per outside organization, up to this many
FIRST_POINTS = 3
MAX_FEATURED = 8
MIN_FEATURED_SCORE = 20


def base_stage(stage: str) -> str:
    """The agenda's stage ('Proposed Rule Stage') and OIRA's ('Proposed Rule') as one key ('Proposed Rule')."""
    s = " ".join((stage or "").split())
    return s[:-len(" Stage")] if s.endswith(" Stage") else s


def score(it: dict) -> int:
    n = 0
    n += ES_POINTS if it["es"] else 0
    n += MAJOR_POINTS if it["major"] else 0
    n += STAGE_POINTS.get(it["stage"], 0)
    for r in it["reviews"]:
        n += DECISION_POINTS.get(r["decision"], 0) if r["event"] == "cleared" else 0
        n += DEADLINE_POINTS if r["deadline"] in ("Statutory", "Judicial") else 0
        n += LONG_REVIEW_POINTS if (r["days"] or 0) >= LONG_REVIEW_DAYS else 0
    n += MEETING_POINTS * min(it["week"], MEETING_CAP)
    n += ORG_POINTS * min(len(it["orgs"]), ORG_CAP)
    n += FIRST_POINTS if it["first"] else 0
    return n


def build(f: dict, rv: dict | None) -> list[dict]:
    """Every rule in the email, best first (score, then more meetings, then title, then RIN). Fields: rin, title,
    agency, agency_code, stage, url, es, major, reviews (one dict per arrived/cleared review: event, the review
    record's decision, deadline, days, dates), meetings, week (count), total, first, orgs (outside organizations
    that attended or requested), score."""
    items: dict[str, dict] = {}

    def item(rin, title, agency, code, stage, url):
        return items.setdefault(rin, {"rin": rin, "title": title, "agency": agency, "agency_code": code,
                                      "stage": base_stage(stage), "url": url, "es": False, "major": False,
                                      "reviews": [], "meetings": [], "week": 0, "total": 0, "first": False,
                                      "orgs": []})

    for r in f["rules"]:
        it = item(r["rin"], r["title"], r["agency"], r["agency_code"], r["stage"], r["url"])
        it.update(meetings=r["meetings"], week=r["week"], total=r["total"], first=r["first"])
        seen = {}
        for m in r["meetings"]:
            for o in [m["requestor"]] + m["outside"]:
                if o:
                    seen.setdefault(" ".join(o.lower().split()), o)
        it["orgs"] = list(seen.values())
    for event in ("arrived", "cleared"):
        for r in (rv or {}).get(event, []):
            it = item(r["rin"], r["title"], r["agency"], r["agency_code"], r["stage"], rule_url(r["rin"]))
            if r["stage"]:                                 # OIRA's stage for the review beats the agenda's
                it["stage"] = base_stage(r["stage"])
            it["es"] = it["es"] or bool(r["es"])
            it["major"] = it["major"] or bool(r["major"])
            it["reviews"].append({"event": event, "decision": r["decision"], "deadline": r["deadline"],
                                  "days": r["days"], "received": r["received"], "completed": r["completed"]})
    for it in items.values():
        it["score"] = score(it)
    return sorted(items.values(), key=lambda it: (-it["score"], -it["week"], it["title"], it["rin"]))


def featured(ranked: list[dict]) -> list[dict]:
    """The Top item and the rules worth a description: at most MAX_FEATURED, each at or above MIN_FEATURED_SCORE (the
    top rule always, whatever its score)."""
    return [it for i, it in enumerate(ranked[:MAX_FEATURED]) if i == 0 or it["score"] >= MIN_FEATURED_SCORE]


def meeting_led(it: dict) -> bool:
    return it["week"] >= MANY
