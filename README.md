# vc-news-digest

A daily job that pulls RSS feeds from Indian news outlets, asks a Claude Haiku filter agent which stories
matter, asks a Haiku writer agent to write each post, and sends them to a private Telegram channel.

Topics: AI data centres (India), new businesses in India, and five thesis sectors (Advanced Manufacturing,
Semi-Con and Computing, Materials and Sustainability, Aerospace and Defense, Tech-Enabled Innovation).

## Run

    uv sync
    uv run python run.py --dry-run [--limit N]   # prints posts, sends nothing, writes no state
    uv run python run.py                         # live send

Config: `TELEGRAM_BOT_TOKEN` and `OWNER_CHAT_ID` come from `~/.config/vm-bridge/env`; the channel id goes in an
untracked `.env` as `DIGEST_CHAT_ID`. `MIN_SCORE` in `config.py` is the knob for how loose the filter is.
Failures DM the owner, never the channel. `launchd/com.ck.vc-news-digest.plist` runs it at 08:00 (copy it to
`~/Library/LaunchAgents` and load it yourself).

Both agents run as `claude -p --model haiku --output-format json --tools "" ...` (no tools), and all feed and
article text is passed inside `<data>` delimiters and treated as untrusted; replies are validated and dropped
if malformed.

## Feeds

`feeds.yaml` holds only feeds verified live (HTTP 200 and at least one item). Skipped outlets:

- Financial Express: feed URLs return 410 Gone or parse to zero items.
- VCCircle: feed URLs return 404 and its RSS page lists none.
