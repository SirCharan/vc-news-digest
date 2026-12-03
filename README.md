# vc-news-digest

A job that pulls RSS feeds from Indian news outlets, asks a Claude Haiku filter agent which stories
matter, asks a Haiku writer agent to write each post, and sends them to a Telegram group.

Topics: four India thesis sectors (Advanced Manufacturing, Semi-Con and Computing, Materials and
Sustainability, Aerospace and Defense) plus Private Capital (India's VC, PE and AIF industry). Passes sector
policy, supply-chain and analysis stories, company strategic moves, funding and deals, and sector conclaves;
routine order wins, earnings, macro, geopolitics and awards are filtered out.

## Run

    uv sync
    uv run python run.py --dry-run [--limit N]   # prints posts, sends nothing, writes no state
    uv run python run.py                         # live send
    uv run python run.py --seed                  # mark all current items seen, post nothing (first deploy)

Every story post carries 👍 / 👎 buttons. A separate bot logs taps to `DIGEST_FEEDBACK_FILE` (default `/home/ubuntu/vm-bridge/chats/<chat id>/state/feedback.jsonl`); weekly the owner gets a DM summarising the votes (by sector and kind, plus 👎 stories).

Config: `TELEGRAM_BOT_TOKEN` and `OWNER_CHAT_ID` come from `/etc/vm-bridge/env` (systemd) or
`~/.config/vm-bridge/env`; the chat id goes in an untracked `.env` as `DIGEST_CHAT_ID`. `MIN_SCORE` in
`config.py` is the knob for how loose the filter is. Failures DM the owner, never the group. After a run that posts, one silent line reports the Haiku cost since the last
line (`Cost since last update: $0.14 (est.) · 3 runs · 5 posts`); the figure is the CLI's API-equivalent estimate, not a bill.

Deploy: runs hourly on a Linux VM as `ubuntu` in `/home/ubuntu/vc-news-digest`. Copy `systemd/*` to
`/etc/systemd/system`, run `uv run python run.py --seed` once, then `systemctl enable --now vc-news-digest.timer`.
Set `DIGEST_HOURLY=1` in `.env` for hourly mode: no "no stories" post, no sector headers (every post carries a
sector hashtag), and the feed-failure alert fires after 24 runs instead of 3. Without it the daily behaviour applies.

Both agents run as `claude -p --model haiku --output-format json --tools "" ...` (no tools), and all feed and
article text is passed inside `<data>` delimiters and treated as untrusted; replies are validated and dropped
if malformed.

## Feeds

`feeds.yaml` holds only feeds verified live (HTTP 200 and at least one item). Skipped outlets:

- Financial Express: feed URLs return 410 Gone or parse to zero items.
- VCCircle: feed URLs return 404 and its RSS page lists none.
