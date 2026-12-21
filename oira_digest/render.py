"""Subject and Markdown body, written entirely by code. House style (the layout of the boards-decisions email): a Top
item, a short "Worth knowing" with what each rule does and why it stands out, then everything else compact, alike
items on one line, plain-English labels, a blank line before every list, and a short line explaining the terms used.

Which rules lead is rank.py's (from the data's own fields); the descriptions are reginfo.gov's own abstracts, trimmed
to whole sentences (abstracts.py). A rule with no abstract shows its title and the reasons without one."""
from __future__ import annotations

import datetime as dt
import re

from topic_mail import checks, footer

from . import rank
from .abstracts import trim

FINAL_STAGES = {"Final Rule", "Interim Final Rule", "Final Rule No Material Change"}
from .facts import MANY, client_in_requestor, norm_org, when
from .text import AGENCIES, HOW, TEXT, TOPIC, YAML, count, t

ARCHIVE_START = YAML["archive_start"]
ARCHIVE_START_NOTE = YAML["archive_start_note"]
CONCLUSIONS = YAML["conclusions"]
STAGES = YAML["stages"]
TERMS = YAML["terms"]
FOOTER = footer(HOW, YAML["repo_url"], claude=False)   # code-only topic: no Claude text
MAX_NAMES = 3      # requestors named in the lead; more become "and others"
MAX_NOTED = 4      # lines under "Also noted"
SHARED_PREFIX_MIN = 3   # titles sharing leading words, in a group at least this big, say them once
TAIL_SHOWN = 5          # 2026-12-04, the owner: cap the review lists at the bottom and link to the rest
TAIL_AGENCIES = 3       # departments named in a review list's summary; the rest are counted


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


def day(d: dt.date) -> str:
    return f"{d:%B} {d.day}"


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


# ---------- the lead ----------

def outcome_class(decision: str) -> str:
    """'withdrawn' (pulled by its agency), 'cleared' (OIRA's review ended with the rule cleared) or 'other'."""
    if decision == "Withdrawn":
        return "withdrawn"
    return "cleared" if decision in ("Consistent with Change", "Consistent without Change") else "other"


def event_review(it: dict, event: str) -> dict | None:
    """The rule's latest review that arrived or cleared in the review window (by received date), or None."""
    rs = sorted((r for r in it["reviews"] if r["event"] == event), key=lambda r: r["received"] or dt.date.min)
    return rs[-1] if rs else None


LEAD_KEYS = {"arrived": "lead_arrived", "cleared": "lead_cleared", "withdrawn": "lead_withdrawn", "other": "lead_other"}
DEADLINE_KEYS = {"Statutory": "why_deadline_statutory", "Judicial": "why_deadline_judicial"}


def lead_pick(f: dict, rv: dict | None = None, ranked: list[dict] | None = None) -> tuple[str | None, dict | None]:
    """What the lead is about: (kind, the top-ranked rule), kind being 'many' (at least MANY meetings this week),
    'cleared' or 'arrived' (OIRA's review of it concluded or began in the window), 'first' (first meetings on record)
    or 'quiet'; (None, None) when there are no meetings. lead() and subject() both use it, so the subject is always
    about the lead."""
    ranked = rank.build(f, rv) if ranked is None else ranked
    if not f["meetings"] or not ranked:
        return None, None
    top = ranked[0]
    if rank.meeting_led(top):
        return "many", top
    if event_review(top, "cleared"):
        return "cleared", top
    if event_review(top, "arrived"):
        return "arrived", top
    if top["first"]:
        return "first", top
    return "quiet", top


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


SUBJECT_OPTIONS = {"many": "subject_many", "first": "subject_first", "quiet": "subject_quiet", "most": "subject_most",
                   "arrived": "subject_arrived", "cleared": "subject_cleared", "withdrawn": "subject_withdrawn",
                   "other": "subject_concluded"}   # a lead's kind: its text.yaml options


def subject_agency(r: dict) -> str:
    """OIRA's name for the rule's agency, without its parent department (the data's acronym if OIRA's list lacks it)."""
    a = AGENCIES.get(r.get("agency_code", ""))
    return a["name"] if a else r["agency"]


def most(f: dict, top: dict) -> bool:
    """Whether the lead's rule has more meetings this week than any other (the lead then says so)."""
    return all(r["week"] < top["week"] for r in f["rules"] if r["rin"] != top["rin"])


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


def lead_kind(f: dict, kind: str, top: dict) -> str:
    """The key into SUBJECT_OPTIONS: a cleared review is told apart by how it ended."""
    if kind == "many" and most(f, top):
        return "most"
    if kind == "cleared":
        return outcome_class(event_review(top, "cleared")["decision"])
    return kind


def subject(f: dict, rv: dict | None = None) -> str:
    """'<topic>: <the lead, short>'. No date. The first option for the lead's kind that fits SUBJECT_MAX_CHARS;
    otherwise the last, cut at a word. A 'many' lead whose rule has the most meetings uses the 'most' options. No
    meetings: the topic name alone."""
    kind, x = lead_pick(f, rv)
    if kind is None:
        return TOPIC
    kw = dict(title=x["title"], agency=subject_agency(x), core=core_title(x["title"]))
    opts = [o.format(**kw) for o in TEXT[SUBJECT_OPTIONS[lead_kind(f, kind, x)]]]
    for o in opts:
        s = t("subject", topic=TOPIC, top=o)
        if len(s) <= SUBJECT_MAX_CHARS:
            return s
    return cut_at_word(t("subject", topic=TOPIC, top=opts[-1]), SUBJECT_MAX_CHARS)


def lead(f: dict, rv: dict | None = None, ranked: list[dict] | None = None) -> tuple[str, str | None]:
    """(lead sentence, rin it is about or None). At most one number outside rule titles and organization names."""
    kind, top = lead_pick(f, rv, ranked)
    if kind == "many":
        s = t("lead_many", n=top["week"], agency=agency_name(top), title=esc(top["title"]),
              alone=t("lead_many_alone") if most(f, top) else "", first=t("lead_many_first") if top["first"] else "")
        who = requestors(top)
        if who:
            s += t("lead_many_by", who=name_list([esc(w) for w in who]))
        return s, top["rin"]
    kw = dict(title=esc(top["title"]), agency=agency_name(top, short=True)) if top else {}
    if kind in ("cleared", "arrived"):
        key = outcome_class(event_review(top, "cleared")["decision"]) if kind == "cleared" else "arrived"
        return t(LEAD_KEYS[key], **kw), top["rin"]
    if kind == "first":
        who = requestors(top)
        by = t("lead_first_by", who=name_list([esc(w) for w in who])) if who else ""
        return t("lead_first", by=by, **kw), top["rin"]
    if kind == "quiet":
        return t("lead_quiet", requestor=esc(top["meetings"][0]["requestor"]), **kw), top["rin"]
    return "", None


# ---------- what a rule is and why it stands out ----------

def stage_label(stage: str, used: set) -> str:
    """OIRA's or the agenda's stage in plain words (text.yaml stages); a stage not listed is shown as written."""
    label = STAGES.get(stage, stage.lower())
    used.add(label)
    return label


def conclusion(decision: str) -> str:
    return CONCLUSIONS.get(decision, decision)


def flag_words(it: dict, used: set) -> list[str]:
    out = []
    if it["es"]:
        out.append(t("review_es"))
        used.add(t("review_es"))
    if it["major"]:
        out.append(t("review_major"))
        used.add(t("review_major"))
    return out


def why_phrases(it: dict, used: set, with_total: bool = False) -> list[str]:
    """The reasons a rule is featured, each a short phrase from its own fields (text.yaml why_*)."""
    out = flag_words(it, used)
    arrived, cleared = event_review(it, "arrived"), event_review(it, "cleared")
    if cleared:
        what = conclusion(cleared["decision"]) if cleared["decision"] else t("why_ended")
        used.add(what)
        days = cleared["days"]
        out.append(t("why_cleared", date=day(cleared["completed"]), what=esc(what),
                     under=t("why_under", days=count("days", days)) if days is not None else ""))
    if arrived and (not cleared or arrived["received"] != cleared["received"]):
        out.append(t("why_arrived", date=day(arrived["received"])))
    for r in (cleared, arrived):
        if r and r["deadline"] in DEADLINE_KEYS:
            out.append(t(DEADLINE_KEYS[r["deadline"]]))
            break
    if it["week"]:
        who = requestors(it)
        s = t("why_meetings", n=count("meetings", it["week"]), by=t("why_by", who=name_list([esc(w) for w in who]))
              if who else "")
        out.append(s + (t("why_first") if it["first"] else ""))
        if with_total and it["total"] > it["week"]:
            out.append(t("why_total", total=it["total"], start=ARCHIVE_START))
    return out


# An agenda abstract written when the rule was proposed, shown for a rule now at a final stage
PROPOSAL_WORDS = re.compile(r"\bpropos(?:es|ed|ing|al)\b|\brequest(?:s|ing)? comments?\b|\bseeks? comments?\b|"
                            r"\bnotice of proposed rulemaking\b|\bNPRM\b", re.I)


def described_at_proposal(it: dict, text: str) -> bool:
    return it["stage"] in FINAL_STAGES and bool(PROPOSAL_WORDS.search(text))


def what_it_does(it: dict, abstracts: dict) -> str:
    a = abstracts.get(it["rin"])
    if not a:
        return ""
    text = trim(a["abstract"])
    return t("written_at_proposal", what=esc(text)) if described_at_proposal(it, text) else esc(text)


def featured_line(it: dict, abstracts: dict, used: set) -> str:
    what = what_it_does(it, abstracts)
    review = event_review(it, "arrived") or event_review(it, "cleared")
    why = why_phrases(it, used)
    return t("worth_line", title=esc(it["title"]), url=rule_link(it, abstracts), agency=agency_name(it, short=True),
             stage=stage_label(it["stage"], used), what=(" " + what) if what else "",
             why=t("why_label", why=cap_first("; ".join(why))) if why else "",
             review=t("review_page", rin=it["rin"], url=review_url(it)) if review else "")


def rule_link(it: dict, abstracts: dict) -> str:
    """Where a featured rule's title goes: the Unified Agenda page its description came from; else OIRA's review of
    it when it has one; else reginfo.gov's list of agendas carrying the RIN."""
    a = abstracts.get(it["rin"])
    return a["url"] if a else (review_url(it) if it["reviews"] else it["url"])


from .reviews import REVIEW_PAGE  # noqa: E402


def review_url(it: dict) -> str:
    from .reviews import SEARCH_URL
    return SEARCH_URL.format(rin=it["rin"])


def cap_first(s: str) -> str:
    return s[:1].upper() + s[1:]


def top_block(it: dict, abstracts: dict, used: set) -> list[str]:
    """What the top rule does (its abstract), why it stands out, and the links to its pages."""
    out = []
    a = abstracts.get(it["rin"])
    if a:
        text = trim(a["abstract"])
        when = t("top_what_when") if described_at_proposal(it, text) else ""
        out += [t("top_what", what=esc(text), when=when), ""]
    why = t("top_why", why=cap_first("; ".join(why_phrases(it, used, with_total=True))))
    out += [why.replace(ARCHIVE_START, ARCHIVE_START + ARCHIVE_START_NOTE, 1), ""]
    review = event_review(it, "arrived") or event_review(it, "cleared")
    return out + [t("top_links", url=rule_link(it, abstracts), rin=it["rin"],
                    review=t("top_links_review", url=review_url(it)) if review else ""), ""]


# ---------- meetings ----------

def rule_head(r: dict, used: set) -> str:
    return t("rule_head", title=esc(r["title"]), url=r["url"], agency=agency_name(r, short=True), rin=r["rin"],
             stage=stage_label(r["stage"], used))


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


COMPACT_OVER = 3     # a rule with more held meetings than this gets one line for them (compact_held)
COMPACT_NAMED = 20   # requestors named on that line before "and N others" (who asked is the news: name them)


def requestor_name(x: dict) -> str:
    """'X (for Y)', or the no-requestor text; requested() without its "requested by"."""
    req = esc(x["requestor"]) if x["requestor"] else t("no_requestor")
    if x["requestor"] and x["requestor_client"] and not client_in_requestor(x["requestor_client"], x["requestor"]):
        req += t("for_client", client=esc(x["requestor_client"]))
    return req


def compact_held(held: list[dict]) -> str:
    """A rule's held meetings on one line (Dec 14 edition: ten Section 106 meetings with their attendee lists were
    about half the email). Every meeting is still a link, by its date; who attended and the handouts are on each
    meeting's page. Requestors in date order, each once, the first COMPACT_NAMED named."""
    names = list(dict.fromkeys(requestor_name(x) for x in held))
    shown = names[:COMPACT_NAMED]
    who = t("compact_requestors", names="; ".join(shown)) + (count("compact_others", len(names) - len(shown))
                                                               if len(names) > len(shown) else "")
    dates = ", ".join(f"[{short_day(x['when'])}]({x['url']})" for x in held)
    parts = [t("compact_held", n=len(held), who=who, dates=dates)]
    gone = [requestor_name(x) for x in held if x["status"] == "No Show"]
    if gone:
        parts.append(t("compact_no_show", names="; ".join(gone)))
    k = sum(1 for x in held if x["handouts"])
    if k:
        parts.append(count("compact_handouts", k))
    return "- " + " · ".join(parts)


def short_day(s: str) -> str:
    w = when(s)
    return f"{w:%b} {w.day}" if w else s


def scheduled_entry(x: dict) -> str:
    return f"[{short_when(x['when'])}]({x['url']}), {requested(x)}"


def past_date(x: dict, f: dict) -> bool:
    """A scheduled meeting dated before the day this edition's data was read (facts' head_date)."""
    w = when(x["when"])
    return bool(w) and w.date() < dt.date.fromisoformat(f["head_date"])


def meetings_section(f: dict, ranked: list[dict], used: set) -> list[str]:
    """Every meeting, under its rule, most significant rule first. Held meetings (attendees or handouts posted) one
    line each, or one line for all of them when a rule has more than COMPACT_OVER (compact_held); a rule's scheduled meetings on one line, and the ones whose date had passed on another."""
    out = [t("meetings_heading"), "", t("meetings_intro")]
    for it in ranked:
        if not it["meetings"]:
            continue
        held = [x for x in it["meetings"] if x["status"] != "Scheduled"]
        up = [x for x in it["meetings"] if x["status"] == "Scheduled" and not past_date(x, f)]
        past = [x for x in it["meetings"] if x["status"] == "Scheduled" and past_date(x, f)]
        lines = [compact_held(held)] if len(held) > COMPACT_OVER else [held_line(x) for x in held]
        if up:
            lines.append("- " + t("scheduled_line", list="; ".join(scheduled_entry(x) for x in up)))
        if past:
            lines.append("- " + t("past_line", date=day(dt.date.fromisoformat(f["head_date"])),
                                  list="; ".join(scheduled_entry(x) for x in past)))
        out += ["", rule_head(it, used), ""] + lines
    return out + [""]


# ---------- the review queue, compact ----------

def shared_prefix(titles: list[str]) -> str:
    """The leading whole words every title shares ('' unless at least two words and a shorter tail remain for each)."""
    words = [x.split() for x in titles]
    n = 0
    while all(len(w) > n + 1 for w in words) and len({w[n] for w in words}) == 1:
        n += 1
    return " ".join(words[0][:n]) if n >= 2 else ""


def entry(r: dict, prefix: str = "") -> str:
    title = r["title"][len(prefix):].lstrip() if prefix else r["title"]
    return t("review_entry", rin=r["rin"], url=r["url"], title=esc(title.rstrip(".")))


def review_group_line(rs: list[dict], cleared: bool, used: set) -> str:
    """One line for reviews alike in agency and flags (and, for a cleared review, stage): the label once, then each
    rule as 'RIN title', sharing leading title words said once when three or more are alike."""
    r0 = rs[0]
    parts = [agency_name(r0, short=True)]
    if cleared:
        parts.append(stage_label(base_stage(r0["stage"]), used))
    parts += flag_words(r0 | {"es": bool(r0["es"]), "major": r0["major"]}, used)
    prefix = shared_prefix([r["title"] for r in rs]) if len(rs) >= SHARED_PREFIX_MIN else ""
    body = "; ".join(entry(r, prefix) for r in rs)
    if prefix:
        body = t("review_shared", prefix=esc(prefix), entries=body)
    return "- " + " · ".join(parts) + t("review_colon") + body


base_stage = rank.base_stage


def department(r: dict) -> str:
    """The top-level agency a review is counted under in a summary: the parent department when there is one."""
    a = AGENCIES.get(r.get("agency_code", ""))
    if not a:
        return r["agency"]
    return a.get("parent") or a["name"]


def join_all(items: list[str]) -> str:
    """'a, b and c' with every item named (name_list stops at MAX_NAMES; a count must not)."""
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def tail_summary(rest: list[dict], which: str, used: set) -> str:
    """One sentence on the reviews not described above: how many by department (the biggest few, then the rest
    counted), and by stage (arrived) or how the review ended (cleared). Counts only; every number is from the list."""
    from collections import Counter
    by_dept = Counter(department(r) for r in rest).most_common()
    named = by_dept[:TAIL_AGENCIES] if len(by_dept) > TAIL_AGENCIES + 1 else by_dept
    others = by_dept[len(named):]
    parts = [t("count_item", n=n, what=esc(d)) for d, n in named]
    if others:
        parts.append(t("count_others", n=sum(n for _, n in others), k=len(others)))
    if which == "cleared":
        kinds = Counter(conclusion(r["decision"]) if r["decision"] else t("why_ended") for r in rest).most_common()
    else:
        kinds = Counter(stage_label(base_stage(r["stage"]), used) for r in rest).most_common()
    for k, _ in kinds:
        used.add(k)
    if which != "cleared":      # "7 proposed rules", "2 notices", "1 final rule"
        kinds = [(re.sub(r"\b(rule|notice)\b", r"\1s", k, count=1) if n > 1 else k, n) for k, n in kinds]
    return t("tail_summary_cleared" if which == "cleared" else "tail_summary_arrived", n=len(rest), depts=join_all(parts),
             kinds=join_all([t("count_item", n=n, what=k) for k, n in kinds]))


def review_section(rv: dict, which: str, heading: str, intro: str, skip: set, used: set) -> list[str]:
    """The reviews not already described above (skip: their RINs): a one-sentence count by department and by stage
    or outcome, then the first TAIL_SHOWN in rv's order (flagged first, then by stage), one line each, then a link
    to OIRA's full list for the rest."""
    rs = rv[which]
    out = [t(heading), "", t(intro, start=day(rv["start"]), end=day(rv["end"])), ""]
    if not rs:
        return out + [t("reviews_none"), ""]
    rest = [r for r in rs if r["rin"] not in skip]
    if not rest:
        return out + [t("reviews_all_above"), ""]
    out += [tail_summary(rest, which, used), ""]
    groups: dict[tuple, list[dict]] = {}
    for r in rest:      # alike reviews share a line: same agency, stage, flags (and, cleared, the same outcome)
        key = (r["agency_code"] or r["agency"], base_stage(r["stage"]), bool(r["es"]), r["major"])
        groups.setdefault(key + ((r["decision"],) if which == "cleared" else ()), []).append(r)
    shown = 0
    for g in groups.values():
        if shown >= TAIL_SHOWN:
            break
        how = g[0]["decision"] if which == "cleared" else ""
        out.append(review_group_line(g, which == "cleared", used)
                   + (t("tail_outcome", how=conclusion(how)) if how else ""))
        shown += len(g)
    out.append("")
    if len(rest) > shown:
        out += [t("tail_more", n=len(rest) - shown, url=REVIEW_PAGE), ""]
    return out


# ---------- also noted ----------

def noted(f: dict) -> list[str]:
    out = []
    for o in f["multi_orgs"][:MAX_NOTED]:
        titles = "; ".join(esc(x) for x in list(o["rules"].values())[:4])
        out.append(t("bullet_multi_org", name=esc(o["name"]), n=len(o["rules"]), titles=titles))
    for x in f["no_shows"][:2]:
        out.append(t("bullet_no_show", requestor=esc(x["requestor"]), title=esc(x["rule_title"]), date=short_date(x["when"])))
    for x in sorted(f["late"], key=lambda x: -x["days"])[:2]:
        out.append(t("bullet_late", date=short_date(x["when"]), title=esc(x["rule_title"]), requestor=esc(x["requestor"]),
                     days=x["days"]))
    return out[:MAX_NOTED]


def terms_line(used: set) -> str:
    """The terms this email used, in plain words, in one paragraph (text.yaml terms, in its order)."""
    return t("terms_intro") + " " + t("terms_sep").join(t("term", term=k, means=v) for k, v in TERMS.items()
                                                       if k == "OIRA" or k in used) + t("terms_end")


def body(f: dict, rv: dict | None = None, abstracts: dict | None = None) -> str:
    """rv: reviews.compute()'s result, or None when OIRA's review files couldn't be read (no review sections).
    abstracts: {rin: abstracts.lookup() result} for the featured rules that have one."""
    abstracts = abstracts or {}
    used: set = set()
    ranked = rank.build(f, rv)
    feats = rank.featured(ranked)
    text, rin = lead(f, rv, ranked)
    top = next(it for it in ranked if it["rin"] == rin)
    out = [t("top_item"), "", text, ""] + top_block(top, abstracts, used)
    worth = [it for it in feats if it["rin"] != rin]
    if worth:
        out += [t("worth_heading"), "", t("worth_intro")] + [""] + [featured_line(it, abstracts, used) for it in worth] + [""]
    nb = noted(f)
    if nb:
        out += [t("noted_heading"), ""] + [f"- {b}" for b in nb] + [""]
    out += meetings_section(f, ranked, used)
    if rv:
        shown = {it["rin"] for it in feats}
        out += review_section(rv, "arrived", "arrived_heading", "arrived_intro", shown, used)
        out += review_section(rv, "cleared", "cleared_heading", "cleared_intro", shown, used)
    out += [terms_line(used), "", FOOTER]
    return "\n".join(out).strip() + "\n"


def lead_line(text: str) -> str:
    """The lead sentence: the first line that is not blank and not a heading."""
    return next((x for x in text.split("\n") if x.strip() and not x.startswith("#")), "")


def style_problems(f: dict, subj: str, text: str, rv: dict | None = None) -> list[str]:
    """House-style checks the email must pass before it is saved or sent."""
    probs = []
    first = lead_line(text)
    probs += subject_problems(subj, first)
    stripped = first
    for r in f["rules"]:
        stripped = stripped.replace(esc(r["title"]), "").replace(agency_name(r), "").replace(r["agency"], "")
    for r in rank.build(f, rv):   # a review-led lead names a rule that has no meeting
        stripped = stripped.replace(esc(r["title"]), "").replace(agency_name(r), "").replace(agency_name(r, short=True), "")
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
    probs += checks.list_problems(text)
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
