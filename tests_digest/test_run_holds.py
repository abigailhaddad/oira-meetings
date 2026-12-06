"""A send is held, not sent thinner, when reginfo.gov's review XML or its economically significant search can't be
read (run.py). No network: the data, reviews and send are stand-ins."""
import datetime as dt
import sys

import pytest
import topic_mail
from topic_mail import HELD_EXIT, HeldSend, LLMCheck

from oira_digest import run

NOW = dt.datetime.now(dt.timezone.utc)
FACTS = {"meetings": [1], "rules": [], "n_new": 1, "n_updated": 0}


def _wire(monkeypatch, tmp_path, rv_log, meetings=True):
    pick = {"week": run.data.monday(NOW.date()), "base_rule": "x",
            "head": {"rev": "abcdef123456", "at": NOW, "title": "t"},
            "base": {"rev": "123456abcdef", "at": NOW, "title": "t"}}
    monkeypatch.setattr(run.data, "commits", lambda: [{"rev": "abcdef123456", "at": NOW, "title": "t"}])
    monkeypatch.setattr(run.data, "read_sent", lambda root: [])
    monkeypatch.setattr(run.data, "pick", lambda cs, sent: pick)
    monkeypatch.setattr(run.data, "load", lambda rev: None)
    monkeypatch.setattr(run.facts, "compute", lambda cur, base, d: {**FACTS, "meetings": [1] if meetings else []})
    monkeypatch.setattr(run.reviews, "load", lambda week: (None if "reviews_omitted" in rv_log else {"arrived": [], "cleared": []}, rv_log))
    monkeypatch.setattr(run.rank, "build", lambda f, rv: [])
    monkeypatch.setattr(run.render, "subject", lambda f, rv: "S")
    monkeypatch.setattr(run.render, "body", lambda f, rv, ab: "B")
    monkeypatch.setattr(run.render, "style_problems", lambda *a: [])
    sent = []

    def fake_send(topic, subject, body, edition, mode, preview_to, llm=None):
        sent.append(mode)
        if mode == "send" and llm is not None and llm.problems:
            raise HeldSend(llm.problems, {"action": "draft"})
        return {"action": "created"}
    monkeypatch.setattr(topic_mail, "send", fake_send)
    monkeypatch.setattr(run.posts, "was_sent", lambda r: False)
    return sent, ["--mode", "send", "--scheduled", "--out", str(tmp_path / "out"), "--root", str(tmp_path)]


@pytest.mark.parametrize("key,name", [("reviews_omitted", "review XML"), ("es_omitted", "ES search")])
def test_a_failed_review_source_holds_the_send(monkeypatch, tmp_path, capsys, key, name):
    sent, args = _wire(monkeypatch, tmp_path, {key: "URLError: down"})
    assert run.main(args) == HELD_EXIT
    err = capsys.readouterr().err
    assert name in err and "HELD" in err
    assert sent == ["send"]   # send() saves the draft itself and raises


def test_build_records_each_failed_source(monkeypatch, tmp_path):
    _wire(monkeypatch, tmp_path, {"reviews_omitted": "x", "es_omitted": "y"})
    llm = LLMCheck(env=None)
    run.build([{"rev": "r", "at": NOW, "title": "t"}], [], llm=llm)
    assert len(llm.sources_down) == 2


def test_working_sources_send_as_before(monkeypatch, tmp_path):
    sent, args = _wire(monkeypatch, tmp_path, {})
    assert run.main(args) == 0 and sent == ["send"]


def test_a_failed_source_does_not_stop_a_draft_or_dry_run(monkeypatch, tmp_path):
    sent, args = _wire(monkeypatch, tmp_path, {"reviews_omitted": "x"})
    assert run.main(["--mode", "draft", "--out", str(tmp_path / "out"), "--root", str(tmp_path)]) == 0
    assert sent == ["draft"]


def test_quiet_week_is_green_with_working_sources(monkeypatch, tmp_path):
    sent, args = _wire(monkeypatch, tmp_path, {}, meetings=False)
    assert run.main(args) == 0 and sent == []


@pytest.mark.parametrize("key", ["reviews_omitted", "es_omitted"])
def test_quiet_week_still_checks_the_review_sources(monkeypatch, tmp_path, capsys, key):
    sent, args = _wire(monkeypatch, tmp_path, {key: "URLError: down"}, meetings=False)
    assert run.main(args) == HELD_EXIT and sent == []
    assert run.main(["--mode", "dry-run", "--out", str(tmp_path / "out"), "--root", str(tmp_path)]) == HELD_EXIT


def _old_head(monkeypatch, tmp_path):
    sent, args = _wire(monkeypatch, tmp_path, {})
    old = NOW - dt.timedelta(days=9)
    monkeypatch.setattr(run.data, "commits", lambda: [{"rev": "abcdef123456", "at": old, "title": "t"}])
    return args


def test_thursday_fallback_holds_when_no_refresh_succeeded_this_week(monkeypatch, tmp_path):
    args = _old_head(monkeypatch, tmp_path)
    monkeypatch.setattr(run.data, "last_refresh", lambda token=None: NOW - dt.timedelta(days=9))
    assert run.main(args) == HELD_EXIT
    monkeypatch.setattr(run.data, "last_refresh", lambda token=None: None)
    assert run.main(args) == HELD_EXIT


def test_thursday_fallback_is_green_when_the_refresh_ran_and_found_nothing(monkeypatch, tmp_path):
    args = _old_head(monkeypatch, tmp_path)
    monkeypatch.setattr(run.data, "last_refresh", lambda token=None: NOW)
    assert run.main(args) == 0


def test_thursday_fallback_holds_when_run_history_cant_be_read(monkeypatch, tmp_path, capsys):
    args = _old_head(monkeypatch, tmp_path)

    def down(token=None):
        raise OSError("HTTP 502")
    monkeypatch.setattr(run.data, "last_refresh", down)
    assert run.main(args) == HELD_EXIT
    assert "run history unreadable" in capsys.readouterr().err


def test_refresh_problems_boundary():
    monday = run.data.monday(NOW.date())
    start = dt.datetime.combine(monday, dt.time(0), dt.timezone.utc)
    assert run.refresh_problems(monday, lambda t: start) == []
    assert run.refresh_problems(monday, lambda t: start - dt.timedelta(seconds=1))
