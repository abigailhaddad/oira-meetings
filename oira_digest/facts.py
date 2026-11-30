"""What changed between the baseline and the newest revision, and what is notable about it. Pure pandas, no I/O.

A meeting is in the week if it is new (its meeting_id isn't in the baseline) or if an existing record changed in
the way that matters for the email: its status changed (Scheduled -> Completed or No Show), it gained handouts, or
its attendee list changed. A scheduled meeting has no attendees or handouts yet; reginfo adds them once it is held.
"""
from __future__ import annotations

import datetime as dt
import re

import pandas as pd

BASE_URL = "https://www.reginfo.gov"
MANY = 3          # a rule with at least this many meetings in the week can lead
LATE_DAYS = 14    # a held meeting first posted with its attendees this many days after it took place

# Affiliations that are the federal government. Attendee affiliations are free text typed by whoever filed the
# meeting ("OMB", "OMB/OIRA", "HHS/CMS", "USDA Forest Service", "Department of the Treasury"). An affiliation is
# federal when its first word, or the part before the first "/", "|", "-" or ",", is a federal acronym below or one
# taken from the dataset's agency column (e.g. "2126-DOT/FMCSA" gives DOT and FMCSA), or when it starts with one of
# the federal names below. Acronyms that are also ordinary words or common non-federal abbreviations are left out.
FEDERAL = {
    "OMB", "OIRA", "EOP", "OSTP", "CEQ", "NEC", "DPC", "NSC", "OVP", "USTR", "ONDCP", "WHITE",
    "USDA", "DOC", "COMMERCE", "USPTO", "PTO", "NOAA", "NIST", "BIS", "ITA", "CENSUS",
    "DOD", "ARMY", "NAVY", "USAF", "USACE", "DHS", "CBP", "USCBP", "ICE", "USICE", "USCIS", "FEMA", "TSA", "USCG",
    "DOE", "DOI", "BLM", "BOEM", "BSEE", "FWS", "USFWS", "NPS", "BIA", "USGS", "BOR", "OSMRE",
    "DOJ", "DEA", "ATF", "FBI", "BOP", "DOL", "OSHA", "MSHA", "EBSA", "WHD", "ETA", "OFCCP", "OWCP", "OASP", "SOL",
    "DOT", "FAA", "FMCSA", "NHTSA", "FRA", "FTA", "FHWA", "PHMSA", "MARAD", "OST",
    "HHS", "CMS", "FDA", "CDC", "NIH", "HRSA", "ACF", "SAMHSA", "ONC", "ASTP", "IHS", "ASPE", "IOS", "OGC",
    "HUD", "ED", "VA", "TREAS", "TREASURY", "IRS", "OCC", "FINCEN", "TTB",
    "EPA", "USEPA", "SBA", "GSA", "OPM", "NASA", "NRC", "FCC", "FTC", "CPSC", "CFPB", "EEOC", "SEC", "CFTC", "FERC",
    "FDIC", "NCUA", "FHFA", "STB", "ACHP", "NLRB", "SSA", "FSIS", "APHIS", "FNS", "FNA", "AMS", "RBS", "RUS", "NRCS",
    "FS", "USFS", "OAR", "OW", "OCSPP", "OLEM", "OCR", "CISA", "ONRR", "OLP", "CMCS", "WHCO", "CEA", "OFPP",
}
# "FAR" (Far Western Anthropological Research Group, Far Chemical) and "DOW" (Dow, or the Department of War) are
# ambiguous, so they count as outside.
NOT_FEDERAL = {"API", "STATE", "LA", "EE", "OS", "ADMIN", "COE", "AGSEC", "SELF", "NONE", "FAR", "DOW"}
NOT_FEDERAL_NAMES = {"cms energy"}
FEDERAL_NAMES = ("office of management and budget", "department of", "u.s. department of", "us department of",
                 "united states department of", "environmental protection agency", "u.s. environmental protection",
                 "the white house", "white house", "executive office of the president", "small business administration",
                 "sba advocacy", "u.s. army", "u.s. food and drug", "food and drug administration",
                 "centers for medicare", "federal aviation administration", "office of the secretary")
INDIVIDUAL = {"", "SELF", "NONE", "N/A", "NA", "INDIVIDUAL", "PRIVATE CITIZEN"}


def agency_acronyms(meetings: pd.DataFrame) -> set[str]:
    out = set()
    for ag in meetings["agency"].dropna().unique():
        tail = ag.split("-", 1)[1] if "-" in ag else ag
        out |= {p.strip().upper() for p in re.split(r"[/|]", tail) if p.strip()}
    return out


def federal_set(meetings: pd.DataFrame) -> set[str]:
    return (FEDERAL | agency_acronyms(meetings)) - NOT_FEDERAL


def kind(affiliation: str, fed: set[str]) -> str:
    """'federal', 'individual' or 'outside'."""
    a = " ".join(str(affiliation).split())
    if a.upper() in INDIVIDUAL:
        return "individual"
    low = a.lower()
    if low in NOT_FEDERAL_NAMES:
        return "outside"
    if low.startswith(FEDERAL_NAMES):
        return "federal"
    first = re.split(r"[/|,\-–(]", a, maxsplit=1)[0].strip().upper()
    word = a.split()[0].upper().strip(",.;:") if a.split() else ""
    if first in fed or word in fed:
        return "federal"
    return "outside"


def norm_org(name: str) -> str:
    """Key for grouping an organization's name across meetings: case, spacing, punctuation, a leading "The" and a
    trailing legal suffix are ignored. Nothing else is merged (no abbreviations, no fuzzy matching)."""
    s = " ".join(str(name).split()).lower()
    s = re.sub(r"^the\s+", "", s)
    s = re.sub(r"[.,]", "", s)
    s = re.sub(r"\s+(us\s+)?(llp|llc|inc|corp|corporation|co|ltd|pllc|pc)$", "", s)
    return s.strip()


def short_agency(agency: str) -> str:
    return agency.split("-", 1)[1] if "-" in agency else agency


def agency_code(agency: str) -> str:
    """'0651-DOC/PTO' -> '0651', the code OIRA's agency list (agencies.yaml) is keyed by; '' when there is none."""
    head = agency.split("-", 1)[0]
    return head if head.isdigit() else ""


def when(s: str) -> dt.datetime | None:
    try:
        return dt.datetime.strptime(s.strip(), "%m/%d/%Y %I:%M %p")
    except ValueError:
        return None


def doc_url(document_id: str) -> str:
    return f"{BASE_URL}/public/do/eoDownloadDocument?pubId=&eodoc=true&documentID={document_id}"


def rule_url(rin: str) -> str:
    return f"{BASE_URL}/public/do/eAgendaViewRule?RIN={rin}"


def changed_ids(cur: dict, base: dict) -> tuple[list[str], list[str]]:
    """(new meeting ids, updated meeting ids)."""
    cm, bm = cur["meetings"].set_index("meeting_id"), base["meetings"].set_index("meeting_id")
    new = [i for i in cm.index if i not in bm.index]
    both = [i for i in cm.index if i in bm.index]
    cdocs = cur["documents"].groupby("meeting_id")["document_id"].agg(set)
    bdocs = base["documents"].groupby("meeting_id")["document_id"].agg(set)
    catt = cur["attendees"].groupby("meeting_id").size()
    batt = base["attendees"].groupby("meeting_id").size()
    upd = []
    for i in both:
        if (cm.at[i, "meeting_type"] != bm.at[i, "meeting_type"]
                or bool(cdocs.get(i, set()) - bdocs.get(i, set()))
                or int(catt.get(i, 0)) != int(batt.get(i, 0))):
            upd.append(i)
    return new, upd


def _fed_tokens(name: str) -> frozenset[str]:
    return frozenset(w for w in re.split(r"[\s/|,\-–()]+", name.upper()) if w)


def dedupe_federal(names: list[str]) -> list[str]:
    """Federal affiliations as filed, minus any whose words all appear in another one: "OMB" next to "OMB/OIRA",
    "OIRA" next to "OMB OIRA". Order is kept. "HHS/ACF" and "HHS/IOS" are both kept."""
    toks = [_fed_tokens(n) for n in names]
    out = []
    for i, n in enumerate(names):
        if any(toks[i] < toks[j] or (toks[i] == toks[j] and j < i) for j in range(len(names)) if j != i):
            continue
        out.append(n)
    return out


def client_in_requestor(client: str, requestor: str) -> bool:
    """True when the client's name, without a trailing "(ACRONYM)", is already in the requestor's text: "MainStreet
    ... on behalf of Childcare Providers Association of Michigan" with client "Childcare Providers Association of
    Michigan (CPAOM)"."""
    c = re.sub(r"\s*\([^)]*\)\s*$", "", client or "")
    key = lambda s: " ".join(re.sub(r"[^a-z0-9&]+", " ", s.lower()).split())  # noqa: E731
    return bool(key(c)) and f" {key(c)} " in f" {key(requestor or '')} "


def meeting_record(r, att: pd.DataFrame, docs: pd.DataFrame, base_docs: set[str], fed: set[str], is_new: bool) -> dict:
    a = att[att["participation"] != "Did Not Attend"]
    outside, federal, individuals = [], [], 0
    for aff in a["affiliation"]:
        k = kind(aff, fed)
        name = " ".join(str(aff).split())
        if k == "individual":
            individuals += 1
        elif k == "federal":
            if name not in federal:
                federal.append(name)
        elif norm_org(name) not in {norm_org(x) for x in outside}:
            outside.append(name)
    federal = dedupe_federal(federal)
    d = docs.sort_values("document_id", key=lambda s: s.astype(int))
    return {
        "meeting_id": r.meeting_id, "rin": r.rin, "rule_title": " ".join(r.rule_title.split()),
        "agency": short_agency(r.agency), "agency_code": agency_code(r.agency), "stage": r.stage,
        "when": r.meeting_datetime,
        "status": r.meeting_type, "requestor": " ".join(r.requestor.split()),
        "requestor_client": " ".join(str(getattr(r, "requestor_client", "") or "").split()),
        "url": r.url, "is_new": is_new,
        "n_attendees": int(r.n_attendees or 0), "n_absent": int((att["participation"] == "Did Not Attend").sum()),
        "outside": outside, "federal": federal, "individuals": individuals,
        "handouts": [{"document_id": x.document_id, "title": " ".join((x.title or x.listed_title or x.file_name).split()),
                      "url": doc_url(x.document_id), "new": x.document_id not in base_docs}
                     for x in d.itertuples()],
    }


def compute(cur: dict, base: dict, head_date: dt.date) -> dict:
    new, upd = changed_ids(cur, base)
    ids = set(new) | set(upd)
    m = cur["meetings"][cur["meetings"]["meeting_id"].isin(ids)].copy()
    m["_t"] = m["meeting_datetime"].map(when)
    m = m.sort_values(["_t", "meeting_id"])
    fed = federal_set(cur["meetings"])
    base_docs = set(base["documents"]["document_id"])
    att_by = {k: g for k, g in cur["attendees"].groupby("meeting_id")}
    doc_by = {k: g for k, g in cur["documents"].groupby("meeting_id")}
    empty_a, empty_d = cur["attendees"].iloc[0:0], cur["documents"].iloc[0:0]
    meetings = [meeting_record(r, att_by.get(r.meeting_id, empty_a), doc_by.get(r.meeting_id, empty_d),
                               base_docs, fed, r.meeting_id in new) for r in m.itertuples()]

    base_rins = set(base["meetings"]["rin"])
    total = cur["meetings"].groupby("rin").size()
    rules = {}
    for x in meetings:
        r = rules.setdefault(x["rin"], {"rin": x["rin"], "title": x["rule_title"], "agency": x["agency"],
                                        "agency_code": x["agency_code"],
                                        "stage": x["stage"], "url": rule_url(x["rin"]), "week": 0,
                                        "total": int(total.get(x["rin"], 0)), "first": x["rin"] not in base_rins,
                                        "meetings": []})
        r["week"] += 1
        r["meetings"].append(x)
    order = sorted(rules.values(), key=lambda r: (-r["week"], r["title"]))

    # Organizations on more than one rule this week: the requestor of every meeting in the week, plus the outside
    # affiliations of people who attended a held one.
    orgs: dict[str, dict] = {}
    for x in meetings:
        names = [x["requestor"]] + x["outside"]
        for nm in names:
            if not nm or kind(nm, fed) != "outside":
                continue
            o = orgs.setdefault(norm_org(nm), {"names": {}, "rins": {}})
            o["names"][nm] = o["names"].get(nm, 0) + 1
            o["rins"].setdefault(x["rin"], x["rule_title"])
    multi = sorted(({"name": max(o["names"], key=lambda k: (o["names"][k], k)), "rules": o["rins"]}
                    for o in orgs.values() if len(o["rins"]) >= 2), key=lambda o: (-len(o["rules"]), o["name"]))

    late = []
    for x in meetings:
        t = when(x["when"])
        if x["status"] != "Scheduled" and t and x["n_attendees"] > 0:
            days = (head_date - t.date()).days
            if days >= LATE_DAYS:
                late.append({**x, "days": days})

    return {
        "head_date": head_date.isoformat(), "n_new": len(new), "n_updated": len(upd),
        "meetings": meetings, "rules": order, "multi_orgs": multi, "late": late,
        "no_shows": [x for x in meetings if x["status"] == "No Show"],
        "held": [x for x in meetings if x["status"] != "Scheduled"],
        "scheduled": [x for x in meetings if x["status"] == "Scheduled"],
    }
