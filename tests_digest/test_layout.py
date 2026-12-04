"""The readable layout (2026-12-04): ranking, abstracts, the Top item and Worth knowing, the glossary, nothing dropped,
no list glued to a line above. Made-up data and reginfo.gov page text; no network."""
import datetime as dt
import re

from topic_mail import checks

from oira_digest import abstracts, facts, rank, render, reviews
from oira_digest.text import YAML
from test_digest import mtg, tables
import test_reviews
import sys
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1] / "scripts"))
import reconcile_edition  # noqa: E402

PAGE = ('<td colspan="2"><b>Abstract:</b> <!DOCTYPE html>\n<html><head></head><body>\n<p>The Food Safety and Inspection '
        'Service (<span>FSIS</span>) is proposing to end line speed limits. A second sentence.</p>\n</body></html>&nbsp;\n</td>')


def week():
    cur = tables([mtg("1", "R1", title="Quiet Rule"), mtg("2", "R2", title="Busy Rule"), mtg("3", "R2"), mtg("4", "R2")])
    f = facts.compute(cur, tables([]), dt.date(2026, 11, 25))
    rv, _ = test_reviews.loaded()
    return f, rv


def test_score_orders_by_flags_then_stage_then_meetings():
    f, rv = week()
    ranked = rank.build(f, rv)
    by = {it["rin"]: it for it in ranked}
    assert ranked[0]["rin"] == "0938-AV84"            # economically significant and major, review cleared
    assert by["0938-AV84"]["score"] > by["3060-AL94"]["score"] > by["0910-ZE08"]["score"]   # ES beats no flag
    assert by["R2"]["score"] > by["R1"]["score"]      # three meetings beat one
    assert by["0938-AV84"]["es"] and by["0938-AV84"]["major"] and by["0938-AV84"]["reviews"][0]["days"] == 13
    assert rank.base_stage("Proposed Rule Stage") == rank.base_stage("Proposed Rule") == "Proposed Rule"
    feat = rank.featured(ranked)
    assert feat[0] is ranked[0] and len(feat) <= rank.MAX_FEATURED
    assert all(it["score"] >= rank.MIN_FEATURED_SCORE for it in feat[1:])
    assert by["0910-ZE08"] not in feat                # an unflagged notice is not worth a description


def test_without_review_data_the_meetings_decide():
    f, _ = week()
    assert rank.build(f, None)[0]["rin"] == "R2"
    assert render.subject(f) == f"{YAML['topic']}: Busy Rule has the most meetings"


def test_review_led_subject_and_lead_have_no_date_or_count():
    f, rv = week()
    subj = render.subject(f, rv)
    assert subj.endswith("cleared OIRA review")
    assert all(n in render.lead(f, rv)[0] for n in re.findall(r"\d+", subj))      # a number only if the lead's title has it
    assert render.style_problems(f, subj, render.body(f, rv), rv) == []


def test_abstract_parsing_and_trimming():
    assert abstracts.parse_abstract(PAGE).startswith("The Food Safety and Inspection Service (FSIS) is proposing")
    assert abstracts.trim(abstracts.parse_abstract(PAGE)) == ("The Food Safety and Inspection Service (FSIS) is "
                                                              "proposing to end line speed limits. A second sentence.")
    assert abstracts.sentences("The U.S. Army, e.g. Fort X, did it. Next one.") == ["The U.S. Army, e.g. Fort X, did it.", "Next one."]
    long = "One " + "word " * 120 + "end, then more words here. Next."
    cut = abstracts.trim(long)
    assert len(cut) <= abstracts.HARD_MAX + 1 and cut.endswith("…")
    assert abstracts.latest_pub('a href="/x/eAgendaViewRule?pubId=202504&RIN=1-A">a href="eAgendaViewRule?pubId=202510&RIN=1-A"', "1-A") == "202510"


def test_fetch_all_is_polite_cached_and_never_raises(tmp_path):
    calls, naps = [], []

    def get(url):
        calls.append(url)
        if "BAD" in url:
            raise OSError("down")
        rin = url.split("RIN=")[1]
        return f'eAgendaViewRule?pubId=202510&RIN={rin}' if "pubId" not in url else PAGE

    cache = tmp_path / "c.json"
    found, log = abstracts.fetch_all(["0000-AA01", "0000-BAD1", "0000-AA01"], cache, get, pause=2, sleep=naps.append)
    assert list(found) == ["0000-AA01"] and "0000-BAD1" in log["abstracts_failed"]
    assert len(calls) == 3 and all(n == 2 for n in naps)   # two requests for the good RIN, one for the bad, paused between
    # the listing page of a RIN must name that RIN's own pubId links
    found2, log2 = abstracts.fetch_all(["0000-AA01"], cache, get, sleep=naps.append)
    assert not log2["abstracts_asked"] and len(calls) == 3 and "0000-AA01" in found2


def test_top_item_worth_knowing_and_glossary():
    f, rv = week()
    ranked = rank.build(f, rv)
    ab = {it["rin"]: {"abstract": f"What {it['rin']} does. More.", "url": f"https://x/{it['rin']}"} for it in rank.featured(ranked)}
    body = render.body(f, rv, ab)
    assert body.startswith("## Top item\n\n") and "\n## Worth knowing\n" in body
    assert "What 0938-AV84 does. More." in body and "(https://x/0938-AV84)" in body
    top, rest = body.split("## Worth knowing")
    assert "*Why it stands out:* Economically significant; major rule; OIRA's review ended November 17: cleared with changes after 13 days under review" in top
    # glossary: OIRA always, and exactly the terms the email uses
    terms = body.split("Terms used here:")[1].split("\n")[0]
    assert "*OIRA*:" in terms and "*economically significant*:" in terms and "*major rule*:" in terms
    assert "*cleared with changes*:" in terms and "*withdrawn from review*:" in terms
    assert "*interim final rule*" not in terms
    for term in ("economically significant", "major rule", "cleared with changes"):
        assert term in body.split("Terms used here:")[0].lower()


def test_no_list_is_glued_to_a_line_above_and_style_passes():
    f, rv = week()
    body = render.body(f, rv)
    assert checks.list_problems(body) == []
    assert not checks.footer_problems(body, render.HOW, YAML["repo_url"], claude=False)
    # a quiet edition (no review data, no abstracts) too
    assert checks.list_problems(render.body(f)) == []
    # the check does catch a glued list
    assert checks.list_problems("*label*\n- a\n- b")


def test_every_review_and_meeting_is_in_the_email_once_or_grouped():
    f, rv = week()
    body = render.body(f, rv)
    for r in rv["arrived"] + rv["cleared"]:
        assert f"textfield={r['rin']})" in body, r["rin"]
    for x in f["meetings"]:
        assert f"({x['url']})" in body, x["meeting_id"]


def test_alike_reviews_share_a_line_and_say_their_common_words_once():
    rs = test_reviews._many(0, 0)
    base = {"agency_code": "9000", "agency": "FAR", "stage": "Proposed Rule", "es": False, "major": False, "decision": "",
            "url": "u", "flag": False}
    rs = [dict(base, rin=f"9000-AO{i}0", title=f"Federal Acquisition Regulation (FAR); Case {i}, Overhaul") for i in range(1, 5)]
    out = test_reviews._section(rs)
    lines = test_reviews._lines(out)
    assert len(lines) == 1 and 'titles all begin "Federal Acquisition Regulation (FAR); Case"' in lines[0]
    assert all(f"[9000-AO{i}0](" in lines[0] for i in range(1, 5))


def test_reconcile_finds_what_a_rebuild_dropped():
    f, rv = week()
    new = render.body(f, rv)
    old = ("---\ntopic: x\n---\n## Cleared review\n\n- [0938-AV84](https://www.reginfo.gov/public/Forward?SearchTarget=RegReview&textfield=0938-AV84) "
           "CY 2027 Inpatient Hospital Deductible and Hospital and Extended Care Services Coinsurance Amounts (CMS-8092) · "
           "Notice · economically significant · major rule · cleared with changes\n")
    assert reconcile_edition.reconcile(old, new) == []
    gone = old + "- [9999-ZZ99](https://www.reginfo.gov/public/Forward?SearchTarget=RegReview&textfield=9999-ZZ99) Lost Rule · X · Final Rule\n"
    probs = reconcile_edition.reconcile(gone, new)
    assert any("9999-ZZ99" in p for p in probs)
    assert reconcile_edition.reconcile(old.replace("cleared with changes", "withdrawn from review"), new)   # a lost conclusion


def test_trim_does_not_stop_inside_a_citation():
    from oira_digest.abstracts import trim
    a = ("The Ryan Haight Online Pharmacy Consumer Protection Act of 2008 (the Act) (Pub. L. 110-425) amended the "
         "Controlled Substances Act. The Act allows a special registration for telemedicine. " + "More text here. " * 30)
    out = trim(a)
    assert out.count("(") == out.count(")") and not out.endswith("(Pub.")
    assert out.startswith("The Ryan Haight") and "110-425)" in out


def test_a_final_rule_described_in_proposal_words_says_so():
    from oira_digest import render
    abstracts = {"X": {"abstract": "FSIS is proposing to amend the pork inspection regulations.", "url": "u"}}
    final = render.what_it_does({"rin": "X", "stage": "Final Rule"}, abstracts)
    proposed = render.what_it_does({"rin": "X", "stage": "Proposed Rule"}, abstracts)
    assert "written when the rule was proposed" in final and "FSIS is proposing" in final
    assert "written when" not in proposed
