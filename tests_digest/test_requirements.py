"""topic-mail is pinned to the same commit as every other Federal Data Stories pipeline, in requirements and in every
uses: line, so a change to topic-mail's main branch cannot change how this email is sent until the pin is moved on
purpose."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQS = (ROOT / "requirements-digest.txt").read_text().splitlines()
PIN = "15335284bae4b61bf3212f8d4fb349de39259eed"


def test_topic_mail_is_pinned_to_a_commit():
    lines = [line for line in REQS if line.startswith("topic-mail")]
    assert lines == [f"topic-mail @ git+https://github.com/abigailhaddad/topic-mail@{PIN}"]


def test_every_uses_line_has_the_same_pin():
    uses = re.findall(r"uses:\s*abigailhaddad/topic-mail/(\S+)", (ROOT / ".github/workflows/oira_digest.yml").read_text())
    assert len(uses) == 2 and all(u.endswith("@" + PIN) for u in uses), uses
