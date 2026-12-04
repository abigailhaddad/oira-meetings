"""Tests for oira_digest on small made-up tables (no network)."""
import datetime as dt

import pytest

import pandas as pd

from topic_mail import checks, posts

from oira_digest import data, facts, render
from oira_digest.text import SLUG, TOPIC, YAML

UTC = dt.timezone.utc


def tables(meetings, attendees=(), documents=()):
    mcols = ["month", "meeting_id", "rin", "meeting_datetime", "list_meeting_datetime", "agency", "rule_title", "stage",
             "meeting_type", "requestor", "requestor_name", "n_documents", "n_attendees", "url", "requestor_client"]
    m = pd.DataFrame([{c: "" for c in mcols} | x for x in meetings], columns=mcols).astype(str)
    a = pd.DataFrame(list(attendees), columns=["month", "meeting_id", "name", "affiliation", "participation"]).astype(str)
    d = pd.DataFrame(list(documents), columns=["month", "meeting_id", "document_id", "listed_title", "file_name", "title"]).astype(str)
    return {"meetings": m, "attendees": a, "documents": d}


def mtg(i, rin, t="11/20/2026 01:00 PM", typ="Scheduled", req="Org A", n_att="0", title=None, agency="1670-DHS/CISA"):
    return {"meeting_id": i, "rin": rin, "meeting_datetime": t, "agency": agency, "rule_title": title or f"Rule {rin}",
            "stage": "Final Rule Stage", "meeting_type": typ, "requestor": req, "n_attendees": n_att, "url": f"u{i}"}


def test_kind():
    fed = facts.federal_set(pd.DataFrame({"agency": ["2126-DOT/FMCSA", "1670-DHS/CISA"]}))
    for x in ["OMB", "OMB/OIRA", "HHS/CMS", "USDA Forest Service", "Department of the Treasury", "FMCSA", "EPA-OW",
              "OMB OIRA", "SBA Advocacy", "DOI-BLM", "ONRR"]:
        assert facts.kind(x, fed) == "federal", x
    for x in ["American Petroleum Institute", "API", "CMS Energy", "Far Chemical", "State", "Sierra Club", "DOW"]:
        assert facts.kind(x, fed) == "outside", x
    for x in ["SELF", "NONE", "", "  self "]:
        assert facts.kind(x, fed) == "individual", x


def test_norm_org():
    assert facts.norm_org("Hogan Lovells LLP") == facts.norm_org("Hogan Lovells US LLP") == facts.norm_org("hogan lovells")
    assert facts.norm_org("The Pew Charitable Trusts") == facts.norm_org("Pew Charitable Trusts")
    assert facts.norm_org("NRDC") != facts.norm_org("Natural Resources Defense Council")


def test_pick_uses_last_sent_only_when_it_was_last_week():
    cs = [{"rev": "c", "at": dt.datetime(2026, 11, 25, 22, tzinfo=UTC), "title": ""},
          {"rev": "b2", "at": dt.datetime(2026, 11, 19, 9, tzinfo=UTC), "title": ""},
          {"rev": "b", "at": dt.datetime(2026, 11, 18, 21, tzinfo=UTC), "title": ""},
          {"rev": "a", "at": dt.datetime(2026, 11, 11, 20, tzinfo=UTC), "title": ""}]
    p = data.pick(cs, [])
    assert p["week"] == dt.date(2026, 11, 23) and p["base"]["rev"] == "b2"
    p = data.pick(cs, [{"week": "2026-11-16", "head_rev": "b", "base_rev": "a"}])
    assert p["base"]["rev"] == "b"          # picks up b2's changes that the sent edition never saw
    p = data.pick(cs, [{"week": "2026-11-09", "head_rev": "a", "base_rev": "x"}])
    assert p["base"]["rev"] == "b2"         # an old sent edition doesn't stretch the window


def test_compute_new_updated_first_and_orgs():
    base = tables([mtg("1", "R1"), mtg("2", "R2", typ="Completed", req="Org B", n_att="1")],
                  [("", "2", "x", "Org B", "Teleconference")])
    cur = tables([mtg("1", "R1", t="11/10/2026 01:00 PM", typ="Completed", n_att="3"),
                  mtg("2", "R2", typ="Completed", req="Org B", n_att="1"),
                  mtg("3", "R3", req="Org A Inc."), mtg("4", "R1", req="Org C"), mtg("5", "R1", typ="No Show", req="Org D")],
                 [("", "1", "p", "Org A", "Teleconference"), ("", "1", "q", "OMB", "Teleconference"),
                  ("", "1", "r", "Org Z", "Did Not Attend"), ("", "2", "x", "Org B", "Teleconference")],
                 [("", "1", "100", "Slides", "s.pdf", "Slides")])
    f = facts.compute(cur, base, dt.date(2026, 11, 25))
    assert f["n_new"] == 3 and f["n_updated"] == 1
    ids = {x["meeting_id"] for x in f["meetings"]}
    assert ids == {"1", "3", "4", "5"}      # meeting 2 is unchanged
    r = {x["rin"]: x for x in f["rules"]}
    assert r["R1"]["week"] == 3 and not r["R1"]["first"] and r["R3"]["first"]
    m1 = next(x for x in f["meetings"] if x["meeting_id"] == "1")
    assert m1["outside"] == ["Org A"] and m1["federal"] == ["OMB"]   # Did Not Attend left out
    assert m1["handouts"][0]["url"].endswith("documentID=100") and m1["handouts"][0]["new"]
    assert [o["name"] for o in f["multi_orgs"]] == ["Org A"] and set(f["multi_orgs"][0]["rules"]) == {"R1", "R3"}
    assert [x["meeting_id"] for x in f["late"]] == ["1"]   # held Nov 10, attendees first seen by Nov 25
    assert [x["meeting_id"] for x in f["no_shows"]] == ["5"]
    subj = render.subject(f)
    body = render.body(f)
    assert subj == f"{TOPIC}: Rule R1 has the most meetings"   # the lead's rule, no date, no count
    # OIRA's agency names (agencies.yaml, code 1670) and who asked, in place of DHS/CISA and no requestors
    assert body.startswith("## Top item\n\nThis week's OIRA postings include 3 meetings on Rule R1, a rule from the "
                           "Department of Homeland Security's Cybersecurity and Infrastructure Security Agency, more "
                           "than any other rule. They were requested by Org A, Org C and Org D.\n")
    assert "DHS/CISA" not in body
    # the scheduled meetings are dated Nov 20, before the data was read (Nov 25): they are said to be past their date
    assert "## Meetings posted this week" in body and "- scheduled:" not in body
    assert "- still listed as scheduled when the data was read on November 25, after the date: " in body
    assert render.HOW in body
    assert not checks.footer_problems(body, render.HOW, YAML["repo_url"], claude=False)   # one footer line, last
    assert render.style_problems(f, subj, body) == []


def test_unchanged_week_is_empty():
    t = tables([mtg("1", "R1")])
    f = facts.compute(t, t, dt.date(2026, 11, 25))
    assert f["meetings"] == [] and f["rules"] == []


def test_style_catches_counts():
    f = {"rules": [], "multi_orgs": [], "meetings": []}
    assert render.style_problems(f, f"{TOPIC}: 12 new", "x\n\n" + render.HOW)
    assert render.style_problems(f, TOPIC, "3 rules and 4 groups\n" + render.HOW)
    assert render.style_problems(f, TOPIC, "x\n## Top 5\n" + render.HOW)


# ---- the subject (2026-11-30): topic name + the lead, short; no date ----

LONG = "Revision to Rules of Practice before the Patent Trial and Appeal Board"


def test_subject_follows_the_lead_and_fits():
    cur = tables([mtg(str(i), "R1", title=LONG) for i in range(5)] + [mtg("9", "R2")])
    f = facts.compute(cur, tables([]), dt.date(2026, 11, 25))
    subj = render.subject(f)
    # the title doesn't fit in 70 characters, and neither does "Cybersecurity and Infrastructure Security Agency rule
    # ...": whole options are dropped, never a title cut in half; the rule's own subject from its title stands in
    assert subj == f"{TOPIC}: most on the Patent Trial and Appeal Board rule"
    assert len(subj) <= render.SUBJECT_MAX_CHARS and "…" not in subj
    f["rules"][0]["agency_code"] = "0651"   # the Nov 23 edition's lead
    assert render.subject(f) == f"{TOPIC}: most on the Patent Trial and Appeal Board rule"
    assert not any(c.isdigit() for c in render.subject(f))   # house rule: no counts in the subject
    assert render.style_problems(f, subj, render.body(f)) == []


# 2026-12-01 review: the subjects of the Nov 16 and Nov 23 editions ("one rule has several meetings", "Patent and
# Trademark Office rule has several meetings") named neither the rule nor that it had the most. The leads, as
# reginfo.gov's data gave them (rebuilt with --week): Nov 16, ACHP's Section 106 rule, 5 meetings, next rule 3; Nov 23,
# PTO's PTAB rule, 5 meetings, next 4.
@pytest.mark.parametrize("agency,code,title,want", [
    ("3010-ACHP", "3010", "Amendments to the Implementing Regulations for Section 106 of the National Historic "
     "Preservation Act", "most on the Section 106 of the National Historic Preservation Act rule"),
    ("0651-DOC/PTO", "0651", LONG, "most on the Patent Trial and Appeal Board rule"),
    ("2060-EPA/OAR", "2060", "Nonroad Combustion Turbines Rule", "Nonroad Combustion Turbines Rule has the most meetings"),
])
def test_subject_says_which_rule_has_the_most(agency, code, title, want):
    cur = tables([mtg(str(i), "R1", title=title, agency=agency) for i in range(5)] + [mtg("9", "R2"), mtg("8", "R2"),
                                                                                       mtg("7", "R2")])
    f = facts.compute(cur, tables([]), dt.date(2026, 11, 25))
    assert f["rules"][0]["agency_code"] == code
    subj = render.subject(f)
    assert subj == f"{TOPIC}: {want}" and len(subj) <= render.SUBJECT_MAX_CHARS
    assert render.style_problems(f, subj, render.body(f)) == []
    assert "more than any other rule" in render.lead(f)[0]


def test_subject_when_rules_tie_says_several():
    cur = tables([mtg(str(i), "R1", title=LONG, agency="0651-DOC/PTO") for i in range(3)] +
                 [mtg(str(i), "R2", title="Other Rule") for i in range(5, 8)])
    f = facts.compute(cur, tables([]), dt.date(2026, 11, 25))
    lead_text, rin = render.lead(f)
    assert "more than any other rule" not in lead_text and "most" not in render.subject(f)
    assert render.subject(f) in (f"{TOPIC}: Patent and Trademark Office rule has several meetings",
                                 f"{TOPIC}: several meetings on Other Rule")


def test_subject_first_on_calendar():
    base = tables([mtg("1", "R1")])
    cur = tables([mtg("1", "R1"), mtg("2", "R2", title="Short Rule")])
    f = facts.compute(cur, base, dt.date(2026, 11, 25))
    assert render.lead(f)[1] == "R2"
    assert render.subject(f) == f"{TOPIC}: Short Rule on the meeting calendar for the first time"


def test_subject_with_no_meetings_is_the_topic_name():
    t = tables([mtg("1", "R1")])
    assert render.subject(facts.compute(t, t, dt.date(2026, 11, 25))) == TOPIC


def test_cut_at_word_no_ellipsis_no_dangling_word():
    assert render.cut_at_word("one two three", 13) == "one two three"
    assert render.cut_at_word("one two three", 9) == "one two"
    assert render.cut_at_word("one two three", 7) == "one two"
    assert render.cut_at_word("meetings on the Board", 16) == "meetings"   # not "meetings on the"
    assert "…" not in render.cut_at_word("a b c d e f g h i j", 5)


def test_subject_checks():
    lead = "This week's OIRA postings include 5 meetings on Rule 106, a rule from the Agency."
    assert render.subject_problems(f"{TOPIC}: 5 meetings on Rule 106", lead) == []
    assert any("date" in p for p in render.subject_problems(f"{TOPIC}: week of November 23, 2026", lead))
    assert any("date" in p for p in render.subject_problems(f"{TOPIC}: 5 meetings by Nov 23", lead))
    assert any("number the lead" in p for p in render.subject_problems(f"{TOPIC}: 6 meetings on Rule 106", lead))
    assert any("longer than" in p for p in render.subject_problems(f"{TOPIC}: 5 meetings on " + LONG, lead))
    # a date that is part of the lead's own rule title is allowed
    assert render.subject_problems(f"{TOPIC}: Rule of March 5", "Rule of March 5 (Agency) is on the calendar") == []


def test_markdown_escaping():
    assert render.esc("a [b] *c* _d_") == r"a \[b\] \*c\* \_d\_"


def test_post_front_matter(tmp_path):
    p = posts.write_post(tmp_path, TOPIC, SLUG, "2026-11-23", f'{TOPIC}: "x"', "body\n", sent_at="2026-11-25T23:00:00Z")
    assert p == tmp_path / "posts" / "oira" / "2026-11-23.md"
    assert not checks.post_problems(tmp_path, {SLUG: TOPIC})


def test_agency_names_are_oiras_and_kept_with_their_parent():
    """Same subagency name under different parents (Office of the Secretary) is never shown alone."""
    from oira_digest.text import AGENCIES
    assert AGENCIES["0651"] == {"name": "Patent and Trademark Office", "parent": "Department of Commerce"}
    assert render.agency_name({"agency_code": "2105", "agency": "DOT/OST"}) == \
        "the Department of Transportation's Office of the Secretary"
    assert render.agency_name({"agency_code": "0503", "agency": "USDA/AgSEC"}, short=True) == \
        "Office of the Secretary, Department of Agriculture"
    assert render.agency_name({"agency_code": "3010", "agency": "ACHP"}) == "the Advisory Council on Historic Preservation"
    assert render.agency_name({"agency_code": "9000", "agency": "FAR"}) == "DOD/GSA/NASA (FAR)"
    assert render.agency_name({"agency_code": "", "agency": "XYZ"}) == "XYZ"          # not in OIRA's list: the acronym
    assert facts.agency_code("0651-DOC/PTO") == "0651" and facts.agency_code("DOC/PTO") == ""


def test_lead_names_at_most_three_requestors():
    assert render.name_list(["A", "B"]) == "A and B"
    assert render.name_list(["A", "B", "C"]) == "A, B and C"
    assert render.name_list(["A", "B", "C", "D"]) == "A, B, C and others"
    assert render.name_list(["MEMA, The Vehicle Suppliers Association", "SEMI", "Microsoft", "X"]) == \
        "MEMA, The Vehicle Suppliers Association; SEMI; Microsoft and others"
    rule = {"meetings": [{"requestor": "Org B"}, {"requestor": "Org A"}, {"requestor": "Org A Inc."}, {"requestor": ""}]}
    assert render.requestors(rule) == ["Org A", "Org B"]   # most meetings first; one spelling per organization


def test_scheduled_split_by_whether_the_date_has_passed():
    base = tables([mtg("9", "R9")])
    cur = tables([mtg("9", "R9"), mtg("1", "R1", t="11/19/2026 01:30 PM"), mtg("2", "R1", t="11/30/2026 10:00 AM"),
                  mtg("3", "R2", t="11/25/2026 09:00 AM")])
    f = facts.compute(cur, base, dt.date(2026, 11, 25))
    body = render.body(f)
    up = "\n".join(x for x in body.split("\n") if x.startswith("- scheduled: "))      # one line per rule
    past = "\n".join(x for x in body.split("\n") if x.startswith("- still listed as scheduled"))
    assert "Nov 30, 10:00 AM" in up and "Nov 25, 9:00 AM" in up and "Nov 19" not in up   # the data's own day is not past
    assert "Nov 19, 1:30 PM" in past and "Nov 30" not in past


def test_held_line_attendees_clients_federal_and_individuals():
    """Edition of Nov 23, 2026 (CCDF rule, Nov 13 meeting): affiliations with commas ran together, the client
    repeated the requestor, "OMB" repeated "OMB/OIRA", and "affiliation self or none" read like a form field."""
    req = "MainStreet Legislative Consulting Services on behalf of Childcare Providers Association of Michigan"
    base = tables([mtg("9", "R9")])
    cur = tables([mtg("9", "R9"), mtg("1", "R1", typ="Completed", req=req, n_att="6") |
                  {"requestor_client": "Childcare Providers Association of Michigan (CPAOM)"}],
                 [("", "1", "a", "Board Chair, Childcare Providers Association of Michigan", "Teleconference"),
                  ("", "1", "b", "Managing Partner, MainStreet Legislative Consulting Services on behalf of CPAOM",
                   "Teleconference"),
                  ("", "1", "c", "Self", "Teleconference"), ("", "1", "d", "OMB/OIRA", "Teleconference"),
                  ("", "1", "e", "HHS/ACF", "Teleconference"), ("", "1", "f", "HHS/IOS", "Teleconference"),
                  ("", "1", "g", "OMB", "Teleconference")])
    f = facts.compute(cur, base, dt.date(2026, 11, 25))
    line = render.held_line(f["meetings"][0])
    assert f"requested by {req} · " in line and "(for " not in line
    assert ("attending: Board Chair, Childcare Providers Association of Michigan; Managing Partner, MainStreet "
            "Legislative Consulting Services on behalf of CPAOM · 1 attendee with no organization listed · "
            "federal: OMB/OIRA, HHS/ACF, HHS/IOS") in line
    assert "self or none" not in line


def test_client_shown_only_when_not_already_in_the_requestor():
    assert facts.client_in_requestor("Childcare Providers Association of Michigan (CPAOM)",
                                     "MainStreet on behalf of Childcare Providers Association of Michigan")
    assert not facts.client_in_requestor("Evolution Well Services", "Baker Botts L.L.P.")
    assert render.requested({"requestor": "Baker Botts L.L.P.", "requestor_client": "Evolution Well Services"}) == \
        "requested by Baker Botts L.L.P. (for Evolution Well Services)"


def test_dedupe_federal():
    assert facts.dedupe_federal(["OMB/OIRA", "HHS/ACF", "HHS/IOS", "OMB"]) == ["OMB/OIRA", "HHS/ACF", "HHS/IOS"]
    assert facts.dedupe_federal(["EPA", "OMB OIRA", "OIRA"]) == ["EPA", "OMB OIRA"]
    assert facts.dedupe_federal(["OMB", "DHS", "CISA"]) == ["OMB", "DHS", "CISA"]
    assert facts.dedupe_federal(["OMB/OIRA", "OMB OIRA"]) == ["OMB/OIRA"]


def test_archive_start_explained_once():
    base = tables([mtg("9", "R9"), mtg("8", "R1")])
    cur = tables([mtg("9", "R9"), mtg("8", "R1")] + [mtg(str(i), "R1") for i in range(1, 4)] +
                 [mtg(str(i), "R2") for i in range(4, 6)])
    f = facts.compute(cur, base, dt.date(2026, 11, 18))
    body = render.body(f)
    assert body.count("January 20, 2025 (the start of the current administration)") == 1
    assert body.count("January 20, 2025") == 1


def test_core_title_uses_only_the_titles_words():
    # 2026-12-01: "one rule has the most meetings" named nothing; the subject names the rule from its own title
    assert render.core_title("Amendments to the Implementing Regulations for Section 106 of the National Historic "
                             "Preservation Act") == "Section 106 of the National Historic Preservation Act"
    assert render.core_title("Revision to Rules of Practice before the Patent Trial and Appeal Board") == \
        "Patent Trial and Appeal Board"
    assert render.core_title("Cyber Incident Reporting for Critical Infrastructure Act (CIRCIA) Reporting "
                             "Requirements") == "CIRCIA Reporting Requirements"
    assert render.core_title("Nonroad Combustion Turbines Rule") == "Nonroad Combustion Turbines"
    assert render.core_title("Medicare Program; Hospital Outpatient Payment") == "Medicare Program; Hospital Outpatient Payment"
