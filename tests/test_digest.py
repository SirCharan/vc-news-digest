import json
import re
import sqlite3
import time
from datetime import UTC, datetime
from html import unescape

import pytest

import config
import fetch
import run
import telegram

markups: list[str | None] = []


def it(link: str, pub: float | None = None) -> fetch.Item:
    return fetch.Item("X", "t", "b", link, pub)


def test_duplicates_merge_and_low_scores_drop():
    items = [it("http://a"), it("http://b"), it("http://c"), it("http://d")]
    rows = [
        {"id": 0, "relevant": True, "india": True, "sector": "Semi-Con and Computing", "score": 8.0, "event_key": "k1"},
        {"id": 1, "relevant": True, "india": True, "sector": "Semi-Con and Computing", "score": 6.0, "event_key": "k1"},
        {"id": 2, "relevant": True, "india": True, "sector": "Advanced Manufacturing", "score": 1.0, "event_key": "k2"},
        {"id": 3, "relevant": False, "india": True, "sector": "Advanced Manufacturing", "score": 9.0, "event_key": "k3"},
    ]
    events = run.cluster(items, rows)
    assert len(events) == 1
    assert [i.link for i in events[0]["items"]] == ["http://a", "http://b"]


def test_caption_fits_after_escaping():
    nasty = "<&>" * 400
    cap = telegram.build_caption(nasty, nasty, nasty, [("Out", f"http://x/{i}?a=1&b=2") for i in range(5)], "#Tag")
    assert len(cap) <= config.CAPTION_LIMIT
    assert unescape(cap).count("<b>") == 1  # markup intact, not cut mid-tag


def test_sectors_are_the_five_sectors():
    assert config.SECTORS == [
        "Advanced Manufacturing",
        "Semi-Con and Computing",
        "Materials and Sustainability",
        "Aerospace and Defense",
        "Private Capital",
    ]
    assert list(config.SECTOR_NOTES) == config.SECTORS


def test_validate_filter_enforces_kind_allow_list():
    import agents

    def row(i, kind):
        r = {"id": i, "india": True, "relevant": True, "sector": "Advanced Manufacturing", "score": 7, "event_key": f"k{i}"}
        return r if kind is None else {**r, "kind": kind}

    out = agents.validate_filter([row(0, "order_win"), row(1, None), row(2, "policy")], 3)
    assert {r["id"]: r["relevant"] for r in out} == {0: False, 1: False, 2: True}


def test_since_window():
    now = time.time()
    items = [it("http://old", now - 7200), it("http://new", now - 60), it("http://undated"),
             it("http://seen", now - 60), it("http://new", now - 60)]
    got = fetch.select_new(items, {"http://seen"}, now - 3600)
    assert [i.link for i in got] == ["http://new", "http://undated"]


def test_merged_event_renders_every_distinct_link_by_outlet():
    links = [("Mint", "http://m/1"), ("BusinessLine", "http://b/2"), ("Hindu", "http://h/3"),
             ("Mint", "http://m/1")]
    long = "word " * 150
    cap = telegram.build_caption("Head", long, long, links, "#T")
    assert len(cap) <= config.CAPTION_LIMIT
    assert cap.count("<a href=") == 3  # duplicate URL collapsed, none dropped
    assert "Also in: " in cap and ">BusinessLine<" in cap and ">Hindu<" in cap


def test_non_india_rows_do_not_become_events():
    items = [it("http://a")]
    rows = [{"id": 0, "relevant": True, "india": False, "sector": "Advanced Manufacturing", "score": 9.0,
             "event_key": "k"}]
    assert run.cluster(items, rows) == []


def test_validate_groups_rejects_overlap_and_bad_ids():
    from agents import validate_groups
    assert validate_groups([[0, 1], [2, 3]], 4) == [[0, 1], [2, 3]]
    assert validate_groups([[0, 1], [1, 2]], 4) == []
    assert validate_groups([[0, 9]], 4) == []


def _drive(monkeypatch, tmp_path, argv, hourly, built, pub=None, batches=None, cost=0.0):
    """Run run.main with no network; returns (sent texts, sent posts, sqlite con)."""
    tmp_path.mkdir(exist_ok=True)
    sent: list[str] = []
    posts: list[str] = []
    markups.clear()
    con = sqlite3.connect(tmp_path / "s.db")
    con.executescript("create table if not exists seen(url text primary key, ts real);"
                      "create table if not exists meta(k text primary key, v text);"
                      "create table if not exists feedfail(url text primary key, streak int);")
    fetch.set_last_send(con, time.time())
    monkeypatch.setattr(fetch, "db", lambda: con)
    monkeypatch.setattr(telegram, "load_env", lambda: None)
    monkeypatch.setattr(telegram, "send_text", lambda chat, html, notify=True, reply_markup=None: (sent.append(html), markups.append(reply_markup)))
    monkeypatch.setattr(telegram, "send_post", lambda chat, cap, img, reply_markup=None: (posts.append(cap), markups.append(reply_markup)))
    monkeypatch.setattr(telegram, "dm_owner", lambda t: None)
    monkeypatch.setattr(fetch, "load_feeds", lambda: [])
    monkeypatch.setattr(fetch, "fetch_all", lambda feeds: ([it("http://a", pub), it("http://b", pub)], {}))
    monkeypatch.setattr(run.agents, "filter_batch", lambda b: batches.append(b) or [] if batches is not None else [])
    monkeypatch.setattr(run, "merge_events", lambda ev: ev)
    monkeypatch.setattr(run, "build_event", lambda ev: run.agents.COSTS.append(cost) or built)
    monkeypatch.setattr(run, "cluster", lambda items, rows: [{"sector": "Advanced Manufacturing", "score": 5, "key": "k", "items": items}])
    monkeypatch.setattr(run.time, "sleep", lambda s: None)
    monkeypatch.setattr(config, "HOURLY", False)
    monkeypatch.setattr(config, "FEED_FAIL_DAYS", 3)
    monkeypatch.setenv("DIGEST_CHAT_ID", "c")
    monkeypatch.setenv("DIGEST_HOURLY", "1" if hourly else "")
    monkeypatch.setattr("sys.argv", ["run.py", *argv])
    run.main()
    return sent, posts, con


def test_hourly_sends_no_empty_post_and_no_headers(monkeypatch, tmp_path):
    sent, posts, _ = _drive(monkeypatch, tmp_path, [], True, None)
    assert sent == [] and posts == []
    assert config.FEED_FAIL_DAYS == 24
    built = {"sector": "Advanced Manufacturing", "caption": "cap", "image": None, "links": ["http://a"], "score": 5}
    sent, posts, _ = _drive(monkeypatch, tmp_path, [], True, built)
    assert [m for m in sent if "Cost" not in m] == [] and posts == ["cap"]


def test_daily_still_sends_empty_notice_and_headers(monkeypatch, tmp_path):
    sent, _, _ = _drive(monkeypatch, tmp_path, [], False, None)
    assert sent == ["No relevant stories today"]
    built = {"sector": "Advanced Manufacturing", "caption": "cap", "image": None, "links": ["http://a"], "score": 5}
    sent, posts, _ = _drive(monkeypatch, tmp_path, [], False, built)
    assert [m for m in sent if "Cost" not in m] == ["<b>Advanced Manufacturing</b>"] and posts == ["cap"]


def test_seed_marks_seen_and_posts_nothing(monkeypatch, tmp_path):
    built = {"sector": "Advanced Manufacturing", "caption": "cap", "image": None, "links": ["http://a"], "score": 5}
    sent, posts, con = _drive(monkeypatch, tmp_path, ["--seed"], True, built)
    assert sent == [] and posts == []
    assert {r[0] for r in con.execute("select url from seen")} == {"http://a", "http://b"}
    assert fetch.last_send(con) is not None


def test_hourly_lookback_picks_up_late_item(monkeypatch, tmp_path):
    for hourly, want in ((True, 1), (False, 0)):
        batches: list[list[fetch.Item]] = []
        _drive(monkeypatch, tmp_path / str(hourly), [], hourly, None, pub=time.time() - 1800, batches=batches)
        assert len(batches) == want


def test_cost_sums_across_calls_and_bad_values_count_zero(monkeypatch):
    class P:
        returncode = 0
        stderr = ""
        def __init__(self, c):
            self.stdout = f'{{"result": "x", "total_cost_usd": {c}}}'
    agents_mod = run.agents
    agents_mod.COSTS.clear()
    for c in ("0.25", '"oops"', "null", "0.5"):
        monkeypatch.setattr(agents_mod.subprocess, "run", lambda *a, c=c, **k: P(c))
        agents_mod.call_claude("p")
    assert sum(agents_mod.COSTS) == 0.75


def test_cost_line_sent_last_after_posts_and_resets(monkeypatch, tmp_path):
    built = {"sector": "Advanced Manufacturing", "caption": "cap", "image": None, "links": ["http://a"], "score": 5}
    sent, posts, con = _drive(monkeypatch, tmp_path, [], True, built, cost=0.14)
    assert posts == ["cap"] and sent == ["Cost since last update: $0.14 (est.) · 1 run · 1 post"]
    assert con.execute("select count(*) from meta where k in ('cost','runs','posts')").fetchone()[0] == 0


def test_no_post_run_carries_cost_forward(monkeypatch, tmp_path):
    sent, _, _ = _drive(monkeypatch, tmp_path, [], True, None, cost=0.10)
    assert sent == []
    built = {"sector": "Advanced Manufacturing", "caption": "cap", "image": None, "links": ["http://b"], "score": 5}
    sent, _, _ = _drive(monkeypatch, tmp_path, [], True, built, cost=0.05)
    assert sent == ["Cost since last update: $0.15 (est.) · 2 runs · 1 post"]


@pytest.mark.parametrize("text", [
    "The firm raised Rs. 500 crore from investors.",
    "Tata Electronics Pvt. Ltd. will build a fab in Gujarat.",
    "N. Chandrasekaran said the U.S. unit will list in 2027.",
    "Revenue grew 12.5% to Rs. 4,200 crore.",
])
def test_validate_post_keeps_one_sentence_summary_intact(text):
    from agents import validate_post
    out = validate_post({"headline": "H", "why": "W", "summary": text})
    assert out is not None and out["summary"] == text


def test_validate_post_keeps_first_sentence_of_long_summary():
    from agents import validate_post
    two = "Adani will invest $5 billion in data centres. The first site opens in 2027."
    out = validate_post({"headline": "H", "why": "W", "summary": two})
    assert out is not None and out["summary"] == "Adani will invest $5 billion in data centres."


def test_tg_retries_transient_network_errors(monkeypatch):
    import io
    import urllib.error

    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "t")
    monkeypatch.setattr(telegram.time, "sleep", lambda s: None)
    calls = []

    def flaky(fail: int):
        def urlopen(req, timeout=None):
            calls.append(1)
            if len(calls) <= fail:
                raise urllib.error.URLError(ConnectionResetError(104, "Connection reset by peer"))
            return io.BytesIO(b'{"ok": true, "result": {"id": 1}}')
        return urlopen

    monkeypatch.setattr(telegram.urllib.request, "urlopen", flaky(2))
    assert telegram.tg("sendMessage", chat_id="1") == {"id": 1}
    assert len(calls) == 3
    calls.clear()
    monkeypatch.setattr(telegram.urllib.request, "urlopen", flaky(99))
    with pytest.raises(urllib.error.URLError):
        telegram.tg("sendMessage", chat_id="1")
    assert len(calls) == 4


def test_story_post_gets_vote_buttons_and_nothing_else_does(monkeypatch, tmp_path):
    built = {"sector": "Advanced Manufacturing", "caption": "cap", "image": None, "links": ["http://a"], "score": 5,
             "kind": "funding_deal"}
    sent, posts, _ = _drive(monkeypatch, tmp_path, [], False, built)
    assert posts == ["cap"] and len(sent) == 2  # header + cost line
    story = [m for m in markups if m]
    assert len(story) == 1 and len(markups) == 3
    row = json.loads(story[0])["inline_keyboard"]
    assert len(row) == 1 and len(row[0]) == 2
    assert all(re.fullmatch(r"fb:[ud]:[a-z_]+:\d+", b["callback_data"]) for b in row[0])
    assert [b["callback_data"] for b in row[0]] == ["fb:u:funding_deal:5", "fb:d:funding_deal:5"]


def test_feedback_summary_dedupes_filters_and_handles_empty():
    def line(ts, user, vote, msg=1, sector="Private Capital", kind="funding_deal", head="H&1"):
        return json.dumps({"ts": ts, "chat_id": 1, "message_id": msg, "user_id": user, "user_name": "u", "vote": vote,
                           "kind": kind, "score": 6, "headline": head, "sector": sector, "url": f"http://x/{msg}"})
    since = datetime(2026, 12, 1, tzinfo=UTC)
    lines = [
        line("2026-12-02T10:00:00+00:00", 7, "up"),
        line("2026-12-02T11:00:00+00:00", 7, "down"),  # flip: counts once, as down
        line("2026-12-02T12:00:00+00:00", 8, "up", msg=2, sector="Aerospace and Defense", kind="policy"),
        "not json{",
        line("2026-11-20T12:00:00+00:00", 9, "down", msg=3),  # before cutoff
    ]
    out = run.feedback_summary(lines, since, datetime(2026, 12, 8, tzinfo=UTC))
    assert "👍 1 · 👎 1" in out
    assert "Private Capital: 👍 0 👎 1" in out and "policy: 👍 1 👎 0" in out
    assert out.count("http://x/") == 1 and "http://x/1" in out and "http://x/3" not in out
    print(out)
    assert run.feedback_summary([], since) == ""
    assert run.feedback_summary(["bad"], since) == ""


def test_feed_failure_reported_once_at_threshold():
    con = sqlite3.connect(":memory:")
    con.execute("create table feedfail(url text primary key, streak int)")
    runs = [fetch.record_failures(con, {"u": False}) for _ in range(config.FEED_FAIL_DAYS + 1)]
    assert runs[config.FEED_FAIL_DAYS - 1] == ["u"]
    assert runs[config.FEED_FAIL_DAYS] == []
