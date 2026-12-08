"""Feed fetching and the SQLite state (seen URLs, last send, feed failure streaks)."""
import re
import sqlite3
import time
import urllib.request
from dataclasses import dataclass
from html import unescape
from pathlib import Path

import feedparser
import yaml

import config

UA = "Mozilla/5.0 (Macintosh) vc-news-digest/0.1"


@dataclass
class Item:
    outlet: str
    title: str
    blurb: str
    link: str
    published: float | None  # epoch seconds, None when the feed gives no date


def db(path: Path = config.DB_PATH) -> sqlite3.Connection:
    con = sqlite3.connect(path)
    con.executescript(
        "create table if not exists seen(url text primary key, ts real);"
        "create table if not exists meta(k text primary key, v text);"
        "create table if not exists feedfail(url text primary key, streak int);"
    )
    return con


def last_send(con: sqlite3.Connection) -> float | None:
    row = con.execute("select v from meta where k='last_send'").fetchone()
    return float(row[0]) if row else None


def set_last_send(con: sqlite3.Connection, ts: float) -> None:
    con.execute("insert or replace into meta values('last_send', ?)", (str(ts),))
    con.commit()


def meta_add(con: sqlite3.Connection, k: str, d: float) -> float:
    """Add d to a numeric meta value (missing = 0); returns the new value."""
    row = con.execute("select v from meta where k=?", (k,)).fetchone()
    v = (float(row[0]) if row else 0.0) + d
    con.execute("insert or replace into meta values(?, ?)", (k, str(v)))
    con.commit()
    return v


def mark_seen(con: sqlite3.Connection, urls: list[str]) -> None:
    con.executemany("insert or ignore into seen values(?, ?)", [(u, time.time()) for u in urls])
    con.commit()


def select_new(items: list[Item], seen: set[str], since: float) -> list[Item]:
    """Items newer than `since` (undated ones pass) and not already seen; one per link."""
    out, links = [], set()
    for it in items:
        if it.link in seen or it.link in links:
            continue
        if it.published is not None and it.published <= since:
            continue
        links.add(it.link)
        out.append(it)
    return out


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def parse_feed(outlet: str, raw: bytes) -> list[Item]:
    items = []
    for e in feedparser.parse(raw).entries:
        link = e.get("link", "")
        if not link.startswith(("http://", "https://")) or not e.get("title"):
            continue
        t = e.get("published_parsed") or e.get("updated_parsed")
        items.append(Item(outlet, _clean(e["title"]), _clean(e.get("summary", ""))[:600], link,
                          time.mktime(t) - time.timezone if t else None))
    return items


def load_feeds() -> list[dict[str, str]]:
    feeds: list[dict[str, str]] = yaml.safe_load(config.FEEDS_PATH.read_text())["feeds"]
    return feeds


def fetch_all(feeds: list[dict[str, str]]) -> tuple[list[Item], dict[str, bool]]:
    """Returns every item plus {feed url: ok}."""
    items: list[Item] = []
    status: dict[str, bool] = {}
    for f in feeds:
        try:
            req = urllib.request.Request(f["url"], headers={"User-Agent": UA})
            raw = urllib.request.urlopen(req, timeout=20).read()
            got = parse_feed(f["outlet"], raw)
            status[f["url"]] = bool(got)
            items += got
        except Exception:
            status[f["url"]] = False
    return items, status


def record_failures(con: sqlite3.Connection, status: dict[str, bool]) -> list[str]:
    """Update streaks; return feed URLs that have now failed FEED_FAIL_DAYS runs in a row."""
    bad = []
    for url, ok in status.items():
        row = con.execute("select streak from feedfail where url=?", (url,)).fetchone()
        streak = 0 if ok else (row[0] if row else 0) + 1
        con.execute("insert or replace into feedfail values(?, ?)", (url, streak))
        if streak == config.FEED_FAIL_DAYS:
            bad.append(url)
    con.commit()
    return bad
