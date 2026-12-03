"""Daily VC news digest: fetch -> filter -> cluster -> articles -> write -> post."""
import argparse
import json
import os
import time
import traceback
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import agents
import article
import config
import fetch
import telegram


def cluster(items: list[fetch.Item], rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Merge relevant rows sharing an event_key into events (best score, first sector wins)."""
    events: dict[str, dict[str, Any]] = {}
    for r in sorted(rows, key=lambda r: -r["score"]):
        if not r["relevant"] or not r["india"] or r["score"] < config.MIN_SCORE:
            continue
        ev = events.setdefault(r["event_key"], {"sector": r["sector"], "kind": r.get("kind", "other"), "score": r["score"], "key": r["event_key"], "items": []})
        ev["items"].append(items[r["id"]])
    return list(events.values())


def merge_events(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One final Haiku pass merging events that are the same story across filter batches."""
    groups = agents.merge_pass([(e["items"][0].title, e["key"]) for e in events])
    merged = {i for g in groups for i in g}
    out = [e for i, e in enumerate(events) if i not in merged]
    for g in groups:
        grp = [events[i] for i in g]
        top = max(grp, key=lambda e: e["score"])
        out.append({"sector": top["sector"], "kind": top.get("kind", "other"), "score": top["score"], "key": top["key"],
                    "items": [it for e in grp for it in e["items"]]})
    return out


def build_event(ev: dict[str, Any]) -> dict[str, Any] | None:
    best, best_text, image = None, "", None
    for it in ev["items"][:4]:
        text, img = article.get_article(it.link)
        image = image or img
        if best is None or len(text) > len(best_text):
            best, best_text = it, text
    assert best is not None
    paywalled = len(best_text) < config.MIN_ARTICLE_CHARS
    body = best_text if not paywalled else best.blurb
    post = agents.write_post(best.title, body, paywalled)
    if post is None:
        return None
    ordered = [best] + [i for i in ev["items"] if i.link != best.link]
    links = list(dict.fromkeys((i.link, i.outlet) for i in ordered))
    links = [(o, u) for u, o in links]
    tag = "#" + "".join(w for w in ev["sector"].replace("-", " ").title().split())
    caption = telegram.build_caption(post["headline"], post["summary"], post["why"], links, tag,
                                     "Paywalled: summary based on the blurb." if paywalled else "")
    return {"sector": ev["sector"], "caption": caption, "image": image, "links": [u for _, u in links], "score": ev["score"],
            "kind": ev.get("kind", "other")}


def feedback_summary(lines: list[str], since: datetime, now: datetime | None = None) -> str:
    """Weekly vote digest from the button bot's JSONL; "" when no votes. Plain text (owner DMs are not HTML)."""
    last: dict[tuple[Any, Any], dict[str, Any]] = {}
    for ln in lines:
        try:
            v = json.loads(ln)
            ts = datetime.fromisoformat(str(v["ts"]).replace("Z", "+00:00"))
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=UTC)
            if ts < since or v["vote"] not in ("up", "down"):
                continue
            key = (v["message_id"], v["user_id"])
            if key not in last or ts >= last[key]["_ts"]:
                last[key] = {**v, "_ts": ts}
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
    if not last:
        return ""
    votes = list(last.values())
    up = sum(v["vote"] == "up" for v in votes)
    out = [f"Digest feedback {since:%d %b}-{(now or datetime.now(UTC)):%d %b}: 👍 {up} · 👎 {len(votes) - up}"]
    for label, field in (("By sector", "sector"), ("By kind", "kind")):
        c: dict[str, Counter[str]] = defaultdict(Counter)
        for v in votes:
            c[str(v.get(field) or "?")][v["vote"]] += 1
        out.append(f"\n{label}:")
        out += [f"{k}: 👍 {n['up']} 👎 {n['down']}" for k, n in sorted(c.items())]
    downs = [v for v in votes if v["vote"] == "down"]
    if downs:
        out.append("\n👎 stories:")
        out += [f"- {v.get('headline', '')} {v.get('url', '')}".rstrip() for v in downs[:15]]
    return "\n".join(out)


def weekly_feedback_dm(con: Any) -> None:
    """Once a week DM the owner the vote summary. Never raises."""
    try:
        now = datetime.now(UTC)
        row = con.execute("select v from meta where k='last_feedback_dm'").fetchone()
        since = datetime.fromtimestamp(float(row[0]), UTC) if row else None
        if since is not None and now - since >= timedelta(days=7):
            lines = Path(config.FEEDBACK_FILE).read_text(encoding="utf-8").splitlines() if config.FEEDBACK_FILE else []
            text = feedback_summary(lines, since, now)
            if text:
                telegram.dm_owner(text)
        if since is None or now - since >= timedelta(days=7):
            con.execute("insert or replace into meta values('last_feedback_dm', ?)", (str(now.timestamp()),))
            con.commit()
    except Exception as e:
        print(f"weekly feedback DM failed: {e}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="print posts; send nothing, write no state")
    ap.add_argument("--limit", type=int, help="cap the number of feed items (testing)")
    ap.add_argument("--seed", action="store_true", help="mark every current feed item seen; no model, no posts")
    args = ap.parse_args()
    telegram.load_env()
    config.HOURLY = bool(os.environ.get("DIGEST_HOURLY"))
    if config.HOURLY:
        config.FEED_FAIL_DAYS = 24
    config.FEEDBACK_FILE = config.feedback_path()
    t0 = time.time()
    agents.COSTS.clear()
    con = fetch.db()
    try:
        if args.seed:
            all_items, _ = fetch.fetch_all(fetch.load_feeds())
            fetch.mark_seen(con, [i.link for i in all_items])
            fetch.set_last_send(con, t0)
            print(f"seeded {len(all_items)} items")
            return
        chat = os.environ.get("DIGEST_CHAT_ID", "")
        if not args.dry_run and not chat:
            raise SystemExit("DIGEST_CHAT_ID missing (put it in .env)")
        since = fetch.last_send(con) or time.time() - config.DEFAULT_WINDOW_HOURS * 3600
        all_items, status = fetch.fetch_all(fetch.load_feeds())
        seen = {r[0] for r in con.execute("select url from seen")}
        if config.HOURLY:
            since -= config.HOURLY_LOOKBACK_HOURS * 3600  # seen table prevents repeats
        items = fetch.select_new(all_items, seen, since)
        n_new = len(items)
        if args.limit:
            items = items[: args.limit]
        batches = [items[i: i + config.BATCH_SIZE] for i in range(0, len(items), config.BATCH_SIZE)]

        def run_batch(b: list[fetch.Item]) -> list[dict[str, Any]]:
            try:
                return agents.filter_batch(b)
            except Exception as e:  # one bad batch must not sink the day, but say so
                print(f"filter batch failed: {e}")
                return []
        with ThreadPoolExecutor(config.WORKERS) as ex:
            results = list(ex.map(run_batch, batches))
        rows = [{**r, "id": r["id"] + n * config.BATCH_SIZE} for n, rs in enumerate(results) for r in rs]
        passed = [r for r in rows if r["relevant"] and r["score"] >= config.MIN_SCORE]
        no_india = [r for r in rows if r["relevant"] and r["score"] >= config.MIN_SCORE and not r["india"]]
        batch_events = cluster(items, rows)
        events = merge_events(batch_events)
        with ThreadPoolExecutor(config.WORKERS) as ex:
            built = [b for b in ex.map(build_event, events) if b]
        cost = sum(agents.COSTS)
        order = {s: i for i, s in enumerate(config.SECTORS)}
        built.sort(key=lambda b: (order[b["sector"]], -b["score"]))
        groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for b in built:
            groups[b["sector"]].append(b)

        def stats(posted: int) -> str:
            return (f"stats: fetched={len(all_items)} new={n_new} used={len(items)} passed_filter={len(passed)} "
                    f"dropped_no_india={len(no_india)} events_after_batch_merge={len(batch_events)} "
                    f"events_after_final_merge={len(events)} posted={posted} per_sector={dict(Counter(b['sector'] for b in built))} "
                    f"cost=${cost:.4f} wall={time.time() - t0:.0f}s")

        if args.dry_run:
            for r_ in no_india:
                print(f"NO-INDIA DROPPED: {items[r_['id']].title}")
            for sector, posts in groups.items():
                print(f"\n===== {sector} ({len(posts)}) =====")
                for p in posts:
                    print(f"\n[image: {p['image']}] [merged: {len(p['links'])} sources]\n{p['caption']}\n")
            if not built and not config.HOURLY:
                print("No relevant stories today")
            print(stats(len(built)))
            return

        fetch.meta_add(con, "cost", cost)  # before sending so a mid-send failure still records it
        fetch.meta_add(con, "runs", 1)
        sent_n = 0
        if not built and not config.HOURLY:
            telegram.send_text(chat, "No relevant stories today")
        for sector, posts in groups.items():
            if not config.HOURLY:
                telegram.send_text(chat, f"<b>{sector}</b>", notify=False)
                time.sleep(config.SEND_DELAY)
            for p in posts:
                markup = json.dumps({"inline_keyboard": [[
                    {"text": "👍", "callback_data": f"fb:u:{p.get('kind', 'other')}:{int(p['score'])}"},
                    {"text": "👎", "callback_data": f"fb:d:{p.get('kind', 'other')}:{int(p['score'])}"}]]})
                telegram.send_post(chat, p["caption"], p["image"], markup)
                fetch.mark_seen(con, p["links"])
                fetch.meta_add(con, "posts", 1)
                sent_n += 1
                time.sleep(config.SEND_DELAY)
        fetch.mark_seen(con, [i.link for i in items])
        fetch.set_last_send(con, t0)
        bad = fetch.record_failures(con, status)
        if bad:
            telegram.dm_owner(f"Feeds failing {config.FEED_FAIL_DAYS}+ {'runs' if config.HOURLY else 'days'}: " + ", ".join(bad))
        if built:
            tot, runs, npost = (fetch.meta_add(con, k, 0) for k in ("cost", "runs", "posts"))
            telegram.send_text(chat, f"Cost since last update: ${tot:.2f} (est.) · {runs:.0f} run{'' if runs == 1 else 's'}"
                               f" · {npost:.0f} post{'' if npost == 1 else 's'}", notify=False)
            for k in ("cost", "runs", "posts"):
                con.execute("delete from meta where k=?", (k,))
            con.commit()
        weekly_feedback_dm(con)
        print(stats(sent_n))
    except SystemExit:
        raise
    except Exception:
        tb = traceback.format_exc()
        print(tb)
        if not args.dry_run:
            try:
                telegram.dm_owner("vc-news-digest failed:\n" + tb[-3500:])
            except Exception:
                pass
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
