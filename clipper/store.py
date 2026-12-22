"""Persistent storage for streamers, settings and processed videos (a JSON file)."""
import json
import os
import re
import threading
from pathlib import Path

DATA_DIR = Path(os.environ.get("CLIPPER_DATA") or Path(__file__).resolve().parent.parent / "data")
DB_FILE = DATA_DIR / "db.json"
PLATFORMS = ("twitch", "youtube", "tiktok", "kick")

DEFAULT_SETTINGS = {
    "clips_per_video": 5,       # how many highlights to cut from each video
    "clip_before": 12,          # seconds of lead-in before the peak
    "clip_after": 18,           # seconds kept after the peak
    "videos_per_scan": 2,       # latest N videos checked per streamer
    "vertical": True,           # also export 9:16 versions for TikTok/Shorts (needed to post as a Short)
    "sensitivity": 2.0,         # z-score threshold; lower = more clips
    "captions": True,           # burn TikTok-style captions in + quote titles (needs faster-whisper)
    "caption_model": "base",    # whisper size: tiny / base / small (bigger = better but slower)
    "chat_weight": 0.55,        # how much chat counts vs. audio (auto-tuned by your 👍/👎)
    "start_with_windows": False,  # PC: open StreamClipper in the background when Windows starts
    "skip_intro_outro": True,   # never clip the first/last bit of a video (intros, outros, end credits)
    "watermark": "@BloxHighlights1",  # shown on every clip; empty = no watermark
    "channel_name": "Blox Highlights",  # used in the ready-made video descriptions
    "hashtags": "#roblox #funny #gaming #clips #shorts",
    "live_clips_per_hour": 8,   # cap on clips made from a live stream per hour
    "live_check_minutes": 2,    # how often offline streamers are checked for going live
}

_lock = threading.RLock()


def _empty():
    return {"streamers": [], "settings": dict(DEFAULT_SETTINGS), "processed": [], "clips": []}


def load():
    with _lock:
        if not DB_FILE.exists():
            return _empty()
        db = json.loads(DB_FILE.read_text())
        db.setdefault("settings", {})
        for k, v in DEFAULT_SETTINGS.items():
            db["settings"].setdefault(k, v)
        for k in ("streamers", "processed", "clips"):
            db.setdefault(k, [])
        return db


def save(db):
    with _lock:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        tmp = DB_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(db, indent=2))
        tmp.replace(DB_FILE)


def parse_streamer(text, platform=None):
    """Accept 'name', '@name', or a full channel URL. Returns (platform, name)."""
    t = text.strip().rstrip("/")
    yt = re.search(r"youtube\.com/(?:(@[^/?#]+)|channel/(UC[\w-]+)|c/([^/?#]+)|user/([^/?#]+))", t)
    if yt:
        return "youtube", next(g for g in yt.groups() if g).lstrip("@")
    for p, host in (("twitch", "twitch.tv/"), ("tiktok", "tiktok.com/@"), ("kick", "kick.com/")):
        if host in t:
            return p, t.split(host, 1)[1].split("/")[0].split("?")[0]
    if platform not in PLATFORMS:
        raise ValueError(f"Pick a platform: {', '.join(PLATFORMS)} (or paste a channel URL)")
    return platform, t.lstrip("@")


def add_streamer(text, platform=None, profile=None):
    platform, name = parse_streamer(text, platform)
    if not name:
        raise ValueError("Empty streamer name")
    db = load()
    if any(s["platform"] == platform and s["name"].lower() == name.lower() for s in db["streamers"]):
        raise ValueError(f"{platform}/{name} is already added")
    entry = {"platform": platform, "name": name}
    if profile and profile.get("found"):
        entry.update({k: profile[k] for k in ("display", "avatar") if profile.get(k)})
    db["streamers"].append(entry)
    save(db)
    return platform, name


def remove_streamer(platform, name):
    db = load()
    before = len(db["streamers"])
    db["streamers"] = [s for s in db["streamers"]
                       if not (s["platform"] == platform and s["name"].lower() == name.lower())]
    save(db)
    return len(db["streamers"]) < before


def add_clips(clips):
    """Append clips to the library (thread-safe read-modify-write)."""
    with _lock:
        db = load()
        db["clips"].extend(clips)
        save(db)


def is_fresh():
    """True when nothing has been saved yet (new install, or a host that wiped its disk)."""
    return not DB_FILE.exists()
