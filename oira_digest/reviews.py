"""OIRA's review queue for the email: rules that arrived at OIRA for Executive Order 12866 review in the week, and
rules whose review concluded in it. Source: reginfo.gov's EO 12866 review XML files (XML_URL below; listed at
https://www.reginfo.gov/public/do/XMLReportList). Code only, no AI.

Which week: the full Monday-to-Sunday week before the email's week (window()). The email is built midweek, after the
Wednesday refresh, so its own week is only partly over; the week before is complete in OIRA's files, and consecutive
emails cover every day exactly once, whatever day the run starts.

Arrived: every review whose DATE_RECEIVED is in the window, from the under-review file plus the concluded files (a
rule that arrived and cleared in the same week is only in a concluded file). Cleared: every review whose
DATE_COMPLETED is in the window, with OIRA's DECISION. A review is one (RIN, DATE_RECEIVED) pair; the same RIN can be
reviewed more than once (a proposed rule, later its final rule).

Concluded files: the last-30-days file covers the scheduled run. A week starting earlier than that (a --week rebuild)
also reads the year-to-date file, and each earlier year's file back to the window's start.

Flags: each line says "economically significant" when the record's ECONOMICALLY_SIGNIFICANT is Yes and "major rule"
when its MAJOR is Yes (only the concluded files have MAJOR). Either one puts the review first. Known gap, checked
2026-11-29: the concluded files' ECONOMICALLY_SIGNIFICANT reads "No" for every review concluded in 2026, but
reginfo.gov's review pages (eoDetails) for 0584-AF10, 0938-AV84 and 3235-AN54 say Economically Significant: Yes. In
those three, and in two the pages mark No (0579-AE93, 1904-AG21), the page matched the file's MAJOR. So a cleared
rule that reginfo.gov's page calls economically significant shows here as a major rule only; the code does not infer
one field from the other.

If a file can't be fetched or parsed, or OIRA's file is older than the end of the window, load() returns None with
the reason, and the email goes out without these sections.
"""
from __future__ import annotations

import datetime as dt
import urllib.request
import xml.etree.ElementTree as ET

XML_URL = "https://www.reginfo.gov/public/do/XMLViewFileAction?f={name}.xml"
PENDING = "EO_RULES_UNDER_REVIEW"
LAST_30 = "EO_RULE_COMPLETED_30_DAYS"
YTD = "EO_RULE_COMPLETED_YTD"
YEAR = "EO_RULE_COMPLETED_{year}"
LAST_30_SAFE_DAYS = 28   # a window starting within this many days of OIRA's run date is inside the last-30-days file
NOTICE = "Notice"
MAX_OTHER = 12           # per section: every flagged review, then at most this many others
SEARCH_URL = "https://www.reginfo.gov/public/Forward?SearchTarget=RegReview&textfield={rin}"
REVIEW_PAGE = "https://www.reginfo.gov/public/do/eoPackageMain"
TIMEOUT = 90
UA = {"User-Agent": "oira-meetings-digest (weekly email; github.com/abigailhaddad/oira-meetings)"}


def window(email_week: dt.date) -> tuple[dt.date, dt.date]:
    """(Monday, Sunday) of the week before the email's week."""
    start = email_week - dt.timedelta(days=7)
    return start, start + dt.timedelta(days=6)


def fetch(name: str) -> bytes:
    req = urllib.request.Request(XML_URL.format(name=name), headers=UA)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return r.read()


def _date(s: str | None) -> dt.date | None:
    try:
        return dt.date.fromisoformat((s or "").strip())
    except ValueError:
        return None


def parse(xml: bytes) -> tuple[dt.date | None, list[dict]]:
    """(the file's RUNDATE, one dict per REGACT). Text is whitespace-normalized; dates are dates or None."""
    root = ET.fromstring(xml)
    out = []
    for a in root.iter("REGACT"):
        g = lambda k: " ".join((a.findtext(k) or "").split())
        out.append({"rin": g("RIN"), "title": g("TITLE"), "agency_code": g("AGENCY_CODE"), "stage": g("STAGE"),
                    "es": g("ECONOMICALLY_SIGNIFICANT") == "Yes", "major": g("MAJOR") == "Yes",
                    "received": _date(a.findtext("DATE_RECEIVED")), "completed": _date(a.findtext("DATE_COMPLETED")),
                    "decision": g("DECISION")})
    return _date(root.get("RUNDATE")), out


def files_for(start: dt.date, today: dt.date) -> list[str]:
    names = [PENDING, LAST_30]
    if (today - start).days > LAST_30_SAFE_DAYS:
        names.append(YTD)
        names += [YEAR.format(year=y) for y in range(start.year, today.year)]
    return names


def compute(pending: list[dict], concluded: list[dict], start: dt.date, end: dt.date) -> dict:
    """{"arrived": [...], "cleared": [...]}, each review once. Order (which decides what the MAX_OTHER cap keeps):
    flagged first, then rules before notices (STAGE "Notice": guidance, notices of intent and the like), then by
    date, then RIN."""
    by_key: dict[tuple, dict] = {}
    for r in pending + concluded:          # a concluded record replaces a pending one for the same review
        by_key[(r["rin"], r["received"])] = r
    reviews = list(by_key.values())
    for r in reviews:
        r["flag"] = r["es"] or r["major"]
        r["url"] = SEARCH_URL.format(rin=r["rin"])
        r["agency"] = r["agency_code"]     # what render.agency_name shows if agencies.yaml lacks the code

    def pick(field):
        rs = [r for r in reviews if r[field] and start <= r[field] <= end]
        return sorted(rs, key=lambda r: (not r["flag"], r["stage"] == NOTICE, r[field], r["rin"]))
    return {"start": start, "end": end, "arrived": pick("received"), "cleared": pick("completed")}


def load(email_week: dt.date, today: dt.date | None = None, get=fetch) -> tuple[dict | None, dict]:
    """(compute() result or None, log record). Never raises: a failure means the email has no review sections."""
    start, end = window(email_week)
    today = today or dt.datetime.now(dt.timezone.utc).date()
    names = files_for(start, today)
    info = {"review_window": [start, end], "review_files": names}
    pending, concluded, rundates = [], [], {}
    for name in names:
        try:
            run, rows = parse(get(name))
        except Exception as exc:   # network, HTTP or XML error: leave the sections out, never block the send
            return None, {**info, "reviews_omitted": f"{name}: {type(exc).__name__}: {exc}"}
        rundates[name] = run
        (pending if name == PENDING else concluded).extend(rows)
    stale = {n: d for n, d in rundates.items() if d is None or d <= end}
    if stale:
        return None, {**info, "reviews_omitted": f"file not updated past the window's end {end}: {stale}"}
    out = compute(pending, concluded, start, end)
    return out, {**info, "review_rundates": rundates, "arrived": len(out["arrived"]), "cleared": len(out["cleared"])}
