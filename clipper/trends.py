"""What's hot right now: words and names that keep showing up in this week's most-watched YouTube videos
about the loadout's topic (a new Roblox game, a GTA 6 update, an IRL streamer everyone talks about).

Refreshed every few hours in the background. Titles and tags only use a trending phrase when the clip is
really about it (it's in the stream title or what was said) - nothing gets clickbaited onto a random clip.
"""
import json
import re
import threading
import time
import urllib.parse
from collections import defaultdict

from .store import DATA_DIR

FILE = DATA_DIR / "trends.json"
REFRESH_HOURS = 6
QUERIES = {"roblox": ["roblox", "roblox new game"], "gta 6": ["gta 6"], "gta v": ["gta 5"],
           "irl": ["irl stream", "kick streamer", "streamer irl"]}
# YouTube search filter: sorted by views, uploaded this week, videos only
WEEK_BY_VIEWS = "CAMSBAgDEAE%3D"

STOP = set("""a an the and or but of to in on at for with from by is are was were be been it its this that these those
i im i'm you your we our they he she his her my me us them what who how why when where which there here not no yes
so too very just only even ever all any some more most much many new best top first last next one two three
vs v ft feat part ep episode day days night week live stream streamer streaming video videos clip clips shorts short
funny moments moment compilation highlights reaction reacts react try tried trying get got getting go going went
make made making play playing played game games gaming gameplay full official update trailer guide tutorial how to
can cant can't will wont won't do does did dont don't have has had like out up down off over into after before
roblox gta gta6 gta5 vi 6 5 irl kick twitch youtube tiktok """.split())
GENERIC = {"free", "real", "insane", "crazy", "craziest", "funniest", "best", "worst", "pro", "noob", "hacker",
           "secret", "challenge", "every", "everything", "nobody", "everyone", "won", "lost", "win", "lose", "rich", "poor",
           "found", "finally", "never", "always", "world", "people", "guy", "girl", "man", "boy", "kid", "kids", "minutes",
           "hours", "hour", "years", "year", "100", "1", "2", "3", "10", "24", "1000"}

_lock = threading.Lock()


def _key(fam):
    return (fam or "").strip().lower()


def _load():
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _titles(query, n=60):
    import yt_dlp
    from .fetch import base_opts, check_youtube_background, note_youtube_error
    url = f"https://www.youtube.com/results?search_query={urllib.parse.quote(query)}&sp={WEEK_BY_VIEWS}&hl=en&gl=US"
    check_youtube_background()
    try:
        with yt_dlp.YoutubeDL(base_opts(extract_flat=True, playlistend=n, quiet=True)) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception as e:  # noqa: BLE001
        note_youtube_error(e)
        raise
    return [(e.get("title") or "", e.get("channel") or e.get("uploader") or "") for e in info.get("entries") or []]


def _words(title):
    t = re.sub(r"[^\w' ]+", " ", title.lower())
    return [w.strip("'") for w in t.split() if w.strip("'")]


def phrases(titles, top=12):
    """Phrases (1-5 words) used by several different channels this week, most widespread first."""
    seen = defaultdict(set)
    for title, channel in titles:
        words = _words(title)
        found = set()
        for n in (5, 4, 3, 2, 1):
            for i in range(len(words) - n + 1):
                gram = words[i:i + n]
                if gram[0] in STOP or gram[-1] in STOP or all(w in STOP or w in GENERIC for w in gram):
                    continue
                if n == 1 and (gram[0] in GENERIC or len(gram[0]) < 4 or gram[0].isdigit()):
                    continue
                found.add(" ".join(gram))
        for g in found:
            seen[g].add(channel or title)
    ranked = sorted(((len(ch), g) for g, ch in seen.items() if len(ch) >= 3), key=lambda x: (-x[0], -len(x[1])))
    def inside(short, long_):
        return f" {short} " in f" {long_} "
    out = []
    for count, g in ranked:
        if any(inside(g, o) for o, _ in out):  # a piece of something we already have
            continue
        # a longer form used nearly as often replaces the short one ("grow a garden" over "garden")
        out = [(o, c) for o, c in out if not (inside(o, g) and count >= 0.7 * c)]
        if any(inside(o, g) for o, _ in out):
            continue
        out.append((g, count))
        if len(out) >= top:
            break
    return [{"phrase": " ".join(w.capitalize() if w not in ("a", "of", "the", "in", "on") else w for w in g.split()),
             "channels": c} for g, c in out]


def refresh(fam, log=print):
    rows = []
    for q in QUERIES.get(_key(fam), [fam or "gaming"]):
        try:
            rows += _titles(q)
        except Exception as e:  # noqa: BLE001 - keep the last list
            log(f"  trending check failed for '{q}': {str(e)[:120]}")
    if not rows:
        return None
    found = phrases(rows)
    with _lock:
        data = _load()
        data[_key(fam)] = {"t": int(time.time()), "phrases": found}
        FILE.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return found


def get(fam):
    with _lock:
        return (_load().get(_key(fam)) or {}).get("phrases") or []


def age_hours(fam):
    with _lock:
        t = (_load().get(_key(fam)) or {}).get("t", 0)
    return (time.time() - t) / 3600 if t else 1e9


def matching(clip, fam):
    """Trending phrases this clip is really about (in its stream title or what was said)."""
    text = " ".join([clip.get("title") or "", clip.get("quote") or "", clip.get("transcript") or ""]).lower()
    text = " " + re.sub(r"[^\w' ]+", " ", text) + " "
    return [p["phrase"] for p in get(fam) if f" {p['phrase'].lower()} " in text]


def loop(log=print):
    """Keep every loadout's trending list fresh."""
    from . import store
    from .posting import channel_game
    time.sleep(30)
    while True:
        try:
            db = store.load()
            fams = {_key(channel_game(v)) for v in (db.get("loadouts") or {}).values()} | {_key(channel_game(db["settings"]))}
            for fam in sorted(fams):
                if age_hours(fam) >= REFRESH_HOURS:
                    found = refresh(fam, log)
                    if found:
                        log(f"🔥 trending for {fam or 'gaming'}: " + ", ".join(p["phrase"] for p in found[:5]))
        except Exception as e:  # noqa: BLE001
            log(f"  trending check problem: {str(e)[:120]}")
        time.sleep(1800)
