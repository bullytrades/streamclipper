"""🎯 Viewer clips: the moments a streamer's own viewers clipped the most on Twitch / Kick.

When many people clip the same moment, it's nearly always a banger. We group the clips by the
moment they show, rank the moments by views and by how many people clipped them, and can make
our own version (our captions, layout, watermark, title) of the best one.
"""
import json
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from . import store
from .discover import _post_json
from .gameplay import TWITCH_CLIENT_ID

CACHE_SECONDS = 600
SAME_MOMENT = 75     # clips whose moments are this close (seconds) show the same thing
_cache, _lock = {}, threading.Lock()
MAKING = {}          # moment key -> "making" / "done" / "failed: …"
STATE = {"t": 0, "error": ""}  # last background refresh

# what counts as worth showing (weak moments are left out so the list is all bangers)
MIN_VIEWS = {"twitch": 300, "kick": 150, "youtube": 5000}
VIRAL_PER_HOUR = {"twitch": 1500, "kick": 600, "youtube": 20000}  # "🚀 going viral"


def viral_score(views, created, people=1, replay=None):
    """Views per hour (fresh clips that blow up beat old ones), boosted when many people clipped it."""
    age_h = max(1.0, (time.time() - created) / 3600) if created else 24.0
    score = views / age_h ** 0.75
    if people and people > 1:
        score *= 1 + 0.6 * (people - 1)
    if replay is not None:
        score *= replay
    return score, views / age_h


def _ts(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).astimezone(timezone.utc).timestamp()
    except ValueError:
        return 0.0


# ----------------------------------------------------------------------------- fetching

def twitch_clips(login, period="LAST_DAY", n=50, sort="VIEWS_DESC"):
    """Most-viewed clips of a Twitch channel. Twitch has changed this query's shape before, so try both."""
    fields = ("slug title viewCount createdAt durationSeconds videoOffsetSeconds thumbnailURL "
              "curator { login } video { id }")
    tries = [f'criteria: {{period: {period}, sort: {sort}}}', f'criteria: {{filter: {period}}}']
    last = None
    for crit in tries + [t.replace(period, "LAST_WEEK") for t in tries if period == "LAST_DAY"]:
        q = '{ user(login: %s) { clips(first: %d, %s) { edges { node { %s } } } } }' % (json.dumps(login), n, crit, fields)
        try:
            data = _post_json("https://gql.twitch.tv/gql", {"query": q}, {"Client-ID": TWITCH_CLIENT_ID})
        except Exception as e:  # noqa: BLE001
            last = e
            continue
        user = (data.get("data") or {}).get("user")
        if user is None and data.get("errors"):
            last = RuntimeError(str(data["errors"])[:150])
            continue
        out = []
        for e in (((user or {}).get("clips") or {}).get("edges") or []):
            c = e.get("node") or {}
            if not c.get("slug"):
                continue
            out.append({"platform": "twitch", "streamer": login, "id": c["slug"], "title": c.get("title") or "",
                        "views": int(c.get("viewCount") or 0), "created": _ts(c.get("createdAt")),
                        "length": float(c.get("durationSeconds") or 30),
                        "offset": c.get("videoOffsetSeconds"), "vod": (c.get("video") or {}).get("id"),
                        "thumb": c.get("thumbnailURL") or "", "by": (c.get("curator") or {}).get("login") or "",
                        "url": f"https://clips.twitch.tv/{c['slug']}"})
        if not out and "LAST_DAY" in crit:
            continue  # a quiet day: look at this week instead
        return out
    if last is None:
        return []
    raise last or RuntimeError("Twitch didn't answer")


def _find_clips(obj, out):
    """Kick changes its answers now and then: collect anything that looks like a clip."""
    if isinstance(obj, dict):
        if obj.get("id") and ("clip_url" in obj or "video_url" in obj or "view_count" in obj or "views" in obj):
            out.append(obj)
            return
        for v in obj.values():
            _find_clips(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _find_clips(v, out)


def kick_blocked_hint(err):
    e = str(err)
    if "403" in e or "Forbidden" in e or "blocked" in e.lower() or "cloudflare" in e.lower():
        try:
            import yt_dlp
            with yt_dlp.YoutubeDL({"quiet": True}) as y:
                if not y._get_available_impersonate_targets():
                    return "Kick blocked it - click ⬆ Update (it installs the part that lets StreamClipper talk to Kick), then restart"
        except Exception:  # noqa: BLE001
            pass
        return "Kick blocked the request - try again in a bit"
    return e[:100]


def kick_clips(slug, n=40):
    from .live import kick_json
    rows, last = [], None
    for url in (f"https://kick.com/api/v2/channels/{slug}/clips?cursor=0&sort=view&time=day",
                f"https://kick.com/api/v2/channels/{slug}/clips?sort=view&time=day",
                f"https://kick.com/api/v2/channels/{slug}/clips?cursor=0&sort=view&time=week"):  # quiet day: this week
        try:
            _find_clips(kick_json(url), rows)
        except Exception as e:  # noqa: BLE001
            last = e
            continue
        if rows:
            break
    if not rows and last is not None:
        raise RuntimeError(kick_blocked_hint(last))
    out = []
    for c in rows[:n]:
        if not isinstance(c, dict) or not c.get("id"):
            continue
        out.append({"platform": "kick", "streamer": slug, "id": str(c["id"]), "title": c.get("title") or "",
                    "views": int(c.get("view_count") or c.get("views") or 0), "created": _ts(c.get("created_at") or c.get("started_at")),
                    "length": float(c.get("duration") or 30),
                    "offset": None, "vod": c.get("livestream_id") or c.get("video_id"),
                    "thumb": c.get("thumbnail_url") or "", "by": ((c.get("creator") or {}).get("username") or ""),
                    "url": f"https://kick.com/{slug}/clips/{c['id']}",
                    "direct": c.get("video_url") or c.get("clip_url") or ""})
    return out


# ----------------------------------------------------------------------------- YouTube: "Most replayed"

def heat_peaks(heatmap, duration=0, top=2):
    """The bumps of YouTube's "Most replayed" graph: [(start, end, value)], best first.
    The first few % are skipped (everyone watches the start), and peaks must stand out."""
    pts = sorted((float(h.get("start_time", 0)), float(h.get("end_time", 0)), float(h.get("value", 0)))
                 for h in heatmap or [] if h.get("end_time"))
    if len(pts) < 10:
        return []
    duration = duration or pts[-1][1]
    vals = sorted(v for _, _, v in pts)
    median = vals[len(vals) // 2]
    out = []
    for i, (a, b, v) in enumerate(pts):
        if a < duration * 0.04 or v < max(0.35, median * 1.6):
            continue
        if (i and pts[i - 1][2] > v) or (i + 1 < len(pts) and pts[i + 1][2] >= v):
            continue  # not the top of its bump
        out.append((a, b, v))
    out.sort(key=lambda p: -p[2])
    chosen = []
    for p in out:
        if all(abs((p[0] + p[1]) / 2 - (q[0] + q[1]) / 2) > 90 for q in chosen):
            chosen.append(p)
        if len(chosen) >= top:
            break
    return chosen


def _hms(t):
    t = int(t)
    return f"{t // 3600}:{t // 60 % 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"


def youtube_moments(name, videos=3):
    """Most-replayed moments of a YouTube streamer's newest past lives / videos (no downloading)."""
    import yt_dlp
    from .fetch import base_opts, check_youtube_background, latest_videos, note_youtube_error
    out = []
    check_youtube_background()
    try:
        vids = latest_videos("youtube", name, limit=videos)
    except Exception as e:  # noqa: BLE001
        note_youtube_error(e)
        raise
    with yt_dlp.YoutubeDL(base_opts()) as ydl:
        for v in vids:
            try:
                info = ydl.extract_info(v["url"], download=False, process=False)
            except Exception as e:  # noqa: BLE001 - members-only / still live / removed: skip it
                note_youtube_error(e)
                if "bot" in str(e):
                    break
                continue
            if info.get("is_live") or info.get("live_status") == "is_live":
                continue  # no graph while it's still live
            views = int(info.get("view_count") or 0)
            created = float(info.get("release_timestamp") or info.get("timestamp") or 0)
            for a, b, val in heat_peaks(info.get("heatmap"), info.get("duration") or 0):
                vid = info.get("id") or v["id"]
                viral, per_hour = viral_score(views, created, 1, val)
                out.append({"viral": viral, "per_hour": round(per_hour),
                            "key": f"youtube:{name}:{vid}@{int(a)}", "platform": "youtube", "streamer": name,
                            "title": info.get("title") or v["title"], "views": views, "people": 0, "replay": round(val, 2),
                            "at": _hms(a), "created": created, "thumb": info.get("thumbnail") or "",
                            "url": f"https://www.youtube.com/watch?v={vid}&t={int(a)}s", "video_url": f"https://www.youtube.com/watch?v={vid}",
                            "range": [a, b], "length": min(90, b - a), "direct": "", "best_id": f"{vid}_{int(a)}",
                            "ids": [f"{vid}_{int(a)}"],
                            "heat": views * val * 0.05})  # (video views are much bigger than clip views)
    return out


def clips_for(platform, name):
    if platform == "twitch":
        return twitch_clips(name)
    if platform == "kick":
        return kick_clips(name)
    return []


# ----------------------------------------------------------------------------- grouping

def moments(clips, max_age_hours=8 * 24):
    """Group clips of the same moment. A moment = the clips of one stream within SAME_MOMENT seconds
    (by where they are in the stream, else by when they were made)."""
    old = time.time() - max_age_hours * 3600
    clips = [c for c in clips if c["created"] >= old or not c["created"]]
    groups = []
    for c in sorted(clips, key=lambda c: (str(c["vod"]), c["offset"] if c["offset"] is not None else c["created"])):
        where = c["offset"] if c["offset"] is not None else c["created"]
        g = groups[-1] if groups else None
        if g and g["vod"] == c["vod"] and (c["offset"] is None) == (g["by_offset"] is None) \
                and abs(where - g["last"]) <= SAME_MOMENT:
            g["clips"].append(c)
            g["last"] = where
        else:
            groups.append({"vod": c["vod"], "by_offset": c["offset"], "last": where, "clips": [c]})
    out = []
    for g in groups:
        best = max(g["clips"], key=lambda c: c["views"])
        views = sum(c["views"] for c in g["clips"])
        people = len({c["by"] or c["id"] for c in g["clips"]})
        created = max(c["created"] for c in g["clips"])
        viral, per_hour = viral_score(views, created, people)
        out.append({"viral": viral, "per_hour": round(per_hour),
                    "key": f"{best['platform']}:{best['streamer']}:{best['id']}", "platform": best["platform"],
                    "streamer": best["streamer"], "title": best["title"], "views": views, "people": people,
                    "created": max(c["created"] for c in g["clips"]), "thumb": best["thumb"], "url": best["url"],
                    "length": best["length"], "direct": best.get("direct", ""), "best_id": best["id"],
                    "ids": [c["id"] for c in g["clips"]],
                    # many people clipping the same thing counts more than raw views
                    "heat": views * (1 + 0.6 * (people - 1))})
    return sorted(out, key=lambda m: -m["heat"])


def hot(streamers, refresh=False, log=print):
    """[(platform, name)] -> {'moments': [...], 'errors': [...]} (cached 10 min per streamer)."""
    from concurrent.futures import ThreadPoolExecutor
    found, errors, todo = [], [], []
    for platform, name in streamers:
        if platform not in ("twitch", "kick", "youtube"):
            continue
        key = f"{platform}/{name.lower()}"
        with _lock:
            hit = _cache.get(key)
        keep = CACHE_SECONDS * (12 if platform == "youtube" else 1)  # the replay graph changes slowly: 2 hours
        if hit and not refresh and time.time() - hit[0] < keep:
            found += hit[1]
        else:
            todo.append((platform, name, key))

    def look(job):
        platform, name, key = job
        try:
            ms = youtube_moments(name) if platform == "youtube" else moments(clips_for(platform, name))
        except Exception as e:  # noqa: BLE001
            return key, None, str(e)[:100]
        return key, ms, ""
    with ThreadPoolExecutor(max_workers=6) as pool:  # several streamers at once: the list opens faster
        for key, ms, err in pool.map(look, todo):
            if ms is None:
                errors.append(f"{key}: {err}")
                continue
            with _lock:
                _cache[key] = (time.time(), ms)
            found += ms
    made = {c.get("viewer_clip") for c in store.load()["clips"] if c.get("viewer_clip")}
    good = []
    for m in found:
        p = m["platform"]
        if m["views"] < MIN_VIEWS.get(p, 0) and m.get("people", 0) < 3:
            continue  # not enough people cared
        if p == "youtube" and m.get("replay", 1) < 0.45:
            continue
        m["made"] = any(i in made for i in m["ids"]) or m["key"] in made
        m["state"] = MAKING.get(m["key"], "done" if m["made"] else "")
        m["going_viral"] = m.get("per_hour", 0) >= VIRAL_PER_HOUR.get(p, 10 ** 9)
        good.append(m)
    # best first per platform, then take turns so "All" shows every platform; ones you made go last
    by_p = {}
    for m in sorted(good, key=lambda m: -m.get("viral", m["heat"])):
        by_p.setdefault(m["platform"], []).append(m)
    mixed, lists = [], list(by_p.values())
    while any(lists):
        for lst in lists:
            if lst:
                mixed.append(lst.pop(0))
    mixed.sort(key=lambda m: m["made"])  # (stable: keeps the order otherwise)
    return {"moments": mixed, "errors": errors}


def recent_count(platform, name, minutes=10):
    """How many clips viewers made in the last few minutes - a burst means something just happened."""
    if platform == "twitch":
        clips = twitch_clips(name, period="LAST_DAY", n=50, sort="CREATED_AT_DESC")
    elif platform == "kick":
        clips = kick_clips(name)
    else:
        return 0
    since = time.time() - minutes * 60
    return len({c["id"] for c in clips if c["created"] >= since})


# ----------------------------------------------------------------------------- making our version

DEAD = -70  # dB: real silence (Twitch / YouTube muted it for copyrighted music) - not just a quiet bit


def sound_range(loud, start, end, min_len=8):
    """Trim muted seconds off the start and end of [start, end). Returns (start, end, muted_inside)."""
    import numpy as np
    loud = np.asarray(loud)
    a, b = int(start), int(min(end, len(loud)))
    s, e = a, b
    while s < e and loud[s] <= DEAD:
        s += 1
    while e > s and loud[e - 1] <= DEAD:
        e -= 1
    if e - s < min_len:  # nearly all of it is muted: keep it as it was (and say so)
        return start, end, True
    inside = bool(np.any(_runs(loud[s:e] <= DEAD, 2)))
    return s, e, inside


def _runs(mask, n):
    """True where a run of at least n True values starts."""
    import numpy as np
    out = np.zeros(len(mask), bool)
    run = 0
    for i, m in enumerate(mask):
        run = run + 1 if m else 0
        if run == n:
            out[i - n + 1] = True
    return out


def _muted_note(cut_s, inside, log, who):
    if cut_s:
        log(f"  🔇 cut {cut_s}s where the sound was muted (Twitch / YouTube mutes copyrighted music)")
    if inside:
        log(f"  ⚠️ [{who}] part of this clip has no sound - the platform muted it (copyrighted music)")


def make(moment, log=print):
    """Download the most-viewed clip of the moment and make our own clip of it."""
    from . import cut, detect, fetch
    from .editor import duration
    import numpy as np
    key = moment["key"]
    MAKING[key] = "making"
    db = store.load()
    s = db["settings"]
    who = f"{moment['platform']}/{moment['streamer']}"
    log(f"🎯 making your clip of {who}'s hot moment: \"{moment['title'][:60]}\" ({moment['views']:,} views)")
    video = None
    try:
        if moment["platform"] == "youtube":
            return _make_youtube(moment, s, who, log)
        try:
            video, _, info = fetch.download(moment["url"], log=log)
        except Exception:  # noqa: BLE001 - Kick: the clip file is linked directly
            if not moment.get("direct"):
                raise
            video = _direct(moment["direct"], log)
        length = max(1.0, float(duration(video) or moment["length"]))
        a_len = stream_lengths(video)[1]
        if 1.0 < a_len < length - 1.5:
            log(f"  the clip's sound stops at {a_len:.0f}s of {length:.0f}s - cutting it there")
            length = a_len
        loud, _ = detect.audio_features(video)
        a, b, inside = sound_range(loud, 0, length) if len(loud) else (0, length, False)
        b = min(length, b) if b < len(loud) else length
        _muted_note(int(round(a + (length - b))), inside, log, who)
        peak = (a + int(np.argmax(loud[int(a):int(b)]))) if len(loud) and b > a else int(length / 2)
        name = re.sub(r"[^\w-]+", "_", f"{moment['streamer']}_viewerclip_{moment['best_id']}")[:80]
        plain = cut.cut(video, a, b, name)
        files, extra = cut.finish(plain, peak - a, s, log=log)
        if inside:
            extra["muted_part"] = True
        length = b - a
        clip = {**extra, "streamer": who, "title": moment["title"] or f"{moment['streamer']} clip",
                "source": moment["url"], "files": files, "created": int(time.time()), "start": 0,
                "end": int(round(length)), "peak": peak, "score": round(min(10.0, 3 + moment["people"] + moment["views"] / 5000), 2),
                "reason": f"viewers clipped it ({moment['people']} people, {moment['views']:,} views)",
                "viewer_clip": moment["best_id"]}
        store.add_clips([clip])
        MAKING[key] = "done"
        log(f"✅ 🎯 clip ready: {who} - \"{moment['title'][:60]}\"")
        return clip
    except Exception as e:  # noqa: BLE001
        MAKING[key] = f"failed: {str(e)[:120]}"
        log(f"❌ 🎯 couldn't make the clip of {who}: {str(e)[:200]}")
        return None
    finally:
        if video:
            Path(video).unlink(missing_ok=True)


def _make_youtube(moment, s, who, log):
    """Download just the most-replayed part (not the whole stream), then cut the best bit of it."""
    import numpy as np
    import yt_dlp
    from yt_dlp.utils import download_range_func
    from . import cut, detect
    from .fetch import DOWNLOAD_DIR, base_opts
    a, b = moment["range"]
    mid = (a + b) / 2
    lo, hi = max(0, min(a, mid - 45) - 10), max(b, mid + 45) + 10
    hi = min(hi, lo + 150)  # a wide bump (long stream): at most 2.5 minutes
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    tmpl = str(DOWNLOAD_DIR / f"ytpart_{moment['best_id']}.%(ext)s")
    opts = base_opts(outtmpl=tmpl, format="bv*[height<=1080]+ba/b[height<=1080]/b", merge_output_format="mp4",
                     download_ranges=download_range_func(None, [(lo, hi)]), force_keyframes_at_cuts=True,
                     # YouTube drops long connections: without this the sound could just stop part-way
                     external_downloader_args={"ffmpeg_i": ["-reconnect", "1", "-reconnect_streamed", "1",
                                                            "-reconnect_on_network_error", "1", "-reconnect_delay_max", "10"]})
    video, best = None, -1.0
    for attempt in range(3):  # check the sound came down whole; if not, try again
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(moment["video_url"], download=True)
            got = Path(ydl.prepare_filename(info)).with_suffix(".mp4")
            if not got.exists():
                got = Path(ydl.prepare_filename(info))
        v_len, a_len = stream_lengths(got)
        if a_len >= v_len - 1.5:
            if video and video != got:
                video.unlink(missing_ok=True)
            video = got
            break
        log(f"  the sound came down cut short ({a_len:.0f}s of {v_len:.0f}s) - downloading that part again…")
        if a_len > best:  # keep the best try
            keep = got.with_name(got.stem + f"_try{attempt}.mp4")
            got.replace(keep)
            if video:
                video.unlink(missing_ok=True)
            video, best = keep, a_len
        else:
            got.unlink(missing_ok=True)
    try:
        from .editor import duration
        length = float(duration(video) or (hi - lo))
        length = min(length, stream_lengths(video)[1] or length)  # never longer than the sound
        loud, _ = detect.audio_features(video)
        # the loudest moment of the most-replayed part, with the loadout's before / after
        peak = int(np.argmax(loud)) if len(loud) else int(length / 2)
        before, after = int(s.get("clip_before", 20)), int(s.get("clip_after", 10))
        start, end = max(0, peak - before), min(length, peak + after)
        if end - start < before + after:  # near an edge: slide the window instead of losing length
            start, end = max(0, min(start, end - before - after)), min(length, max(end, start + before + after))
        start, end2, inside = sound_range(loud, start, end) if len(loud) else (start, end, False)
        end = min(end, end2) if end2 < len(loud) else end
        _muted_note(0, inside, log, who)
        name = re.sub(r"[^\w-]+", "_", f"{moment['streamer']}_replayed_{moment['best_id']}")[:80]
        plain = cut.cut(video, start, end, name)
        files, extra = cut.finish(plain, peak - start, s, log=log)
    finally:
        video.unlink(missing_ok=True)
    clip = {**extra, "streamer": who, "title": moment["title"], "source": moment["url"], "files": files,
            "created": int(time.time()), "start": int(lo + start), "end": int(lo + end), "peak": int(lo + peak),
            "score": round(min(10.0, 3 + 6 * moment.get("replay", 0.5)), 2),
            "reason": f"most replayed part of the video ({moment['views']:,} views)", "viewer_clip": moment["best_id"]}
    store.add_clips([clip])
    MAKING[moment["key"]] = "done"
    log(f"✅ 🎯 clip ready: {who} - \"{moment['title'][:60]}\" (most replayed part)")
    return clip


def stream_lengths(path):
    """(video seconds, sound seconds) of a file - from the last packets, so a cut-short track shows."""
    import subprocess

    def last(kind):
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", kind, "-show_entries", "packet=pts_time",
                            "-of", "csv=p=0", str(path)], capture_output=True, text=True)
        times = [float(x) for x in r.stdout.split() if x.replace(".", "", 1).replace("-", "", 1).isdigit()]
        return max(times) if times else 0.0
    return last("v:0"), last("a:0")


def _direct(url, log):
    import subprocess
    from .cut import CLIPS_DIR
    out = CLIPS_DIR / f".viewerclip_{int(time.time())}.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", url, "-c", "copy", str(out)], check=True, capture_output=True)
    return out


def make_async(moment, log=print):
    if MAKING.get(moment["key"]) == "making":
        return False
    threading.Thread(target=make, args=(moment, log), daemon=True).start()
    return True
