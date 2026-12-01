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

# Output order: AI data centres, the five thesis sectors, then other new businesses.
SECTORS = [
    "AI Data Centres",
    "Advanced Manufacturing",
    "Semi-Con and Computing",
    "Materials and Sustainability",
    "Aerospace and Defense",
    "Tech-Enabled Innovation",
    "New Businesses",
]
THESIS = SECTORS[1:6]
SECTOR_NOTES = {
    "AI Data Centres": "AI data centres in India only (capacity, campuses, GPUs clusters, power and cooling for them)",
    "Advanced Manufacturing": "smart Industrial 4.0 automation; advanced precision component technologies; robotics, electronics and med-tech",
    "Semi-Con and Computing": "next-gen AI core chip architectures; advanced logic and HPC development; semiconductors; data-centre ecosystem; edge computing",
    "Materials and Sustainability": "advanced materials; net-zero carbon circular tech; storage technology; alternative energy systems",
    "Aerospace and Defense": "aerospace components; strategic sovereign defence systems; drones; space tech",
    "Tech-Enabled Innovation": "IP-led companies building differentiated industrial or consumer solutions with defensible moats",
    "New Businesses": "new businesses in India, any sector: funding rounds, new launches, corporate new ventures, policy and sector shifts",
}
