import time
from html import unescape

import config
import fetch
import run
import telegram


def it(link: str, pub: float | None = None) -> fetch.Item:
    return fetch.Item("X", "t", "b", link, pub)


def test_duplicates_merge_and_low_scores_drop():
    items = [it("http://a"), it("http://b"), it("http://c"), it("http://d")]
    rows = [
        {"id": 0, "relevant": True, "sector": "AI Data Centres", "score": 8.0, "event_key": "k1"},
        {"id": 1, "relevant": True, "sector": "AI Data Centres", "score": 6.0, "event_key": "k1"},
        {"id": 2, "relevant": True, "sector": "New Businesses", "score": 1.0, "event_key": "k2"},
        {"id": 3, "relevant": False, "sector": "New Businesses", "score": 9.0, "event_key": "k3"},
    ]
    events = run.cluster(items, rows)
    assert len(events) == 1
    assert [i.link for i in events[0]["items"]] == ["http://a", "http://b"]


def test_caption_fits_after_escaping():
    nasty = "<&>" * 400
    cap = telegram.build_caption(nasty, nasty, nasty, [f"http://x/{i}?a=1&b=2" for i in range(30)], "#Tag")
    assert len(cap) <= config.CAPTION_LIMIT
    assert unescape(cap).count("<b>") == 1  # markup intact, not cut mid-tag


def test_since_window():
    now = time.time()
    items = [it("http://old", now - 7200), it("http://new", now - 60), it("http://undated"),
             it("http://seen", now - 60), it("http://new", now - 60)]
    got = fetch.select_new(items, {"http://seen"}, now - 3600)
    assert [i.link for i in got] == ["http://new", "http://undated"]
