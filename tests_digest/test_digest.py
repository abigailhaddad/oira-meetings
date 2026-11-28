"""Tests for oira_digest on small made-up tables (no network)."""
import datetime as dt

import pandas as pd

from oira_digest import data, facts, posts, render

UTC = dt.timezone.utc


def tables(meetings, attendees=(), documents=()):
    mcols = ["month", "meeting_id", "rin", "meeting_datetime", "list_meeting_datetime", "agency", "rule_title", "stage",
             "meeting_type", "requestor", "requestor_name", "n_documents", "n_attendees", "url", "requestor_client"]
    m = pd.DataFrame([{c: "" for c in mcols} | x for x in meetings], columns=mcols).astype(str)
    a = pd.DataFrame(list(attendees), columns=["month", "meeting_id", "name", "affiliation", "participation"]).astype(str)
    d = pd.DataFrame(list(documents), columns=["month", "meeting_id", "document_id", "listed_title", "file_name", "title"]).astype(str)
    return {"meetings": m, "attendees": a, "documents": d}


def mtg(i, rin, t="11/20/2026 01:00 PM", typ="Scheduled", req="Org A", n_att="0", title=None):
    return {"meeting_id": i, "rin": rin, "meeting_datetime": t, "agency": "1670-DHS/CISA", "rule_title": title or f"Rule {rin}",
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
    subj = render.subject(dt.date(2026, 11, 23))
    body = render.body(f)
    assert subj == "OIRA meetings: week of November 23, 2026"
    assert body.startswith("This week's OIRA postings include 3 meetings on DHS/CISA's Rule R1")
    assert "## Held" in body and "## Scheduled" in body and render.HOW in body
    assert body.rstrip().splitlines()[-1] == render.FOOTER   # one footer line, last
    assert render.FOOTER == ("[How this is made](https://data-stories.abigailhaddad.com/oira/#how) · "
                             "[Code](https://github.com/abigailhaddad/oira-meetings)")
    assert render.style_problems(f, subj, body) == []


def test_unchanged_week_is_empty():
    t = tables([mtg("1", "R1")])
    f = facts.compute(t, t, dt.date(2026, 11, 25))
    assert f["meetings"] == [] and f["rules"] == []


def test_style_catches_counts():
    f = {"rules": [], "multi_orgs": [], "meetings": []}
    assert render.style_problems(f, "OIRA meetings: 12 new", "x\n\n" + render.HOW)
    assert render.style_problems(f, "OIRA meetings: week of November 23, 2026", "3 rules and 4 groups\n" + render.HOW)
    assert render.style_problems(f, "OIRA meetings: week of November 23, 2026", "x\n## Top 5\n" + render.HOW)


def test_markdown_escaping():
    assert render.esc("a [b] *c* _d_") == r"a \[b\] \*c\* \_d\_"


def test_post_front_matter(tmp_path):
    p = posts.write_post(tmp_path, "2026-11-23", 'OIRA meetings: "x"', "body\n", sent_at="2026-11-25T23:00:00Z")
    assert p == tmp_path / "posts" / "oira" / "2026-11-23.md"
    t = p.read_text()
    assert t.startswith('---\ntopic: "OIRA meetings"\nslug: oira\nweek: 2026-11-23\nsubject: "OIRA meetings: \\"x\\""\n')
