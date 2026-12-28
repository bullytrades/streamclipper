"""Persistent storage for streamers, settings and processed videos (a JSON file)."""
import json
import os
import re
import threading
import time
from pathlib import Path

DATA_DIR = Path(os.environ.get("CLIPPER_DATA") or Path(__file__).resolve().parent.parent / "data")
DB_FILE = DATA_DIR / "db.json"
PLATFORMS = ("twitch", "youtube", "tiktok", "kick")

DEFAULT_SETTINGS = {
    "clips_per_video": 5,       # how many highlights to cut from each video
    "clip_before": 12,          # seconds of lead-in before the peak
    "clip_after": 18,           # seconds kept after the peak
    "action_max_seconds": 180,  # a fight / chase keeps the clip going until it's over, up to this long
    "videos_per_scan": 2,       # latest N videos checked per streamer
    "vertical": True,           # also export 9:16 versions for TikTok/Shorts (needed to post as a Short)
    "sensitivity": 2.0,         # z-score threshold; lower = more clips
    "captions": True,           # burn TikTok-style captions in + quote titles (needs faster-whisper)
    "caption_model": "base",    # whisper size: tiny / base / small (bigger = better but slower)
    "chat_weight": 0.55,        # how much chat counts vs. audio (auto-tuned by your 👍/👎)
    "start_with_windows": False,
    "youtube_live_check": "5h",  # how often to check if YouTube streamers are live: off / 5h / 1h / normal
    "radar": True,          # 🚨 watch the popular streamers for something big happening
    "radar_record": True,   # …and record that streamer for a while when it goes off
    "radar_minutes": 20,    # how long an alarm recording lasts
    "radar_max": 1,         # alarm recordings at the same time (keeps the PC light)
    "radar_clips": 4,       # viewer clips in 10 minutes that count as "something happened"  # PC: open StreamClipper in the background when Windows starts
    "skip_intro_outro": True,   # never clip the first/last bit of a video (intros, outros, end credits)
    "watermark": "@BloxHighlights1",  # shown on every clip; empty = no watermark
    "channel_name": "Blox Highlights",  # used in the ready-made video descriptions
    "gameplay_only": True,
    "quality_bar": 0.0,
    "vertical_style": "auto",
    "bleep": "slurs",
    "team_folder": "",  # a OneDrive / Google Drive folder shared with your partner (shared clip list)
    "team_password": "",  # the StreamClipper website's password - the team chat goes through the website
    "team_site": "",      # blank = the usual StreamClipper website
    "my_name": "",      # shown as "posted by …" and on clips your partner gets from you  # off / slurs / all (slurs + strong swears) - needs Auto captions  # TikTok layout: auto (zoom for IRL, fit for games) / fit / zoom / fill  # how picky the "is this boring?" check is: -1.5 relaxed, 0 normal, 1.5 picky      # skip Just Chatting / talking-to-camera parts
    "main_game": "",            # the channel's game (Roblox, GTA...) for titles & tags; empty = guess from hashtags
    "hashtags": "#roblox #funny #gaming #clips #shorts",
    "live_clips_per_hour": 8,   # cap on clips made from a live stream per hour
    "live_check_minutes": 2,    # how often offline streamers are checked for going live
}

# Settings that belong to this computer, not to a channel: loadouts never change these.
MACHINE_KEYS = {"start_with_windows", "live_check_minutes", "chat_weight", "team_folder", "my_name",
                "youtube_live_check", "radar", "radar_record", "radar_minutes", "radar_max", "radar_clips",
                "team_password", "team_site"}

_lock = threading.RLock()


def loadout_values(settings):
    return {k: v for k, v in settings.items() if k in DEFAULT_SETTINGS and k not in MACHINE_KEYS}


def _empty():
    return {"streamers": [], "settings": dict(DEFAULT_SETTINGS), "processed": [], "clips": []}


def load():
    with _lock:
        db = json.loads(DB_FILE.read_text()) if DB_FILE.exists() else _empty()
        db.setdefault("settings", {})
        for k, v in DEFAULT_SETTINGS.items():
            db["settings"].setdefault(k, v)
        for k in ("streamers", "processed", "clips", "folders"):
            db.setdefault(k, [])
        db.setdefault("tally", {})
        db.setdefault("team_deleted", {})  # uid -> time: clips deleted here (so a shared team list deletes them too)
        for c in db["clips"]:
            c.setdefault("uid", new_uid())  # per streamer: what happened to clips that were deleted (for the scoreboard)
        if not db.get("loadouts"):  # first time: today's settings become the first loadout
            name = (db["settings"].get("channel_name") or "My settings").strip()[:40] or "My settings"
            db["loadouts"] = {name: loadout_values(db["settings"])}
            db["loadout"] = name
        if db.get("loadout") not in db["loadouts"]:
            db["loadout"] = next(iter(db["loadouts"]))
        return db


def save(db):
    with _lock:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        tmp = DB_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(db, indent=2))
        for i in range(10):  # Windows: antivirus / another reader can hold the file for a moment
            try:
                tmp.replace(DB_FILE)
                break
            except PermissionError:
                if i == 9:
                    raise
                time.sleep(0.1 * (i + 1))


def save_loadout(db, name):
    """Store the current settings under `name` (new or existing) and make it the active loadout."""
    name = name.strip()[:40]
    if name:
        db["loadouts"][name] = loadout_values(db["settings"])
        db["loadout"] = name


def use_loadout(name):
    with _lock:
        db = load()
        if name in db["loadouts"]:
            # settings a loadout was saved without (added in a later update) go back to their defaults
            db["settings"].update({**loadout_values(DEFAULT_SETTINGS), **db["loadouts"][name]})
            db["loadout"] = name
            save(db)
        return db


def delete_loadout(name):
    with _lock:
        db = load()
        if name in db["loadouts"] and len(db["loadouts"]) > 1:
            del db["loadouts"][name]
            if db["loadout"] == name:
                db["loadout"] = next(iter(db["loadouts"]))
                db["settings"].update(db["loadouts"][db["loadout"]])
            save(db)
        return db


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


def new_uid():
    import uuid
    return uuid.uuid4().hex[:12]


def add_clips(clips):
    """Append clips to the library (thread-safe read-modify-write)."""
    for c in clips:
        c.setdefault("uid", new_uid())  # stays the same on every PC that shares the clip
    with _lock:
        db = load()
        db["clips"].extend(clips)
        save(db)


def is_fresh():
    """True when nothing has been saved yet (new install, or a host that wiped its disk)."""
    return not DB_FILE.exists()
