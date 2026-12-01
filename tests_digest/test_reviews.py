"""OIRA's review queue (oira_digest/reviews.py) on trimmed copies of reginfo.gov's review XML, fetched 2026-11-29
(tests_digest/fixtures/: records kept verbatim, RUNDATE 2026-11-29; 2060-AW83, received 2026-11-19 and still under
review, was copied verbatim from the 2026-12-01 file), and on reginfo.gov's EO 12866 review search pages for
Economically Significant = Yes, fetched 2026-12-01 by reviews.search_es (es_search_PR.html: under review;
es_search_CD_2026-11-16.html: concluded 2026-11-16 to 2026-11-29; es_search_none.html: a search with no results).
No network."""
import datetime as dt
import re
import urllib.error
from pathlib import Path

import pytest

from oira_digest import render, reviews
from oira_digest.text import YAML

FIX = Path(__file__).parent / "fixtures"
WEEK = dt.date(2026, 11, 23)          # the email's week; the review window is November 16 to 22


def get(name):
    return (FIX / f"{name}.xml").read_bytes()


def search(status, since, today):
    assert today == dt.date(2026, 11, 29)
    if status == "PR":
        return (FIX / "es_search_PR.html").read_bytes()
    assert (status, since) == ("CD", dt.date(2026, 11, 16))
    return (FIX / "es_search_CD_2026-11-16.html").read_bytes()


def loaded(**kw):
    rv, info = reviews.load(WEEK, today=dt.date(2026, 11, 29), get=kw.pop("get", get), search=kw.pop("search", search))
    return rv, info


def rins(rs):
    return [r["rin"] for r in rs]


def test_window_is_the_full_week_before_the_emails_week():
    assert reviews.window(WEEK) == (dt.date(2026, 11, 16), dt.date(2026, 11, 22))


def test_parse_reads_oiras_fields():
    run, rows = reviews.parse(get(reviews.PENDING))
    assert run == dt.date(2026, 11, 29) and len(rows) == 6
    r = next(x for x in rows if x["rin"] == "0572-AC72")
    assert r["title"] == "Rescission of 7 CFR 1901-E, Civil Rights Compliance Requirements"   # trailing newlines gone
    assert r["completed"] is None and r["received"] == dt.date(2026, 10, 30) and not r["major"]
    assert "es" not in r          # the XML's ECONOMICALLY_SIGNIFICANT is not read (see the next test)
    _, done = reviews.parse(get(reviews.LAST_30))
    r = next(x for x in done if x["rin"] == "3206-AP00")
    assert (r["stage"], r["completed"], r["decision"]) == ("Proposed Rule", dt.date(2026, 11, 17), "Withdrawn")


def test_economically_significant_comes_from_the_search_not_the_xml():
    # The under-review XML says ECONOMICALLY_SIGNIFICANT Yes for 1210-AC21 and No for 2060-AW83; reginfo.gov's
    # search and review pages say the opposite (eoDetails?rrid=1532865: blank; eoDetails?rrid=1604764: Yes).
    xml = get(reviews.PENDING).decode()
    assert re.search(r"1210-AC21</RIN>.*?<ECONOMICALLY_SIGNIFICANT>Yes", xml, re.S)
    assert re.search(r"2060-AW83</RIN>.*?<ECONOMICALLY_SIGNIFICANT>No", xml, re.S)
    pr = reviews.parse_es(search("PR", None, dt.date(2026, 11, 29)))
    cd = reviews.parse_es(search("CD", dt.date(2026, 11, 16), dt.date(2026, 11, 29)))
    assert len(pr) == 34 and len(cd) == 12
    assert ("2060-AW83", dt.date(2026, 11, 19)) in pr and not any(r == "1210-AC21" for r, _ in pr)
    # 3060-AL94 was reviewed twice; the search marks the November 20 review, which the XML's MAJOR marks No
    assert ("3060-AL94", dt.date(2026, 11, 20)) in cd and ("0938-AV84", dt.date(2026, 11, 4)) in cd
    rv, info = loaded()
    assert "es_omitted" not in info and info["es_found"] == 46
    by = {r["rin"]: r for r in rv["arrived"] + rv["cleared"]}
    assert by["2060-AW83"]["es"] and by["3060-AL94"]["es"] and not by["3060-AL94"]["major"]
    assert by["0938-AV84"]["es"] and by["0938-AV84"]["major"]
    assert by["1904-AG21"]["es"] is False and by["0970-AD07"]["es"] is False


def test_parse_es_refuses_a_page_whose_rows_disagree_with_its_count():
    assert reviews.parse_es((FIX / "es_search_none.html").read_bytes()) == set()
    page = (FIX / "es_search_CD_2026-11-16.html").read_bytes()
    cut = re.sub(rb"<tr[^>]*>(?:(?!</tr>).)*eoDetails\?rrid=1600111(?:(?!</tr>).)*</tr>", b"", page, count=1, flags=re.S)
    assert cut != page
    with pytest.raises(ValueError, match="states 12 records but lists 11"):
        reviews.parse_es(cut)
    with pytest.raises(ValueError):
        reviews.parse_es(b"<html>maintenance</html>")


def test_without_the_search_nothing_is_called_economically_significant_and_major_rules_lead():
    def down(*a):
        raise urllib.error.URLError("timed out")
    rv, info = loaded(search=down)
    assert rv is not None and "URLError" in info["es_omitted"]
    assert all(r["es"] is None for r in rv["arrived"] + rv["cleared"])
    assert rins(rv["cleared"])[0] == "0938-AV84"            # the only major rule
    out = render.review_section(rv, "cleared", "cleared_heading", "cleared_intro")
    assert not any("economically significant" in x for x in out)


def test_arrived_and_cleared_in_the_window():
    rv, info = loaded()
    assert info["review_files"] == [reviews.PENDING, reviews.LAST_30] and "reviews_omitted" not in info
    # Arrived: received Nov 16-22, pending (0970-AD07, 0910-ZE08) or already concluded (3064-ZA57, 3060-AL94,
    # 1018-BH31, which cleared Nov 24). Not 0910-AJ13 (received Nov 25) or 1210-AC21 (September).
    assert set(rins(rv["arrived"])) == {"0970-AD07", "0910-ZE08", "3064-ZA57", "3060-AL94", "1018-BH31", "2060-AW83"}
    # Cleared: concluded Nov 16-22. Not 1018-BH31 (Nov 24) or 0584-AF10 (Nov 6).
    assert set(rins(rv["cleared"])) == {"0938-AV84", "3206-AP00", "1018-BH42", "1904-AG21", "2105-ZA51",
                                        "3060-AL94", "3064-ZA57"}
    # Flagged first (3060-AL94: economically significant; 0938-AV84: economically significant and major), then the
    # rest; within each, final rules, proposed rules, then notices, each by date
    assert rins(rv["cleared"]) == ["3060-AL94", "0938-AV84", "1904-AG21", "3206-AP00", "1018-BH42", "3064-ZA57",
                                   "2105-ZA51"]
    assert rins(rv["arrived"]) == ["2060-AW83", "3060-AL94", "0970-AD07", "3064-ZA57", "1018-BH31", "0910-ZE08"]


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
                    "Notice · economically significant · major rule · cleared with changes")
    assert next(x for x in cleared if "3060-AL94" in x).endswith(" · Proposed Rule · economically significant · "
                                                                 "cleared without changes")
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
    assert render.review_line(dict(r, es=None), cleared=True).endswith(" · Some New Action")
    assert render.review_line(r, cleared=True).endswith(" · Some New Action")


def _many(n_plain, n_flag=0):
    base = {"title": "T", "agency_code": "", "agency": "X", "stage": "Final Rule", "es": False, "major": False,
            "decision": "Withdrawn", "url": "u"}
    rs = [dict(base, rin=f"0000-ZZ{i:02d}", es=True, flag=True) for i in range(n_flag)]
    return rs + [dict(base, rin=f"0000-AA{i:02d}", flag=False) for i in range(n_plain)]


def _section(rs):
    rv = {"start": dt.date(2026, 11, 16), "end": dt.date(2026, 11, 22), "arrived": rs, "cleared": []}
    return render.review_section(rv, "arrived", "arrived_heading", "arrived_intro")


def test_cap_keeps_every_flagged_review_and_says_how_many_are_listed():
    out = _section(_many(reviews.MAX_SHOWN + 5, 2))
    lines = [x for x in out if x.startswith("- ")]
    assert len(lines) == reviews.MAX_SHOWN and sum("economically significant" in x for x in lines) == 2
    total = reviews.MAX_SHOWN + 7
    assert out[-2].startswith(f"{reviews.MAX_SHOWN} of {total} listed; 7 more on [reginfo.gov")
    assert reviews.REVIEW_PAGE in out[-2]
    # more flagged reviews than the cap: all shown, and the note still counts the rest
    out = _section(_many(3, reviews.MAX_SHOWN + 1))
    assert sum(x.startswith("- ") for x in out) == reviews.MAX_SHOWN + 1
    assert out[-2].startswith(f"{reviews.MAX_SHOWN + 1} of {reviews.MAX_SHOWN + 4} listed; 3 more")
    empty = render.review_section({"start": dt.date(2026, 11, 16), "end": dt.date(2026, 11, 22), "arrived": [],
                                   "cleared": []}, "cleared", "cleared_heading", "cleared_intro")
    assert empty[-2] == YAML["text"]["reviews_none"]


@pytest.mark.parametrize("n_plain,n_flag", [(0, 0), (1, 0), (reviews.MAX_SHOWN, 0), (reviews.MAX_SHOWN + 1, 0),
                                            (reviews.MAX_SHOWN - 2, 3), (40, 30)])
def test_a_list_is_complete_or_says_how_many_it_leaves_out(n_plain, n_flag):
    """The rule for every capped list: either every review has a line, or a note gives listed-of-total and the
    number left out, and those numbers match the lines."""
    rs = _many(n_plain, n_flag)
    out = _section(rs)
    lines = [x for x in out if x.startswith("- ")]
    notes = [x for x in out if re.match(r"\d+ of \d+ listed; \d+ more", x)]
    if len(lines) == len(rs):
        assert not notes
    else:
        assert len(notes) == 1, out
        shown, total, more = map(int, re.match(r"(\d+) of (\d+) listed; (\d+) more", notes[0]).groups())
        assert (shown, total, more) == (len(lines), len(rs), len(rs) - len(lines))


def test_email_with_and_without_the_review_sections():
    from test_digest import mtg, tables
    from oira_digest import facts
    cur = tables([mtg("1", "R1"), mtg("2", "R2")])
    f = facts.compute(cur, tables([]), dt.date(2026, 11, 25))
    subj = render.subject(f)
    rv, _ = loaded()
    with_rv, without = render.body(f, rv), render.body(f)
    assert "## Arrived for review" in with_rv and "## Cleared review" in with_rv
    assert "## Arrived for review" not in without and "Cleared review" not in without
    assert with_rv.split("\n", 1)[0] == without.split("\n", 1)[0]       # the lead is about meetings either way
    assert with_rv.rstrip().endswith(render.FOOTER)
    assert render.style_problems(f, subj, with_rv) == []
