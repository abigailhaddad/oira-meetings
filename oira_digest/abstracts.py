"""reginfo.gov's own one-paragraph description of a rule: the Unified Agenda "Abstract" for its RIN. Code only, no AI.

Two public pages per RIN, read slowly with an honest User-Agent (PAUSE seconds apart, the same courtesy as the rest
of the repo): eAgendaViewRule?RIN=<rin> lists the Unified Agenda editions that carry the RIN; the newest edition's
page (eAgendaViewRule?pubId=<id>&RIN=<rin>) has the Abstract. Only the rules the email features are looked up (at
most featured.MAX_FEATURED a week). A rule with no agenda page, an empty abstract or a failed request has no entry
and the email shows its title and reasons without a description; nothing is ever guessed.

trim() cuts an abstract to whole sentences for an email line; the words are the agency's own.
"""
from __future__ import annotations

import html
import json
import re
import time
import urllib.request
from pathlib import Path

BASE = "https://www.reginfo.gov/public/do/eAgendaViewRule"
UA = {"User-Agent": "oira-meetings-digest (weekly email; github.com/abigailhaddad/oira-meetings)"}
TIMEOUT = 60
PAUSE = 2.0          # seconds between requests
TRIM_AT = 260        # characters: whole sentences up to about this much
HARD_MAX = 300       # a first sentence longer than this is cut at a comma or semicolon, else a word

# Abbreviations whose period does not end a sentence.
_ABBR = ("U.S.", "e.g.", "i.e.", "No.", "Nos.", "Sec.", "Secs.", "v.", "Inc.", "Corp.", "Co.", "Ltd.", "St.", "Dr.",
         "Mr.", "Ms.", "Mrs.", "Jr.", "Sr.", "vs.", "etc.", "approx.", "Fed.", "Reg.", "Stat.", "D.C.", "a.m.", "p.m.", "Pub.", "L.", "Pt.", "Ch.", "Art.",
         "al.", "Jan.", "Feb.", "Aug.", "Sept.", "Oct.", "Nov.", "Dec.")


def fetch_page(url: str) -> str:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=TIMEOUT) as r:
        return r.read().decode("utf-8", "replace")


def latest_pub(listing: str, rin: str) -> str | None:
    """The newest Unified Agenda edition (largest pubId) among the links on a RIN's listing page."""
    ids = re.findall(r"eAgendaViewRule\?pubId=(\d+)&(?:amp;)?RIN=" + re.escape(rin), listing)
    return max(ids, key=int) if ids else None


def parse_abstract(page: str) -> str:
    """The Abstract field of a rule page as plain text ('' when it has none). The field is a small HTML document;
    paragraphs, list items and line breaks become spaces."""
    m = re.search(r"<b>\s*Abstract:\s*</b>(.*?)</td>", page, re.S | re.I)
    if not m:
        return ""
    frag = re.sub(r"(?is)<(head|style|script).*?</\1>", " ", m.group(1))
    frag = re.sub(r"(?i)</?(p|br|li|ul|ol|div|h\d|table|tr|td)[^>]*>", "\n", frag)
    frag = re.sub(r"<[^>]+>", "", frag)      # inline tags (span, i, b, a, sup) vanish: "( FSIS )" must not appear
    text = html.unescape(frag).replace("\xa0", " ")
    paras = [" ".join(p.split()) for p in text.split("\n")]
    return " ".join(p for p in paras if p)


def sentences(text: str) -> list[str]:
    """Whole sentences: split after . ! ? before a capital or digit, except after an abbreviation."""
    text = " ".join(text.split())
    out, start = [], 0
    for m in re.finditer(r"[.!?][\"')\]]*\s+(?=[A-Z0-9\"'(])", text):
        piece = text[start:m.end()].strip()
        if any(piece.endswith(a) for a in _ABBR) or re.search(r"(?:^|\s)[A-Z]\.$", piece):
            continue
        out.append(piece)
        start = m.end()
    tail = text[start:].strip()
    return out + ([tail] if tail else [])


def trim(text: str, limit: int = TRIM_AT) -> str:
    """The abstract's first sentence or sentences, up to about `limit` characters, never cut mid-sentence unless the
    first sentence alone is longer than HARD_MAX (then cut at the last comma or semicolon before it, else a word, and
    ended with an ellipsis). The text is the agency's, unchanged."""
    ss = sentences(text)
    if not ss:
        return ""
    out = ss[0]
    for s in ss[1:]:
        # never stop inside an open parenthesis: "(the Act) (Pub." is not the end of anything
        if len(out) + 1 + len(s) > limit and out.count("(") <= out.count(")"):
            break
        out += " " + s
    if len(out) <= HARD_MAX:
        return out
    cut = out[:HARD_MAX]
    i = max(cut.rfind(","), cut.rfind(";"))
    cut = cut[:i] if i > HARD_MAX // 2 else cut.rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:") + "…"


def lookup(rin: str, get=fetch_page, pause: float = PAUSE, sleep=time.sleep) -> dict | None:
    """{"rin", "pub", "url", "abstract" (whole text), "priority"} or None when reginfo.gov has no usable page.
    Raises on a network error (fetch_all catches it)."""
    listing = get(f"{BASE}?RIN={rin}")
    pub = latest_pub(listing, rin)
    if not pub:
        return None
    sleep(pause)
    url = f"{BASE}?pubId={pub}&RIN={rin}"
    page = get(url)
    text = parse_abstract(page)
    if not text:
        return None
    pr = re.search(r"<b>\s*Priority:\s*</b>\s*(.*?)\s*(?:&nbsp;)?\s*</td>", page, re.S | re.I)
    return {"rin": rin, "pub": pub, "url": url, "abstract": text,
            "priority": " ".join(html.unescape(pr.group(1)).split()) if pr else ""}


def fetch_all(rins: list[str], cache: Path | None = None, get=fetch_page, pause: float = PAUSE,
              sleep=time.sleep) -> tuple[dict[str, dict], dict]:
    """({rin: lookup result} for the RINs that have an abstract, a log record). One request pair per RIN, none for a
    RIN already in the cache file (a JSON object; a cached "no abstract" is kept too, so it is not asked again).
    Never raises: a failed RIN is logged and left out."""
    cached = json.loads(cache.read_text()) if cache and cache.exists() else {}
    found, log = {}, {"abstracts_asked": [], "abstracts_none": [], "abstracts_failed": {}}
    first = True
    for rin in dict.fromkeys(rins):
        if rin in cached:
            if cached[rin]:
                found[rin] = cached[rin]
            continue
        if not first:
            sleep(pause)
        first = False
        log["abstracts_asked"].append(rin)
        try:
            r = lookup(rin, get, pause, sleep)
        except Exception as exc:   # one rule's missing description never blocks the email
            log["abstracts_failed"][rin] = f"{type(exc).__name__}: {exc}"
            continue
        cached[rin] = r
        if r:
            found[rin] = r
        else:
            log["abstracts_none"].append(rin)
    if cache:
        cache.write_text(json.dumps(cached, indent=1))
    return found, log
