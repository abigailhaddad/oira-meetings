"""methods/oira.md, shown at data-stories.abigailhaddad.com/oira/#how."""
import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


# ── the methods page hard-codes nothing that can drift ──────────────────
# methods/oira.md links to the code that holds the rules instead of repeating them: no model ids, no dollar amounts, no
# numbers, and no term, label or pattern copied from the rules code.
METHODS_RULES = [ROOT / f for f in ("oira_digest/facts.py", "oira_digest/render.py", "oira_digest/data.py", "oira_digest/run.py")]
METHODS_ALLOWED_NUMBERS = {"12866"}   # Executive Order 12866, the name of the meetings, not a setting


def _rule_strings(paths):
    """What a methods page could copy from the rules code: every string in a module-level constant (term lists,
    labels, settings) and every regex pattern, plus each plain-words alternative inside a pattern ("not awarded" in
    r"not (?:been )?awarded|..."). Left out: URLs, strings under 8 characters, and single words under 12 (common
    words such as "contracts" would match any description)."""
    out = set()
    for p in paths:
        tree = ast.parse(p.read_text(encoding="utf-8"))
        found = []
        for n in tree.body:
            if isinstance(n, (ast.Assign, ast.AnnAssign)):
                targets = n.targets if isinstance(n, ast.Assign) else [n.target]
                if any(isinstance(t, ast.Name) and t.id.isupper() for t in targets) and n.value is not None:
                    found += [c.value for c in ast.walk(n.value) if isinstance(c, ast.Constant) and isinstance(c.value, str)]
        for n in ast.walk(tree):
            if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name)
                    and n.func.value.id == "re" and n.args and isinstance(n.args[0], ast.Constant)
                    and isinstance(n.args[0].value, str)):
                found.append(n.args[0].value)
        for s in found:
            for piece in [s] + s.split("|"):
                piece = re.sub(r"\\b|\(\?:|[()?]", "", piece).strip()
                if len(piece) < 8 or piece.startswith("http") or "\n" in piece:
                    continue
                if re.fullmatch(r"\w+", piece) and len(piece) < 12:
                    continue
                out.add(piece)
    return out


def test_methods_has_no_model_id_or_dollars():
    md = (ROOT / "methods/oira.md").read_text(encoding="utf-8")
    assert "claude-" not in md.lower()
    assert not re.search(r"\$\s?\d", md)


def test_methods_has_no_numbers_outside_links():
    prose = re.sub(r"\[[^\]]*\]\([^)]*\)", " ", (ROOT / "methods/oira.md").read_text(encoding="utf-8"))
    assert set(re.findall(r"\d[\d,.]*", prose)) <= METHODS_ALLOWED_NUMBERS


def test_methods_copies_nothing_from_the_rules_code():
    prose = re.sub(r"\]\([^)]*\)", "]", (ROOT / "methods/oira.md").read_text(encoding="utf-8")).lower()
    copied = sorted(s for s in _rule_strings(METHODS_RULES)
                    if re.search(r"(?<!\w)" + re.escape(s.lower()) + r"(?!\w)", prose))
    assert not copied, copied
