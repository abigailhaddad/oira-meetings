"""topic-mail is pinned to the same commit as every other Federal Data Stories pipeline, so a change to topic-mail's
main branch cannot change how this email is sent until the pin is moved on purpose."""
from pathlib import Path

REQS = (Path(__file__).resolve().parents[1] / "requirements-digest.txt").read_text().splitlines()


def test_topic_mail_is_pinned_to_a_commit():
    lines = [line for line in REQS if line.startswith("topic-mail")]
    assert lines == ["topic-mail @ git+https://github.com/abigailhaddad/topic-mail@dcd7fd5"]
