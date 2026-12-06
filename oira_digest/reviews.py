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

Flags: each line says "economically significant" when reginfo.gov's EO 12866 review search (ES_SEARCH below,
Economically Significant = Yes) lists the review, and "major rule" when the concluded file's MAJOR is Yes (only the
concluded files have MAJOR). Either one puts the review first. The XML's own ECONOMICALLY_SIGNIFICANT is not used:
checked 2026-12-01, it reads "No" for all 851 reviews concluded in 2026 while the search finds 246 of them
economically significant (and their eoDetails pages say Yes, e.g. 2060-AW71, 0938-AV83, 2127-AM76), and in the
under-review file it reads "Yes" for 2 reviews the search and pages do not mark (1210-AC21, 1670-AA04) and "No" for
the 34 they do. The search runs twice: rules under review, and rules concluded from the window's start to today
(which covers both a rule that cleared in the window and one that arrived in it and has since cleared). A review is
matched on (RIN, received date). If either search fails, or its row count disagrees with the count the page states,
"es" is None for every review: no line says "economically significant", major rules alone go first, and the log
says why (es_omitted).

Order: flagged first, then by stage (final and interim final rules, proposed rules, prerules, then notices:
guidance, notices of intent and the like), then by date, then RIN. The email lists every review (rank.py picks the
few it describes; render.py collapses the rest by agency); there is no cap.
Also kept per review: "deadline" (OIRA's LEGAL_DEADLINE: None, Statutory or Judicial) and "days" (received to
completed, for a concluded review).

If a file can't be fetched or parsed, or OIRA's file is older than the end of the window, load() returns None with
the reason (reviews_omitted); if the search fails, es is None for every review (es_omitted). run.py treats either as
a source that is down: a send is held, so the email never goes out without these sections.
"""
from __future__ import annotations

import datetime as dt
import html
import http.cookiejar
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

XML_URL = "https://www.reginfo.gov/public/do/XMLViewFileAction?f={name}.xml"
PENDING = "EO_RULES_UNDER_REVIEW"
LAST_30 = "EO_RULE_COMPLETED_30_DAYS"
YTD = "EO_RULE_COMPLETED_YTD"
YEAR = "EO_RULE_COMPLETED_{year}"
LAST_30_SAFE_DAYS = 28   # a window starting within this many days of OIRA's run date is inside the last-30-days file
NOTICE = "Notice"
STAGE_ORDER = ["Final Rule", "Interim Final Rule", "Final Rule No Material Change", "Proposed Rule", "Prerule", NOTICE]
ES_FORM = "https://www.reginfo.gov/public/do/eoAdvancedSearchMain"
ES_SEARCH = "https://www.reginfo.gov/public/do/eoAdvancedSearch"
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
                    "major": g("MAJOR") == "Yes",
                    "received": _date(a.findtext("DATE_RECEIVED")), "completed": _date(a.findtext("DATE_COMPLETED")),
                    "decision": g("DECISION"), "deadline": g("LEGAL_DEADLINE")})
    return _date(root.get("RUNDATE")), out


def _mdy(s: str) -> dt.date | None:
    try:
        return dt.datetime.strptime(s.strip(), "%m/%d/%Y").date()
    except ValueError:
        return None


def search_es(status: str, since: dt.date | None, today: dt.date) -> bytes:
    """reginfo.gov's EO 12866 advanced search for Economically Significant = Yes, every result on one page.
    status "PR" (under review) or "CD" (concluded from since to today). The form needs its session cookie and
    csrf token, then a second post of the results form with viewall=y."""
    jar = http.cookiejar.CookieJar()
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    hdr = {**UA, "Referer": ES_FORM, "Origin": "https://www.reginfo.gov"}

    def go(url, fields=None):
        data = urllib.parse.urlencode(fields).encode() if fields is not None else None
        with op.open(urllib.request.Request(url, data=data, headers=hdr), timeout=TIMEOUT) as r:
            return r.read().decode("utf-8", "replace")

    def token(page):
        m = re.search(r'name="csrf_token" value="([^"]*)"', page)
        if not m:
            raise ValueError("no csrf_token on reginfo.gov's search page")
        return m.group(1)

    fields = [("eoStatusCode", status), ("agencyCode", "0000"), ("subAgencyCode", "0000"), ("econSigs", "Yes"),
              ("_econSigs", "on"), ("concludedActionCode", ""), ("sortBy", ""), ("orderBy", "")]
    if status == "CD":
        fields += [("conclusionStartDate", f"{since:%m/%d/%Y}"), ("conclusionEndDate", f"{today:%m/%d/%Y}")]
    first = go(ES_SEARCH, fields + [("csrf_token", token(go(ES_FORM)))])
    if "No results found for your search" in first:
        return first.encode()
    form = re.search(r'<form id="eoAdvancedSearchForm".*?</form>', first, re.S)
    if not form:
        raise ValueError("no results form on reginfo.gov's search page")
    again = [(k, html.unescape(v)) for k, v in re.findall(r'<input[^>]*name="([^"]+)"[^>]*value="([^"]*)"', form.group(0))
             if k != "csrf_token"]
    return go(ES_SEARCH + "?viewall=y", again + [("csrf_token", token(first))]).encode()


def parse_es(page: bytes) -> set[tuple[str, dt.date]]:
    """(RIN, received date) of each result row. Raises ValueError unless the page says it found no results or the
    rows match the count it states, so a cut-off or changed page never passes as a short list."""
    text = page.decode("utf-8", "replace")
    if "No results found for your search" in text:
        return set()
    m = re.search(r"Number Of Records Found:\s*(?:<[^>]+>\s*)*([\d,]+)", text)
    if not m:
        raise ValueError("reginfo.gov's search page states no record count")
    out, rows = set(), 0
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", text, re.S):
        if "eoDetails?rrid=" not in tr:
            continue
        rows += 1
        cells = [" ".join(html.unescape(re.sub(r"<[^>]+>", " ", c)).split()) for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        received = _mdy(cells[0]) if cells else None
        rin = cells[1] if len(cells) > 1 else ""
        if not received or not re.fullmatch(r"\d{4}-[A-Z0-9]{4}", rin):
            raise ValueError(f"unreadable search result row: {cells[:3]}")
        out.add((rin, received))
    if rows != int(m.group(1).replace(",", "")):
        raise ValueError(f"search page states {m.group(1)} records but lists {rows}")
    return out


def files_for(start: dt.date, today: dt.date) -> list[str]:
    names = [PENDING, LAST_30]
    if (today - start).days > LAST_30_SAFE_DAYS:
        names.append(YTD)
        names += [YEAR.format(year=y) for y in range(start.year, today.year)]
    return names


def stage_rank(stage: str) -> float:
    """Position in STAGE_ORDER; a stage OIRA adds later goes just before notices."""
    return STAGE_ORDER.index(stage) if stage in STAGE_ORDER else len(STAGE_ORDER) - 1.5


def compute(pending: list[dict], concluded: list[dict], start: dt.date, end: dt.date,
            es: set[tuple[str, dt.date]] | None = None) -> dict:
    """{"arrived": [...], "cleared": [...]}, each review once. es: (RIN, received) of the economically significant
    reviews, or None when the search couldn't be read. Order: flagged
    first, then by stage (STAGE_ORDER; notices last), then by date, then RIN."""
    by_key: dict[tuple, dict] = {}
    for r in pending + concluded:          # a concluded record replaces a pending one for the same review
        by_key[(r["rin"], r["received"])] = r
    reviews = list(by_key.values())
    for r in reviews:
        r["es"] = None if es is None else (r["rin"], r["received"]) in es
        r["flag"] = bool(r["es"]) or r["major"]
        r["url"] = SEARCH_URL.format(rin=r["rin"])
        r["agency"] = r["agency_code"]     # what render.agency_name shows if agencies.yaml lacks the code
        r["days"] = (r["completed"] - r["received"]).days if r["completed"] and r["received"] else None   # under review

    def pick(field):
        rs = [r for r in reviews if r[field] and start <= r[field] <= end]
        return sorted(rs, key=lambda r: (not r["flag"], stage_rank(r["stage"]), r[field], r["rin"]))
    return {"start": start, "end": end, "arrived": pick("received"), "cleared": pick("completed")}


def load(email_week: dt.date, today: dt.date | None = None, get=fetch, search=search_es) -> tuple[dict | None, dict]:
    """(compute() result or None, log record). Never raises: a failure means the email has no review sections."""
    start, end = window(email_week)
    today = today or dt.datetime.now(dt.timezone.utc).date()
    names = files_for(start, today)
    info = {"review_window": [start, end], "review_files": names}
    pending, concluded, rundates = [], [], {}
    for name in names:
        try:
            run, rows = parse(get(name))
        except Exception as exc:   # network, HTTP or XML error: no sections; run.py holds a send
            return None, {**info, "reviews_omitted": f"{name}: {type(exc).__name__}: {exc}"}
        rundates[name] = run
        (pending if name == PENDING else concluded).extend(rows)
    stale = {n: d for n, d in rundates.items() if d is None or d <= end}
    if stale:
        return None, {**info, "reviews_omitted": f"file not updated past the window's end {end}: {stale}"}
    try:
        es = parse_es(search("PR", None, today)) | parse_es(search("CD", start, today))
        info["es_found"] = len(es)
    except Exception as exc:   # no economically significant flag; run.py holds a send
        es = None
        info["es_omitted"] = f"{type(exc).__name__}: {exc}"
    out = compute(pending, concluded, start, end, es)
    return out, {**info, "review_rundates": rundates, "arrived": len(out["arrived"]), "cleared": len(out["cleared"])}
