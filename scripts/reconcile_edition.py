"""Check that a rebuilt OIRA meetings email still holds everything an earlier edition of it had.

    python scripts/reconcile_edition.py posts/oira/2026-11-30.md out/2026-11-30_oira.md

Compared (the old file's front matter is ignored):
- every link target of the old email is in the new one (meeting pages, handouts, rule pages, OIRA review pages);
- every link text (RIN, meeting date and time, handout title) is in the new one;
- every rule title and every review title (a title whose leading words the new email says once for several alike
  reviews counts as present when its leading words and the rest are both there);
- every "requested by", "attending:", "federal:" and "handouts:" part of every meeting line;
- every economically significant / major rule flag and every OIRA conclusion the old email gave a review: said in the
  review's own line or under the label above it in the new email.
Prints one line per problem; exit status 1 if there are any. A difference in wording elsewhere (headings, labels, the
stage's words) is intended and not checked."""
from __future__ import annotations

import re
import sys
from pathlib import Path

LINK = re.compile(r"\[([^\]]*)\]\(([^)\s]+)\)")
REVIEW_LINE = re.compile(r"^- \[(\d{4}-[A-Z0-9]{4})\]\((\S+?)\) (.+)$")
CONCLUSIONS = ("cleared with changes", "cleared without changes", "withdrawn from review",
               "returned to the agency for reconsideration", "concluded because of a statutory or judicial deadline",
               "concluded because of an emergency", "improperly submitted", "exempt from the executive order")


def norm(s: str) -> str:
    s = s.replace("\\", "").replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return " ".join(s.lower().split())


def strip_front_matter(md: str) -> str:
    return md.split("\n---\n", 1)[1] if md.startswith("---\n") and "\n---\n" in md else md


def title_present(title: str, new: str) -> bool:
    """norm(title) is in the new email, or it is split into a leading part and a rest that both are."""
    t = norm(title).rstrip(". ")
    if t in new:
        return True
    words = t.split()
    return any(" ".join(words[:k]) in new and " ".join(words[k:]) in new for k in range(2, len(words)))


def review_title(rest: str) -> str:
    """The title in an old review line: after the RIN link, before ' · agency'."""
    return rest.split(" · ")[0]


def context(new_lines: list[str], rin: str) -> str:
    """Every line holding the RIN's review link (a rule can be in both the arrived and the cleared list), each with
    the nearest italic label above it, lowercased and joined. For the Top item's link line, the paragraphs above it
    (its reasons) too."""
    out = []
    for i, line in enumerate(new_lines):
        if f"[{rin}](" in line or (f"textfield={rin})" in line and ("OIRA's review" in line or line.startswith("[RIN "))):
            label = next((x for x in reversed(new_lines[:i]) if re.fullmatch(r"\*[^*]+\*", x.strip())), "")
            above = ""
            if line.startswith("[RIN "):
                j = max(k for k in range(i) if new_lines[k].startswith("#"))
                above = " ".join(new_lines[j:i])
            out.append(label + " " + above + " " + line)
    return norm(" ".join(out))


def reconcile(old_md: str, new_md: str) -> list[str]:
    old, new = strip_front_matter(old_md), new_md
    n = norm(new)
    probs = []
    for text, url in LINK.findall(old):
        if url not in new:
            probs.append(f"link missing: {url} ({text})")
        if f"[{text}]" not in new.replace("\\", "") and f"[{text}]" not in new:
            # a handout or rule title keeps its text; compare after escaping like the email does
            if norm(text) not in n:
                probs.append(f"link text missing: {text!r}")
    new_lines = new.split("\n")
    for line in old.split("\n"):
        m = REVIEW_LINE.match(line)
        if m:
            rin, _, rest = m.groups()
            title = review_title(rest)
            if not title_present(title, n):
                probs.append(f"review title missing: {rin} {title!r}")
            ctx = context(new_lines, rin)
            if not ctx:
                probs.append(f"review has no line: {rin}")
                continue
            low = norm(rest)
            for flag in ("economically significant", "major rule"):
                if f" · {flag}" in low and flag not in ctx:
                    probs.append(f"flag lost: {rin} {flag}")
            for c in CONCLUSIONS:
                if low.endswith(c) and c not in ctx:
                    probs.append(f"conclusion lost: {rin} {c}")
        for part in line.lstrip("- ").split(" · ") if line.startswith("- [") and "viewEO12866Meeting" in line else []:
            if part.startswith(("requested by", "attending:", "federal:", "handouts:")) and norm(part) not in n:
                probs.append(f"meeting detail missing: {part[:90]!r}")
        h = re.match(r"^\*\*\[(.+?)\]\((\S+?)\)\*\*", line)
        if h and not title_present(h.group(1), n):
            probs.append(f"rule title missing: {h.group(1)!r}")
    return probs


def main(argv: list[str]) -> int:
    old, new = (Path(a).read_text(encoding="utf-8") for a in argv[:2])
    probs = reconcile(old, new)
    for p in probs:
        print(p)
    print(f"{len(probs)} problems")
    return 1 if probs else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
