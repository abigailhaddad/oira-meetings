"""Dec 21, 2026 review: the meetings section was half the email (ten Section 106 meetings with full attendee lists)."""
import re

from oira_digest import render


def held(i, req, status="Held", handouts=(), client=""):
    return {"meeting_id": str(i), "when": f"12/0{i % 9 + 1}/2026 01:00 PM", "url": f"https://www.reginfo.gov/m{i}",
            "requestor": req, "requestor_client": client, "status": status, "outside": [f"{req} staff"],
            "individuals": 0, "federal": ["OMB"], "handouts": [{"title": "h", "url": "x"}] * len(handouts)}


def test_a_rule_with_many_held_meetings_gets_one_line_naming_every_requestor():
    xs = [held(i, f"Group {i}", handouts=[1] if i % 2 else []) for i in range(1, 6)]
    xs.append(held(6, "Holland & Knight LLP", status="No Show", client="Mille Lacs Band of Ojibwe"))
    line = render.compact_held(xs)
    assert line.startswith("- 6 meetings, requested by Group 1; Group 2; Group 3; Group 4; Group 5; "
                           "Holland & Knight LLP (for Mille Lacs Band of Ojibwe): "), line
    assert all(f"({x['url']})" in line for x in xs)                 # every meeting is still a link
    assert "marked No Show: Holland & Knight LLP (for Mille Lacs Band of Ojibwe)" in line
    assert "handouts posted for 3 of them" in line
    assert "attending" not in line and "federal" not in line
    assert len(re.findall(r"\]\(", line)) == 6


def test_a_rule_with_few_meetings_keeps_a_line_each():
    xs = [held(i, f"Group {i}") for i in range(1, 1 + render.COMPACT_OVER)]
    f = {"head_date": "2026-12-16"}
    it = {"meetings": xs, "title": "R", "url": "u", "rin": "R1", "stage": "Final Rule Stage", "agency": "1670-DHS/CISA"}
    out = render.meetings_section(f, [it], set())
    assert sum(1 for l in out if l.startswith("- [")) == render.COMPACT_OVER
