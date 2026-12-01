"""Subject and Markdown body, written entirely by code. House style: a short lead with at most one number, bullets
that are changes, no counts in the subject or headings, one bottom line linking to the methods page."""
from __future__ import annotations

import datetime as dt
import re

from .facts import MANY, client_in_requestor, norm_org, when
from .reviews import MAX_SHOWN, REVIEW_PAGE
from topic_mail import footer

from .text import AGENCIES, HOW, TEXT, TOPIC, YAML, count, t

ARCHIVE_START = YAML["archive_start"]
ARCHIVE_START_NOTE = YAML["archive_start_note"]
CONCLUSIONS = YAML["conclusions"]
FOOTER = footer(HOW, YAML["repo_url"], claude=False)   # code-only topic: no Claude text
MAX_BULLETS = 6
MAX_NAMES = 3      # requestors named in the lead; more become "and others"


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


def agency_name(r: dict, short: bool = False) -> str:
    """OIRA's name for a rule's (or meeting's) agency, from agencies.yaml by its code: 'the Department of Commerce's
    Patent and Trademark Office' in a sentence, 'Patent and Trademark Office, Department of Commerce' when short.
    A code OIRA's list doesn't have falls back to the data's acronym (DOC/PTO); run.py logs it."""
    a = AGENCIES.get(r.get("agency_code", ""))
    if not a:
        return r["agency"]
    if a.get("parent"):
        return t("agency_sub_short" if short else "agency_sub", name=a["name"], parent=a["parent"])
    if short:
        return t("agency_top_short", name=a["name"])
    return t("agency_top_bare" if a["name"].split()[0].isupper() else "agency_top", name=a["name"])


def name_list(names: list[str]) -> str:
    """'A, B and C', or 'A, B, C and others' past MAX_NAMES. Semicolons when a name has a comma in it."""
    shown = names[:MAX_NAMES]
    sep = "; " if any("," in n for n in shown) else ", "
    if len(names) > MAX_NAMES:
        return sep.join(shown) + t("list_others")
    return shown[0] if len(shown) == 1 else sep.join(shown[:-1]) + t("list_and") + shown[-1]


def requestors(r: dict) -> list[str]:
    """A rule's requestors this week, most meetings first, then in meeting order; one spelling per organization."""
    seen: dict[str, list] = {}
    for i, x in enumerate(r["meetings"]):
        if x["requestor"]:
            e = seen.setdefault(norm_org(x["requestor"]), [x["requestor"], 0, i])
            e[1] += 1
    return [e[0] for e in sorted(seen.values(), key=lambda e: (-e[1], e[2]))]


def lead_pick(f: dict) -> tuple[str | None, dict | None]:
    """What the lead is about: ('many', rule), ('first', rule), ('multi_org', organization), ('quiet', rule) or
    (None, None) when there are no meetings. lead() and subject() both use it, so the subject is always about the
    lead."""
    rules = f["rules"]
    top = rules[0] if rules else None
    if top and top["week"] >= MANY:
        return "many", top
    firsts = [r for r in rules if r["first"]]
    if firsts:
        return "first", firsts[0]
    if f["multi_orgs"]:
        return "multi_org", f["multi_orgs"][0]
    if top:
        return "quiet", top
    return None, None


# Most inboxes show 60-70 characters of a subject on a phone (the same cap as federal-ja-documents, 2026-11-29).
SUBJECT_MAX_CHARS = 85   # 2026-12-01: room for "most on the <rule> rule" (the rule, not "one rule")
# Words a subject cut short should not end on.
_DANGLING = frozenset({"a", "an", "and", "or", "of", "the", "for", "on", "in", "to", "at", "by", "with", "under",
                       "after", "from", "as", "its", "their", "while", "amid", "up"})


def cut_at_word(s: str, n: int) -> str:
    """s cut at a word boundary to at most n characters, with no ellipsis and no small word or punctuation left
    dangling at the cut."""
    s = " ".join(s.split())
    if len(s) <= n:
        return s
    words = s[:n + 1].split()
    if s[n] != " ":   # the last word runs past n
        words.pop()
    while words and (words[-1].lower().strip(",;:") in _DANGLING or words[-1] in {"—", "-", "–", "&"}):
        words.pop()
    return " ".join(words).rstrip(",;:—–-")


SUBJECT_OPTIONS = {"many": "subject_many", "first": "subject_first", "multi_org": "subject_multi_org",
                   "quiet": "subject_quiet", "most": "subject_most"}   # lead_pick()'s kind: its text.yaml options


def subject_agency(r: dict) -> str:
    """OIRA's name for the rule's agency, without its parent department (the data's acronym if OIRA's list lacks it)."""
    a = AGENCIES.get(r.get("agency_code", ""))
    return a["name"] if a else r["agency"]


def most(f: dict, top: dict) -> bool:
    """Whether the lead's rule has more meetings this week than any other (the lead then says so)."""
    rules = f["rules"]
    return len(rules) == 1 or rules[1]["week"] < top["week"]


_BOILERPLATE = re.compile(
    r"^(?:(?:proposed|final|interim final)\s+)?(?:amendments?|revisions?|updates?|changes|modifications?)\s+to\s+(?:the\s+)?"
    r"(?:implementing\s+)?(?:regulations|rules)(?:\s+of\s+practice)?\s+(?:for|before|under|implementing|governing)\s+"
    r"(?:the\s+)?", re.I)
_ACRONYM = re.compile(r"\(([A-Z][A-Z0-9&-]{2,})\)\s*(.*)$")


def core_title(title: str) -> str:
    """The rule's own subject from its title, for a subject line it doesn't fit whole (2026-12-01: "one rule has the
    most meetings" named nothing). Words only from the title: the acronym the title defines and what follows it
    ("CIRCIA Reporting Requirements"); else the title without a leading "Amendments to the Implementing Regulations
    for" ("Section 106 of the National Historic Preservation Act"); a trailing "Rule" is dropped (the subject adds it)."""
    t = " ".join((title or "").split())
    m = _ACRONYM.search(t)
    core = (m.group(1) + (" " + m.group(2) if m.group(2) else "")) if m else _BOILERPLATE.sub("", t)
    return re.sub(r"\s+(?:rule|rules)$", "", core, flags=re.I).strip() or t


def subject(f: dict) -> str:
    """'<topic>: <the lead, short>'. No date. The first option for the lead's kind that fits SUBJECT_MAX_CHARS;
    otherwise the last, cut at a word. A 'many' lead whose rule has the most meetings uses the 'most' options. No
    meetings: the topic name alone."""
    kind, x = lead_pick(f)
    if kind is None:
        return TOPIC
    if kind == "many" and most(f, x):
        kind = "most"
    if kind == "multi_org":
        kw = dict(org=x["name"])
    else:
        kw = dict(title=x["title"], agency=subject_agency(x), core=core_title(x["title"]))
    opts = [o.format(**kw) for o in TEXT[SUBJECT_OPTIONS[kind]]]
    for o in opts:
        s = t("subject", topic=TOPIC, top=o)
        if len(s) <= SUBJECT_MAX_CHARS:
            return s
    return cut_at_word(t("subject", topic=TOPIC, top=opts[-1]), SUBJECT_MAX_CHARS)


def lead(f: dict) -> tuple[str, str | None]:
    """(lead sentence, rin it is about or None). At most one number outside rule titles and organization names."""
    rules = f["rules"]
    kind, top = lead_pick(f)
    if kind == "many":
        alone = most(f, top)
        s = t("lead_many", n=top["week"], agency=agency_name(top), title=esc(top["title"]),
              alone=t("lead_many_alone") if alone else "", first=t("lead_many_first") if top["first"] else "")
        who = requestors(top)
        if who:
            s += t("lead_many_by", who=name_list([esc(w) for w in who]))
        return s, top["rin"]
    if kind == "first":
        r = top
        who = requestors(r)
        by = t("lead_first_by", who=name_list([esc(w) for w in who])) if who else ""
        return t("lead_first", title=esc(r["title"]), agency=agency_name(r, short=True), by=by), r["rin"]
    if kind == "multi_org":
        o = top
        titles = list(o["rules"].values())
        return t("lead_multi_org", name=esc(o["name"]), a=esc(titles[0]), b=esc(titles[1])), None
    if kind == "quiet":
        x = top["meetings"][0]
        return t("lead_quiet", requestor=esc(x["requestor"]), title=esc(top["title"]),
                 agency=agency_name(top, short=True)), top["rin"]
    return "", None


def bullets(f: dict, lead_rin: str | None) -> list[str]:
    out = []
    for r in f["rules"]:
        if r["week"] >= 2 and r["rin"] != lead_rin:
            out.append(t("bullet_rule_week", title=esc(r["title"]), agency=agency_name(r, short=True),
                         meetings=count("meetings", r["week"]),
                         total=r["total"], start=ARCHIVE_START))
    out = out[:3]
    if f["rules"] and f["rules"][0]["rin"] == lead_rin and f["rules"][0]["week"] >= MANY:
        r = f["rules"][0]
        out.insert(0, t("bullet_lead_total", total=r["total"], start=ARCHIVE_START) if r["total"] > r["week"]
                   else t("bullet_lead_no_other", start=ARCHIVE_START))
    if out and ARCHIVE_START in out[0]:   # the first mention says what the date is
        out[0] = out[0].replace(ARCHIVE_START, ARCHIVE_START + ARCHIVE_START_NOTE, 1)
    firsts = [r for r in f["rules"] if r["first"] and r["rin"] != lead_rin]
    if firsts:
        names = "; ".join(f"{esc(r['title'])} ({agency_name(r, short=True)})" for r in firsts[:4])
        more = t("bullet_firsts_more", n=len(firsts) - 4) if len(firsts) > 4 else ""
        out.append(t("bullet_firsts", names=names, more=more))
    for o in f["multi_orgs"][:3]:
        titles = "; ".join(esc(t) for t in list(o["rules"].values())[:4])
        out.append(t("bullet_multi_org", name=esc(o["name"]), n=len(o["rules"]), titles=titles))
    for x in f["no_shows"][:2]:
        out.append(t("bullet_no_show", requestor=esc(x["requestor"]), title=esc(x["rule_title"]), date=short_date(x["when"])))
    for x in sorted(f["late"], key=lambda x: -x["days"])[:2]:
        out.append(t("bullet_late", date=short_date(x["when"]), title=esc(x["rule_title"]), requestor=esc(x["requestor"]),
                     days=x["days"]))
    return out[:MAX_BULLETS]


def rule_head(r: dict) -> str:
    return t("rule_head", title=esc(r["title"]), url=r["url"], agency=agency_name(r, short=True), rin=r["rin"],
             stage=r["stage"])


def requested(x: dict) -> str:
    """'requested by X (for Y)'; the client is left out when its name is already in the requestor's text."""
    req = t("requested_by", requestor=esc(x["requestor"])) if x["requestor"] else t("no_requestor")
    if x["requestor_client"] and not client_in_requestor(x["requestor_client"], x["requestor"]):
        req += t("for_client", client=esc(x["requestor_client"]))
    return req


def held_line(x: dict) -> str:
    """Parts are separated by ' · ', so a list inside a part can use semicolons."""
    parts = [f"[{short_when(x['when'])}]({x['url']})", requested(x)]
    if x["status"] == "No Show":
        parts.append(t("marked_no_show"))
    who = []
    if x["outside"]:
        who.append(t("attending", orgs=t("attending_sep").join(esc(o) for o in x["outside"])))
    if x["individuals"]:
        who.append(count("individuals", x["individuals"]))
    if x["federal"]:
        who.append(t("federal", orgs=", ".join(esc(o) for o in x["federal"])))
    if who:
        parts += who
    elif x["status"] != "No Show":
        parts.append(t("no_attendees"))
    if x["handouts"]:
        parts.append(t("handouts", links=", ".join(f"[{esc(h['title'])}]({h['url']})" for h in x["handouts"])))
    return "- " + " · ".join(parts)


def scheduled_line(x: dict) -> str:
    return f"- [{short_when(x['when'])}]({x['url']}) · {requested(x)}"


def past_date(x: dict, f: dict) -> bool:
    """A scheduled meeting dated before the day this edition's data was read (facts' head_date)."""
    w = when(x["when"])
    return bool(w) and w.date() < dt.date.fromisoformat(f["head_date"])


def section(f: dict, status: str) -> list[str]:
    """status: 'Held', 'Scheduled' (dated on or after the data's date) or 'Past' (scheduled, dated before it)."""
    out = []
    for r in f["rules"]:
        ms = [x for x in r["meetings"] if (x["status"] == "Scheduled") == (status != "Held")
              and (status == "Held" or past_date(x, f) == (status == "Past"))]
        if not ms:
            continue
        out += ["", rule_head(r), ""]
        out += [held_line(x) if status == "Held" else scheduled_line(x) for x in ms]
    return out


def day(d: dt.date) -> str:
    return f"{d:%B} {d.day}"


def review_line(r: dict, cleared: bool) -> str:
    """[RIN](search link) title · agency · stage · flags · (cleared) OIRA's conclusion in plain words."""
    parts = [t("review_link", rin=r["rin"], url=r["url"], title=esc(r["title"])), agency_name(r, short=True),
             esc(r["stage"])]
    if r["es"]:
        parts.append(t("review_es"))
    if r["major"]:
        parts.append(t("review_major"))
    if cleared and r["decision"]:
        parts.append(esc(CONCLUSIONS.get(r["decision"], r["decision"])))
    return "- " + " · ".join(parts)


def review_section(rv: dict, which: str, heading: str, intro: str) -> list[str]:
    """Every flagged review, then others up to MAX_SHOWN lines in all (rv's order). When that cuts the list, a note
    says how many of how many are listed, from the same lists the lines come from."""
    rs = rv[which]
    out = [t(heading), "", t(intro, start=day(rv["start"]), end=day(rv["end"])), ""]
    if not rs:
        return out + [t("reviews_none"), ""]
    shown = [r for r in rs if r["flag"]]
    shown += [r for r in rs if not r["flag"]][:max(0, MAX_SHOWN - len(shown))]
    out += [review_line(r, which == "cleared") for r in shown]
    if len(rs) > len(shown):
        out += ["", t("reviews_more", shown=len(shown), total=len(rs), n=len(rs) - len(shown), url=REVIEW_PAGE)]
    return out + [""]


def body(f: dict, rv: dict | None = None) -> str:
    """rv: reviews.compute()'s result, or None when OIRA's review files couldn't be read (no review sections)."""
    text, rin = lead(f)
    out = [text, ""]
    bl = bullets(f, rin)
    if bl:
        out += [f"- {b}" for b in bl] + [""]
    if f["held"]:
        out += [t("held_heading"), "", t("held_intro")] + section(f, "Held") + [""]
    upcoming = section(f, "Scheduled")
    if upcoming:
        out += [t("scheduled_heading"), "", t("scheduled_intro")] + upcoming + [""]
    past = section(f, "Past")
    if past:
        out += [t("past_heading"), "", t("past_intro", date=day(dt.date.fromisoformat(f["head_date"])))] + past + [""]
    if rv:
        out += review_section(rv, "arrived", "arrived_heading", "arrived_intro")
        out += review_section(rv, "cleared", "cleared_heading", "cleared_intro")
    out += [FOOTER]
    return "\n".join(out).strip() + "\n"


def style_problems(f: dict, subj: str, text: str) -> list[str]:
    """House-style checks the email must pass before it is saved or sent."""
    probs = []
    first = text.split("\n", 1)[0]
    probs += subject_problems(subj, first)
    stripped = first
    for r in f["rules"]:
        stripped = stripped.replace(esc(r["title"]), "").replace(agency_name(r), "").replace(r["agency"], "")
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


MONTHS = ("January|February|March|April|May|June|July|August|September|October|November|December"
          "|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept?|Oct|Nov|Dec")
DATE_RE = re.compile(rf"\b(?:{MONTHS})\.? \d{{1,2}}\b|\b[Ww]eek (?:of|ending)\b")


def subject_problems(subj: str, lead_text: str) -> list[str]:
    """No date; at most SUBJECT_MAX_CHARS; every number in the subject is in the lead (the top item)."""
    out = []
    if any(m.group() not in lead_text for m in DATE_RE.finditer(subj)):   # unless the top item shows it
        out.append(f"subject has a date: {subj!r}")
    if len(subj) > SUBJECT_MAX_CHARS:
        out.append(f"subject longer than {SUBJECT_MAX_CHARS} characters ({len(subj)}): {subj!r}")
    have = set(re.findall(r"\d+", lead_text))
    for n in re.findall(r"\d+", subj):
        if n not in have:
            out.append(f"subject has a number the lead doesn't: {n!r}")
    return out
