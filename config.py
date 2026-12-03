import os
from pathlib import Path

ROOT = Path(__file__).parent
DB_PATH = ROOT / "state.db"
FEEDS_PATH = ROOT / "feeds.yaml"
ENV_PATHS = [Path.home() / ".config/vm-bridge/env", ROOT / ".env"]

MIN_SCORE = 4  # 0-10; the single knob to tighten after the trial
BATCH_SIZE = 40
WORKERS = 4
HOURLY_LOOKBACK_HOURS = 6  # hourly mode: look this far behind last send for late-appearing items
DEFAULT_WINDOW_HOURS = 36  # used when there is no last send yet
HOURLY = bool(os.environ.get("DIGEST_HOURLY"))  # re-read in run.main once .env is loaded
FEED_FAIL_DAYS = 3  # runs in a row; 24 in hourly mode
SEND_DELAY = 3.0
CAPTION_LIMIT = 1024
SUMMARY_MAX_WORDS = 25  # prompt asks for one sentence this long; validate_post trims past ~+5
MIN_ARTICLE_CHARS = 600  # shorter extracts count as paywalled
ARTICLE_CHARS = 6000



def feedback_path() -> str:
    """Vote log written by the button bot; empty when the digest chat id is unset."""
    explicit = os.environ.get("DIGEST_FEEDBACK_FILE")
    if explicit:
        return explicit
    chat = os.environ.get("DIGEST_CHAT_ID", "")
    return f"/home/ubuntu/vm-bridge/chats/{chat}/state/feedback.jsonl" if chat else ""


FEEDBACK_FILE = feedback_path()  # re-read in run.main once .env is loaded

# Output order of the thesis sectors (four themes plus Private Capital).
SECTORS = [
    "Advanced Manufacturing",
    "Semi-Con and Computing",
    "Materials and Sustainability",
    "Aerospace and Defense",
    "Private Capital",
]
# Story kinds the filter may pass; any other or missing kind is treated as not relevant.
PASS_KINDS = {"sector_analysis", "policy", "strategy", "funding_deal", "sector_event", "private_capital"}
SECTOR_NOTES = {
    "Advanced Manufacturing": "smart Industrial 4.0 automation; advanced precision component technologies; robotics, electronics manufacturing, med-tech devices",
    "Semi-Con and Computing": "next-gen AI core chip architectures; advanced logic and HPC development; semiconductors (design, fabs, OSAT, equipment); data centre ecosystem including AI data centres; edge computing",
    "Materials and Sustainability": "advanced materials; net-zero carbon and circular tech; storage technology (batteries, grid storage); alternative energy systems",
    "Aerospace and Defense": "aerospace components; strategic sovereign defence systems; drones; space tech",
    "Private Capital": "India's private markets as an industry: VC, PE and AIF fundraising and fund launches; family offices and wealth moving into private capital; private-market regulation (SEBI AIF rules); venture and deep-tech funding trends",
}
