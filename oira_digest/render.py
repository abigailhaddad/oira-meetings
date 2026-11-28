"""Subject and Markdown body, written entirely by code. House style: a short lead with at most one number, bullets
that are changes, no counts in the subject or headings, one bottom line linking to the methods page."""
from __future__ import annotations

import datetime as dt
import re

from .facts import ARCHIVE_START, MANY, when

HOW = "https://data-stories.abigailhaddad.com/oira/#how"
REPO = "https://github.com/abigailhaddad/oira-meetings"
FOOTER = f"[How this is made]({HOW}) · [Code]({REPO})"
MAX_BULLETS = 6


def esc(s: str) -> str:
    return re.sub(r"([\\`*_\[\]<>#|])", r"\\\1", str(s))


def short_when(s: str) -> str:
    t = when(s)
    if not t:
        return s
    return f"{t:%b} {t.day}, {t.hour % 12 or 12}:{t:%M} {'AM' if t.hour < 12 else 'PM'}"


def short_date(s: str) -> str:
    t = when(s)
    return f"{t:%b} {t.day}" if t else s


def week_label(week: dt.date) -> str:
    return f"{week:%B} {week.day}, {week.year}"


def subject(week: dt.date) -> str:
    return f"OIRA meetings: week of {week_label(week)}"


def plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def lead(f: dict) -> tuple[str, str | None]:
    """(lead sentence, rin it is about or None). At most one number outside rule titles and organization names."""
    rules = f["rules"]
    top = rules[0] if rules else None
    if top and top["week"] >= MANY:
        alone = len(rules) == 1 or rules[1]["week"] < top["week"]
        s = (f"This week's OIRA postings include {top['week']} meetings on {top['agency']}'s {esc(top['title'])}"
             + (", more than any other rule" if alone else "")
             + ("; they are its first on record." if top["first"] else "."))
        return s, top["rin"]
    firsts = [r for r in rules if r["first"]]
    if firsts:
        r = firsts[0]
        who = sorted({x["requestor"] for x in r["meetings"] if x["requestor"]})
        by = f", requested by {esc(who[0])}" if len(who) == 1 else ""
        return f"{esc(r['title'])} ({r['agency']}) is on OIRA's meeting calendar for the first time on record{by}.", r["rin"]
    if f["multi_orgs"]:
        o = f["multi_orgs"][0]
        titles = list(o["rules"].values())
        return (f"{esc(o['name'])} has meetings on more than one rule this week, among them "
                f"{esc(titles[0])} and {esc(titles[1])}."), None
    if top:
        x = top["meetings"][0]
        return f"A quiet week at OIRA: the newest posting is {esc(x['requestor'])} on {esc(top['title'])} ({top['agency']}).", top["rin"]
    return "", None


def bullets(f: dict, lead_rin: str | None) -> list[str]:
    out = []
    for r in f["rules"]:
        if r["week"] >= 2 and r["rin"] != lead_rin:
            out.append(f"{esc(r['title'])} ({r['agency']}): {plural(r['week'], 'meeting')} in this week's postings, "
                       f"{r['total']} listed since {ARCHIVE_START}.")
    out = out[:3]
    if f["rules"] and f["rules"][0]["rin"] == lead_rin and f["rules"][0]["week"] >= MANY:
        r = f["rules"][0]
        out.insert(0, f"Reginfo.gov lists {r['total']} meetings on it since {ARCHIVE_START}." if r["total"] > r["week"]
                   else f"Reginfo.gov lists no other meetings on it since {ARCHIVE_START}.")
    firsts = [r for r in f["rules"] if r["first"] and r["rin"] != lead_rin]
    if firsts:
        names = "; ".join(f"{esc(r['title'])} ({r['agency']})" for r in firsts[:4])
        more = f"; and {len(firsts) - 4} more" if len(firsts) > 4 else ""
        out.append(f"First meetings on record: {names}{more}.")
    for o in f["multi_orgs"][:3]:
        titles = "; ".join(esc(t) for t in list(o["rules"].values())[:4])
        out.append(f"{esc(o['name'])}: meetings on {len(o['rules'])} rules ({titles}).")
    for x in f["no_shows"][:2]:
        out.append(f"No show: {esc(x['requestor'])}, on {esc(x['rule_title'])} ({short_date(x['when'])}).")
    for x in sorted(f["late"], key=lambda x: -x["days"])[:2]:
        out.append(f"Posted late: the {short_date(x['when'])} meeting on {esc(x['rule_title'])}, requested by "
                   f"{esc(x['requestor'])}, appeared with its attendee list only this week, {x['days']} days after it "
                   f"took place.")
    return out[:MAX_BULLETS]


def rule_head(r: dict) -> str:
    return f"**[{esc(r['title'])}]({r['url']})** · {r['agency']} · RIN {r['rin']} · {r['stage']}"


def held_line(x: dict) -> str:
    parts = [f"[{short_when(x['when'])}]({x['url']})"]
    req = f"requested by {esc(x['requestor'])}" if x["requestor"] else "no requestor listed"
    if x["requestor_client"]:
        req += f" (for {esc(x['requestor_client'])})"
    parts.append(req)
    if x["status"] == "No Show":
        parts.append("marked No Show")
    who = []
    if x["outside"]:
        who.append("attending: " + ", ".join(esc(o) for o in x["outside"]))
    if x["individuals"]:
        who.append(plural(x["individuals"], "attendee") + " with affiliation self or none")
    if x["federal"]:
        who.append("federal: " + ", ".join(esc(o) for o in x["federal"]))
    if who:
        parts.append("; ".join(who))
    elif x["status"] != "No Show":
        parts.append("no attendees listed")
    if x["handouts"]:
        parts.append("handouts: " + ", ".join(f"[{esc(h['title'])}]({h['url']})" for h in x["handouts"]))
    return "- " + " · ".join(parts)


def scheduled_line(x: dict) -> str:
    req = f"requested by {esc(x['requestor'])}" if x["requestor"] else "no requestor listed"
    if x["requestor_client"]:
        req += f" (for {esc(x['requestor_client'])})"
    return f"- [{short_when(x['when'])}]({x['url']}) · {req}"


def section(f: dict, status: str) -> list[str]:
    out = []
    for r in f["rules"]:
        ms = [x for x in r["meetings"] if (x["status"] == "Scheduled") == (status == "Scheduled")]
        if not ms:
            continue
        out += ["", rule_head(r), ""]
        out += [scheduled_line(x) if status == "Scheduled" else held_line(x) for x in ms]
    return out


def body(f: dict) -> str:
    text, rin = lead(f)
    out = [text, ""]
    bl = bullets(f, rin)
    if bl:
        out += [f"- {b}" for b in bl] + [""]
    if f["held"]:
        out += ["## Held", "", "Meetings whose attendee lists or handouts were posted this week."] + section(f, "Held") + [""]
    if f["scheduled"]:
        out += ["## Scheduled", "", "Newly on the calendar. Attendees and handouts are posted after a meeting is held."]
        out += section(f, "Scheduled") + [""]
    out += [FOOTER]
    return "\n".join(out).strip() + "\n"


def style_problems(f: dict, subj: str, text: str) -> list[str]:
    """House-style checks the email must pass before it is saved or sent."""
    probs = []
    if re.search(r"\d", re.sub(r"week of [A-Z][a-z]+ \d{1,2}, \d{4}", "", subj)):
        probs.append("subject has a number other than the week's date")
    first = text.split("\n", 1)[0]
    stripped = first
    for r in f["rules"]:
        stripped = stripped.replace(esc(r["title"]), "").replace(r["agency"], "")
    for o in f["multi_orgs"]:
        stripped = stripped.replace(esc(o["name"]), "")
    for x in f["meetings"]:
        stripped = stripped.replace(esc(x["requestor"]), "")
    if len(re.findall(r"\d+", stripped)) > 1:
        probs.append(f"lead has more than one number: {first!r}")
    for h in re.findall(r"^#+ .*$", text, flags=re.M):
        if re.search(r"\d", h):
            probs.append(f"heading has a number: {h!r}")
    if HOW not in text:
        probs.append("no methods link")
    return probs
