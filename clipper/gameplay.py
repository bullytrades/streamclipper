"""Keep clips to actual gameplay of the channel's game.

Two checks:
  * the stream's category (Twitch / Kick say what is being streamed: "Just Chatting",
    "Grand Theft Auto V"...). Parts in another category are never clipped.
  * when no category is known (YouTube, TikTok, uploads): the picture. Gameplay moves across the
    whole screen; a streamer talking to the camera is a mostly still picture.
"""
import json
import re
import subprocess
import urllib.request

import numpy as np

# categories that are not gameplay at all
NOT_GAMEPLAY = {
    "just chatting", "talk shows & podcasts", "irl", "music", "asmr", "pools, hot tubs, and beaches",
    "art", "makers & crafting", "food & drink", "travel & outdoors", "sports", "special events",
    "science & technology", "fitness & health", "meditation & mindfulness", "beauty & body art",
    "software and game development", "politics", "slots", "virtual casino", "co-working & studying",
    "animals, aquariums, and zoos", "dj", "casino",
}
# labels that don't say which game (YouTube's categories)
GENERIC = {"gaming", "games", "video games", "entertainment", "people & blogs", "people and blogs", "comedy",
           "howto & style", "film & animation", "education", "nonprofits & activism"}
# category names that count as the loadout's game (GTA 6 only: GTA V is where the RP servers are)
GAME_PATTERNS = {"GTA 6": r"grand theft auto (vi|6)\b|\bgta ?(vi|6)\b",
                 "GTA V": r"grand theft auto (v|5)\b|\bgta ?(v|5)\b"}

TWITCH_CLIENT_ID = "kimne78kx3ncx6brgo4mv6wki5h1ko"  # the public web-player id (no account needed)


def category_ok(category, settings):
    """True if the category is gameplay of the loadout's game, False if not, None if unknown."""
    if not category:
        return None
    from .posting import channel_game
    cat = category.strip().lower()
    if cat in GENERIC:  # says nothing about which game
        return None
    fam = channel_game(settings)
    if fam == "IRL":  # an IRL channel wants the opposite: real life, not games
        return cat in NOT_GAMEPLAY or "irl" in cat or "chatting" in cat
    if fam:
        if fam in GAME_PATTERNS:
            return bool(re.search(GAME_PATTERNS[fam], cat))
        return fam.lower() in cat
    return cat not in NOT_GAMEPLAY


def twitch_category(login):
    """What a Twitch streamer is streaming right now ('Just Chatting', 'Grand Theft Auto V'), or None."""
    body = json.dumps({"query": '{ user(login: %s) { stream { game { name } } } }' % json.dumps(login.lower())})
    req = urllib.request.Request("https://gql.twitch.tv/gql", data=body.encode(), method="POST",
                                 headers={"Client-ID": TWITCH_CLIENT_ID, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            data = json.load(r)
        return (((data.get("data") or {}).get("user") or {}).get("stream") or {}).get("game", {}).get("name")
    except Exception:  # noqa: BLE001 - offline / changed API: just don't know
        return None


def allowed_seconds(info, n, settings):
    """Per-second True/False from a downloaded video's info (Twitch VOD chapters, Kick/Twitch category).
    None when the video says nothing about what was played."""
    # only Twitch names a stream's chapters after the game played; YouTube chapters are just
    # titles ("Intro", "The heist"...) and say nothing about the game
    source = (info.get("extractor_key") or info.get("extractor") or "").lower()
    chapters = [c for c in (info.get("chapters") or []) if c.get("title")] if "twitch" in source else []
    if chapters:
        mask = np.zeros(n, dtype=bool)
        for c in chapters:
            if category_ok(c["title"], settings):
                a = int(c.get("start_time") or 0)
                b = int(c.get("end_time") or n)
                mask[max(0, a):min(n, b)] = True
        return mask
    if not any(k in source for k in ("twitch", "kick")):
        return None  # YouTube / TikTok categories are just "Gaming" or empty: no game info
    cats = info.get("categories") or []
    oks = [category_ok(c, settings) for c in cats if c and c.lower() != "gaming"]
    oks = [o for o in oks if o is not None]
    if oks:
        return np.full(n, any(oks), dtype=bool)
    return None


def motion(video_path, start=None, length=None):
    """(share of the picture that changes, share of screen areas where something moves), or None."""
    cmd = ["ffmpeg", "-v", "error"]
    if start is not None:
        cmd += ["-ss", f"{start:.2f}"]
    cmd += ["-i", str(video_path)]
    if length is not None:
        cmd += ["-t", f"{length:.2f}"]
    cmd += ["-an", "-vf", "fps=3,scale=48:27,format=gray", "-f", "rawvideo", "-"]
    try:
        raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    except (subprocess.CalledProcessError, OSError):
        return None
    frames = np.frombuffer(raw, dtype=np.uint8)
    size = 48 * 27
    if len(frames) < size * 4:
        return None
    frames = frames[: len(frames) // size * size].reshape(-1, 27, 48).astype(np.int16)
    moved = np.abs(np.diff(frames, axis=0)) > 12  # which pixels changed, per frame
    changed = moved.reshape(len(moved), -1).mean(axis=1)            # how much of the picture changed
    blocks = moved.reshape(len(moved), 3, 9, 6, 8).mean(axis=(2, 4))  # 3x6 areas of the screen
    spread = (blocks > 0.03).reshape(len(moved), -1).mean(axis=1)   # in how many areas something moved
    return float(np.median(changed)), float(np.median(spread))


def looks_like_talking(video_path, start=None, length=None):
    """A mostly still picture where only one spot moves (a person talking to the camera).
    Gameplay moves a lot, or moves all over the screen even when the camera is nearly still."""
    m = motion(video_path, start, length)
    if m is None:
        return False
    changed, spread = m
    return changed < 0.06 and spread < 0.4  # careful: only clear cases (no real footage to tune on)
