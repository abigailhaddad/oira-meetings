"""README.md stays short enough not to go out of date: no model ids, no dollar amounts, no numbers outside links
and code, and it links the Hugging Face dataset and the website. Every relative link points at a file that exists."""
from pathlib import Path

from topic_mail import checks

README = Path(__file__).resolve().parents[1] / "README.md"
MUST_LINK = ["https://huggingface.co/datasets/abigailhaddad/oira-eo12866-meetings", "https://data-stories.abigailhaddad.com/oira/"]
ALLOWED_NUMBERS = {"12866"}   # Executive Order 12866


def test_readme():
    assert not checks.readme_problems(README, must_link=MUST_LINK, allowed_numbers=ALLOWED_NUMBERS)
