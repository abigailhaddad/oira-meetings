import datetime, os, sys
import pandas as pd
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import refresh


def test_window_three_months_midmonth_and_january():
    assert refresh.window(datetime.date(2026, 11, 9)) == [("2026-09", "09/01/2026", "09/30/2026"),
                                                         ("2026-10", "10/01/2026", "10/31/2026"),
                                                         ("2026-11", "11/01/2026", "11/09/2026")]
    assert refresh.window(datetime.date(2027, 1, 3))[:2] == [("2026-11", "11/01/2026", "11/30/2026"),
                                                            ("2026-12", "12/01/2026", "12/31/2026")]
    assert refresh.window(datetime.date(2028, 3, 1))[0] == ("2028-01", "01/01/2028", "01/31/2028")


def test_every_older_month_is_listed_from_the_datasets_first_day():
    old = refresh.listed_only(datetime.date(2026, 12, 1))
    assert old[0] == ("2025-01", "01/20/2025", "01/31/2025")          # the dataset starts 2025-01-20
    assert old[-1] == ("2026-09", "09/01/2026", "09/30/2026")          # the month before the full window
    assert len(old) == 21 and [t for t, _, _ in old] == sorted({t for t, _, _ in old})
    assert not {t for t, _, _ in old} & {t for t, _, _ in refresh.window(datetime.date(2026, 12, 1))}
    assert refresh.listed_only(datetime.date(2025, 2, 10)) == []       # the window reaches back past START
    assert refresh.window(datetime.date(2025, 2, 10)) == [("2025-01", "01/20/2025", "01/31/2025"),
                                                         ("2025-02", "02/01/2025", "02/10/2025")]


def test_an_older_month_is_reread_only_for_a_meeting_we_dont_hold():
    listing = {"rows_viewall": [{"meeting_id": "1"}, {"meeting_id": "2"}]}
    assert refresh.gained(listing, ["1", "2", "9"]) == []                # one we hold that the site dropped: kept, no re-read
    assert refresh.gained(listing, ["1"]) == ["2"]
    assert refresh.gained({}, ["1"]) == []


def test_merge_keeps_old_and_new_wins():
    old = pd.DataFrame({"meeting_id": ["1", "2"], "meeting_type": ["Scheduled", "Completed"]})
    new = pd.DataFrame({"meeting_id": ["1", "3"], "meeting_type": ["Completed", "Scheduled"]})
    m = refresh.merge_by_key(old, new, "meeting_id").set_index("meeting_id")
    assert sorted(m.index) == ["1", "2", "3"] and m.loc["1", "meeting_type"] == "Completed"


def test_attendees_replaced_per_meeting():
    old = pd.DataFrame({"meeting_id": ["1", "1", "2"], "name": ["a", "b", "c"]})
    new = pd.DataFrame({"meeting_id": ["1"], "name": ["z"]})
    a = refresh.merge_attendees(old, new, ["1"])
    assert sorted(a["name"]) == ["c", "z"]


def test_card_counts_come_from_the_tables():
    import card
    m = pd.DataFrame({"meeting_id": ["1", "2", "3"]})
    a = pd.DataFrame({"meeting_id": ["1", "1", "2"]})
    d = pd.DataFrame({"document_id": ["10", "11", "12"], "sha256": ["x", "x", "y"],
                      "text_path": ["text/a.txt", "", None]})
    c = card.render(m, a, d, "2026-11-15")
    assert "3 meetings" in c and "3 attendee rows" in c and "list none (1)" in c
    assert "1 listings are byte-identical" in c and "extracted text for 1 of them" in c
    assert "2 handouts have no extracted text" in c and "last read on 2026-11-15" in c


def test_hf_retry_retries_transient_errors_only(monkeypatch):
    import httpx
    import pytest
    from huggingface_hub.errors import HfHubHTTPError
    monkeypatch.setattr(refresh.time, "sleep", lambda s: None)

    def failing(status, n):
        calls = []
        def fn():
            calls.append(1)
            if len(calls) <= n:
                resp = httpx.Response(status, request=httpx.Request("POST", "https://huggingface.co/x"))
                raise HfHubHTTPError(str(status), response=resp)
            return "ok"
        return fn, calls

    fn, calls = failing(502, 2)
    assert refresh.hf_retry(fn) == "ok" and len(calls) == 3
    fn, calls = failing(429, 9)
    with pytest.raises(HfHubHTTPError):
        refresh.hf_retry(fn)
    assert len(calls) == 4
    fn, calls = failing(403, 9)
    with pytest.raises(HfHubHTTPError):
        refresh.hf_retry(fn)
    assert len(calls) == 1
    tries = []
    def drops():
        tries.append(1)
        if len(tries) == 1:
            raise httpx.ReadTimeout("slow")
        return "ok"
    assert refresh.hf_retry(drops) == "ok" and len(tries) == 2
