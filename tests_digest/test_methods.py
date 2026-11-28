"""methods/oira.md (data-stories.abigailhaddad.com/oira/#how) links to the rules instead of repeating them, so it
can't drift: no model ids, no dollar amounts, no numbers, and no string copied from the rules code."""
import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
METHODS = ROOT / "methods" / "oira.md"
RULES = [ROOT / "oira_digest" / f for f in ("facts.py", "render.py", "data.py", "run.py")]
ALLOWED_NUMBERS = {"12866"}   # Executive Order 12866, the name of the meetings, not a setting


def keep(s):
    """A phrase, pattern or long term worth flagging; not a URL, an identifier or a common short word."""
    if len(s) < 8 or "\n" in s or s.startswith("http"):
        return False
    if re.fullmatch(r"\w+", s):                      # one word: only long terms ("undefinitized"), not identifiers
        return len(s) >= 10 and "_" not in s
    return True


def literals(paths):
    """String constants in the rules code worth flagging, leaving out docstrings."""
    out = set()
    for p in paths:
        tree = ast.parse(p.read_text(encoding="utf-8"))
        docs = {id(n.body[0].value) for n in ast.walk(tree)
                if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef)) and n.body
                and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
        for n in ast.walk(tree):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs:
                s = n.value.strip()
                if keep(s):
                    out.add(s)
    return out


def test_methods_has_no_model_id_or_dollars():
    md = METHODS.read_text(encoding="utf-8")
    assert "claude-" not in md.lower()
    assert not re.search(r"\$\s?\d", md)


def test_methods_has_no_numbers_outside_links():
    prose = re.sub(r"\[[^\]]*\]\([^)]*\)", " ", METHODS.read_text(encoding="utf-8"))
    assert set(re.findall(r"\d[\d,.]*", prose)) <= ALLOWED_NUMBERS


def test_methods_copies_nothing_from_the_rules_code():
    prose = re.sub(r"\]\([^)]*\)", "]", METHODS.read_text(encoding="utf-8")).lower()
    copied = sorted(s for s in literals(RULES) if s.lower() in prose)
    assert not copied, copied
