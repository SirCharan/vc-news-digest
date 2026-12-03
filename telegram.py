"""Send-only Telegram helper (stdlib urllib). Never polls."""
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from html import escape
from pathlib import Path
from typing import Any

import config


def load_env(paths: list[Path] = config.ENV_PATHS) -> None:
    for p in paths:
        if not p.exists():
            continue
        for line in p.read_text().splitlines():
            line = line.strip().removeprefix("export ")
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip("\"'"))


class ChatMigrated(RuntimeError):
    pass


def _open(req: urllib.request.Request) -> Any:
    """urlopen with retries on transient network errors (HTTP errors pass through)."""
    for delay in (2, 5, 10):
        try:
            return urllib.request.urlopen(req, timeout=60)
        except urllib.error.HTTPError:
            raise
        except (urllib.error.URLError, ConnectionError, TimeoutError):
            time.sleep(delay)
    return urllib.request.urlopen(req, timeout=60)


def tg(method: str, **params: object) -> dict:
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    data = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None}).encode()
    for _ in range(3):
        req = urllib.request.Request(f"https://api.telegram.org/bot{token}/{method}", data=data)
        try:
            with _open(req) as r:
                out = json.load(r)
        except urllib.error.HTTPError as e:
            out = json.loads(e.read() or b"{}")
            if e.code == 429:
                time.sleep(int(out.get("parameters", {}).get("retry_after", 5)) + 1)
                continue
        if out.get("ok"):
            return out["result"]
        new = out.get("parameters", {}).get("migrate_to_chat_id")
        if new:
            dm_owner(f"Digest group was upgraded to a supergroup. Set DIGEST_CHAT_ID={new} in .env.")
            raise ChatMigrated(f"telegram {method}: chat migrated to {new}; DIGEST_CHAT_ID must be updated")
        raise RuntimeError(f"telegram {method}: {out.get('description')}")
    raise RuntimeError(f"telegram {method}: rate limited")


def build_caption(headline: str, summary: str, why: str, links: list[tuple[str, str]], tag: str = "",
                  note: str = "", limit: int = config.CAPTION_LIMIT) -> str:
    """HTML caption <= limit after escaping. links = (outlet, url), primary first; never trimmed."""
    def cut(s: str, n: int) -> str:
        return s if len(s) <= n else s[: max(n - 1, 0)].rstrip() + "…"

    def esc(s: str) -> str:
        return escape(s, quote=False)

    def render(h: str, s: str, w: str, ls: list[tuple[str, str]]) -> str:
        parts = [f"<b>{esc(h)}</b>", esc(s), f"<i>Why it matters:</i> {esc(w)}"]
        if note:
            parts.append(f"<i>{esc(note)}</i>")
        first = f'<a href="{escape(ls[0][1], quote=True)}">Read ({esc(ls[0][0])})</a>' if ls else ""
        also = ", ".join(f'<a href="{escape(u, quote=True)}">{esc(o)}</a>' for o, u in ls[1:])
        parts.append(first + (f" · Also in: {also}" if also else "") + (f"\n{esc(tag)}" if tag else ""))
        return "\n\n".join(p for p in parts if p)

    uniq: dict[str, tuple[str, str]] = {}
    for o, u in links:
        if u.startswith(("http://", "https://")):
            uniq.setdefault(u, (o, u))
    links = list(uniq.values())
    h, s, w = headline, summary, why
    while len(render(h, s, w, links)) > limit:
        if len(s) > 60:
            s = cut(s, int(len(s) * 0.85))
        elif len(w) > 40:
            w = cut(w, int(len(w) * 0.85))
        else:
            h = cut(h, max(int(len(h) * 0.85), 10))
            s, w = cut(s, 30), cut(w, 30)
            if len(h) <= 10:
                break
    return render(h, s, w, links)


def send_text(chat_id: str, html: str, notify: bool = True, reply_markup: str | None = None) -> None:
    tg("sendMessage", chat_id=chat_id, text=html, parse_mode="HTML",
       disable_web_page_preview="true", disable_notification=None if notify else "true", reply_markup=reply_markup)


def send_post(chat_id: str, caption: str, image: str | None, reply_markup: str | None = None) -> None:
    """Photo post; text-only fallback if there is no image or Telegram rejects the photo."""
    if image and image.startswith(("http://", "https://")):
        try:
            tg("sendPhoto", chat_id=chat_id, photo=image, caption=caption, parse_mode="HTML", reply_markup=reply_markup)
            return
        except ChatMigrated:
            raise
        except RuntimeError:
            pass
    send_text(chat_id, caption, reply_markup=reply_markup)


def dm_owner(text: str) -> None:
    owner = os.environ.get("OWNER_CHAT_ID")
    if owner and os.environ.get("TELEGRAM_BOT_TOKEN"):
        tg("sendMessage", chat_id=owner, text=text[:4000])
