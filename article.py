"""Full-article text and og:image via trafilatura. Content is untrusted data."""
import urllib.request

import trafilatura

import config
from fetch import UA


def get_article(url: str) -> tuple[str, str | None]:
    """Returns (text, image_url); ("", None) on any failure."""
    try:
        html = urllib.request.urlopen(
            urllib.request.Request(url, headers={"User-Agent": UA}), timeout=20
        ).read().decode("utf-8", "replace")
        text = trafilatura.extract(html) or ""
        meta = trafilatura.extract_metadata(html)
        img = meta.image if meta else None
        if img and not img.startswith(("http://", "https://")):
            img = None
        return text[: config.ARTICLE_CHARS], img
    except Exception:
        return "", None
