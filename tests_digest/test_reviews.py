"""OIRA's review queue (oira_digest/reviews.py) on trimmed copies of reginfo.gov's review XML, fetched 2026-11-29
(tests_digest/fixtures/: records kept verbatim, RUNDATE 2026-11-29). No network."""
import datetime as dt
import re
import urllib.error
from pathlib import Path

from oira_digest import render, reviews
from oira_digest.text import YAML

FIX = Path(__file__).parent / "fixtures"
WEEK = dt.date(2026, 11, 23)          # the email's week; the review window is November 16 to 22


def get(name):
    return (FIX / f"{name}.xml").read_bytes()


def loaded(**kw):
    rv, info = reviews.load(WEEK, today=dt.date(2026, 11, 29), get=kw.pop("get", get))
    return rv, info


def rins(rs):
    return [r["rin"] for r in rs]


def test_window_is_the_full_week_before_the_emails_week():
    assert reviews.window(WEEK) == (dt.date(2026, 11, 16), dt.date(2026, 11, 22))


def test_parse_reads_oiras_fields():
    run, rows = reviews.parse(get(reviews.PENDING))
    assert run == dt.date(2026, 11, 29) and len(rows) == 5
    r = next(x for x in rows if x["rin"] == "0572-AC72")
    assert r["title"] == "Rescission of 7 CFR 1901-E, Civil Rights Compliance Requirements"   # trailing newlines gone
    assert r["completed"] is None and r["received"] == dt.date(2026, 10, 30) and not r["major"]
    assert next(x for x in rows if x["rin"] == "1210-AC21")["es"]
    _, done = reviews.parse(get(reviews.LAST_30))
    r = next(x for x in done if x["rin"] == "3206-AP00")
    assert (r["stage"], r["completed"], r["decision"]) == ("Proposed Rule", dt.date(2026, 11, 17), "Withdrawn")


def test_arrived_and_cleared_in_the_window():
    rv, info = loaded()
    assert info["review_files"] == [reviews.PENDING, reviews.LAST_30] and "reviews_omitted" not in info
    # Arrived: received Nov 16-22, pending (0970-AD07, 0910-ZE08) or already concluded (3064-ZA57, 3060-AL94,
    # 1018-BH31, which cleared Nov 24). Not 0910-AJ13 (received Nov 25) or 1210-AC21 (September).
    assert set(rins(rv["arrived"])) == {"0970-AD07", "0910-ZE08", "3064-ZA57", "3060-AL94", "1018-BH31"}
    # Cleared: concluded Nov 16-22. Not 1018-BH31 (Nov 24) or 0584-AF10 (Nov 6).
    assert set(rins(rv["cleared"])) == {"0938-AV84", "3206-AP00", "1018-BH42", "1904-AG21", "2105-ZA51",
                                        "3060-AL94", "3064-ZA57"}
    # Flagged first (0938-AV84 is a major rule), then rules before notices, then by date
    assert rins(rv["cleared"])[0] == "0938-AV84" and rins(rv["cleared"])[-1] == "2105-ZA51"
    assert rins(rv["arrived"])[-1] == "0910-ZE08"           # the only notice


def test_a_review_is_listed_once_and_its_concluded_record_wins():
    _, pend = reviews.parse(get(reviews.PENDING))
    _, done = reviews.parse(get(reviews.LAST_30))
    dup = dict(next(x for x in done if x["rin"] == "3064-ZA57"), completed=None, decision="")
    rv = reviews.compute(pend + [dup], done, dt.date(2026, 11, 16), dt.date(2026, 11, 22))
    assert rins(rv["arrived"]).count("3064-ZA57") == 1
    assert next(r for r in rv["cleared"] if r["rin"] == "3064-ZA57")["decision"] == "Consistent with Change"


def test_older_week_reads_the_year_files():
    assert reviews.files_for(dt.date(2026, 11, 16), dt.date(2026, 11, 29)) == [reviews.PENDING, reviews.LAST_30]
    assert reviews.files_for(dt.date(2025, 12, 29), dt.date(2026, 11, 29)) == [
        reviews.PENDING, reviews.LAST_30, reviews.YTD, "EO_RULE_COMPLETED_2025"]


def test_unavailable_or_stale_xml_leaves_the_sections_out():
    def down(name):
        raise urllib.error.URLError("timed out")
    rv, info = loaded(get=down)
    assert rv is None and "URLError" in info["reviews_omitted"]
    rv, info = loaded(get=lambda n: b"<html>maintenance</html")
    assert rv is None and "reviews_omitted" in info
    rv, info = loaded(get=lambda n: get(n).replace(b'RUNDATE="2026-11-29"', b'RUNDATE="2026-11-22"'))
    assert rv is None and "not updated past" in info["reviews_omitted"]


def test_review_lines():
    rv, _ = loaded()
    arrived = render.review_section(rv, "arrived", "arrived_heading", "arrived_intro")
    cleared = render.review_section(rv, "cleared", "cleared_heading", "cleared_intro")
    assert arrived[0] == "## Arrived for review" and cleared[0] == "## Cleared review"
    assert "November 16" in arrived[2] and "November 22" in arrived[2]
    line = next(x for x in cleared if "0938-AV84" in x)
    assert line == ("- [0938-AV84](https://www.reginfo.gov/public/Forward?SearchTarget=RegReview&textfield=0938-AV84) "
                    "CY 2027 Inpatient Hospital Deductible and Hospital and Extended Care Services Coinsurance Amounts "
                    "(CMS-8092) · Centers for Medicare & Medicaid Services, Department of Health and Human Services · "
                    "Notice · major rule · cleared with changes")
    assert next(x for x in cleared if "3206-AP00" in x).endswith(" · Office of Personnel Management · Proposed Rule · "
                                                                 "withdrawn from review")
    assert next(x for x in cleared if "1018-BH42" in x).endswith("concluded because of a statutory or judicial deadline")
    assert next(x for x in cleared if "2105-ZA51" in x).endswith("cleared without changes")
    # the link is the RIN only, never the title; arrived lines carry no conclusion
    for x in arrived + cleared:
        for text in re.findall(r"\[([^\]]+)\]\(", x):
            assert re.fullmatch(r"\d{4}-[A-Z]{2}\d{2}", text) or text.startswith("reginfo.gov"), x
    assert not any("cleared with" in x for x in arrived)


def test_every_conclusion_in_the_data_has_plain_words_and_others_show_as_written():
    _, done = reviews.parse(get(reviews.LAST_30))
    assert {r["decision"] for r in done} <= set(YAML["conclusions"])
    r = dict(done[0], decision="Some New Action", es=False, major=False, flag=False, url="u", agency="X")
    assert render.review_line(r, cleared=True).endswith(" · Some New Action")


def test_cap_keeps_every_flagged_review_and_counts_the_rest():
    base = {"title": "T", "agency_code": "", "agency": "X", "stage": "Final Rule", "es": False, "major": False,
            "decision": "Withdrawn", "url": "u"}
    rs = [dict(base, rin=f"0000-AA{i:02d}", flag=False) for i in range(reviews.MAX_OTHER + 5)]
    rs += [dict(base, rin="0000-ZZ01", es=True, flag=True), dict(base, rin="0000-ZZ02", major=True, flag=True)]
    rv = {"start": dt.date(2026, 11, 16), "end": dt.date(2026, 11, 22), "arrived": rs, "cleared": []}
    out = render.review_section(rv, "arrived", "arrived_heading", "arrived_intro")
    lines = [x for x in out if x.startswith("- ")]
    assert len(lines) == reviews.MAX_OTHER + 2 and any("0000-ZZ01" in x for x in lines)
    assert any("economically significant" in x for x in lines)
    assert out[-2].startswith("5 more on [reginfo.gov") and reviews.REVIEW_PAGE in out[-2]
    empty = render.review_section(rv, "cleared", "cleared_heading", "cleared_intro")
    assert empty[-2] == YAML["text"]["reviews_none"]


def test_email_with_and_without_the_review_sections():
    from test_digest import mtg, tables
    from oira_digest import facts
    cur = tables([mtg("1", "R1"), mtg("2", "R2")])
    f = facts.compute(cur, tables([]), dt.date(2026, 11, 25))
    subj = render.subject(WEEK)
    rv, _ = loaded()
    with_rv, without = render.body(f, rv), render.body(f)
    assert "## Arrived for review" in with_rv and "## Cleared review" in with_rv
    assert "## Arrived for review" not in without and "Cleared review" not in without
    assert with_rv.split("\n", 1)[0] == without.split("\n", 1)[0]       # the lead is about meetings either way
    assert with_rv.rstrip().endswith(render.FOOTER)
    assert render.style_problems(f, subj, with_rv) == []
