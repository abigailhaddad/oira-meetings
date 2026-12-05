"""methods/oira.md, shown at data-stories.abigailhaddad.com/oira/#how.

The page links to the code that holds the rules instead of repeating them: no model ids, no dollar amounts, no
numbers, and no term, label or pattern copied from the rules code (checks.rule_strings)."""
from pathlib import Path

from topic_mail import checks

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "methods" / "oira.md"
METHODS_RULES = [ROOT / f for f in ("oira_digest/facts.py", "oira_digest/render.py", "oira_digest/data.py",
                                    "oira_digest/run.py", "oira_digest/reviews.py", "oira_digest/rank.py",
                                    "oira_digest/abstracts.py")]
METHODS_ALLOWED_NUMBERS = {"12866"}   # Executive Order 12866, the name of the meetings, not a setting


def test_methods_has_no_model_id_dollars_or_numbers():
    assert not checks.methods_problems(PAGE, METHODS_ALLOWED_NUMBERS)


def test_methods_copies_nothing_from_the_rules_code():
    assert not checks.methods_problems(PAGE, METHODS_ALLOWED_NUMBERS, forbidden=checks.rule_strings(METHODS_RULES))
