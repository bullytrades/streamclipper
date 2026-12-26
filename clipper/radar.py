"""🚨 "Something big is happening" alarm.

Every few minutes: look at the popular live streamers for the loadout's game (the same lists as
🔥 Find popular streamers) and raise the alarm when one of them suddenly
  • gets a lot more viewers (a raid, drama, something crazy going around), or
  • gets a burst of viewer clips (lots of people clipping = something just happened).
Then optionally record that streamer for a while (auto-stops), and their viewer clips show in 🎯.

Light on the PC: a handful of small web requests every 5 minutes; nothing is recorded unless
the alarm goes off, at most `radar_max` recordings at once, each for `radar_minutes`.
"""
import threading
import time
from collections import defaultdict, deque

from . import store

CHECK_SECONDS = 300
HISTORY_SECONDS = 25 * 60
COOLDOWN = 60 * 60          # one alarm per streamer per hour
CLIP_CHECK_TOP = 8          # clip bursts: only the biggest few streamers per platform

_hist = defaultdict(deque)  # (platform, name) -> deque[(t, viewers)]
_last_alarm = {}
ALERTS = deque(maxlen=20)   # newest last: {"t", "platform", "name", "display", "why", "viewers", "recording"}
STATE = {"t": 0, "error": "", "watching": 0}
_lock = threading.Lock()


def spike(history, now_viewers, now=None):
    """(True, why) when viewers jumped: +25% and +1,500 over the lowest of the last ~20 minutes."""
    now = now or time.time()
    past = [v for t, v in history if now - t <= 20 * 60 and now - t >= 4 * 60]
    if not past:
        return False, ""
    low = min(past)
    gain = now_viewers - low
    if low > 0 and gain >= 1500 and now_viewers >= low * 1.25:
        return True, f"viewers jumped {low:,} → {now_viewers:,} (+{round(100 * gain / low)}%)"
    return False, ""


def check_once(log=print):
    from . import discover, viewerclips
    from .live import manager
    from .posting import channel_game
    from .presence import notify, window_open
    db = store.load()
    s = db["settings"]
    if not s.get("radar", True):
        return []
    fam = channel_game(s)
    try:
        data = discover.popular(fam, refresh=True, english=True)
    except Exception as e:  # noqa: BLE001
        STATE.update(t=time.time(), error=str(e)[:150])
        return []
    now = time.time()
    rows = [r for p in ("twitch", "kick", "youtube") for r in (data.get(p) or {}).get("live", [])]
    STATE.update(t=now, error="" if rows else "couldn't get the live lists", watching=len(rows))
    fired = []
    mine = {(x["platform"], x["name"].lower()) for x in db["streamers"]}
    for platform in ("twitch", "kick", "youtube"):
        for i, r in enumerate((data.get(platform) or {}).get("live", [])):
            key = (platform, r["name"].lower())
            h = _hist[key]
            while h and now - h[0][0] > HISTORY_SECONDS:
                h.popleft()
            hit, why = spike(h, r["viewers"], now)
            h.append((now, r["viewers"]))
            if not hit and i < CLIP_CHECK_TOP and platform in ("twitch", "kick"):
                try:
                    n = viewerclips.recent_count(platform, r["name"], minutes=10)
                except Exception:  # noqa: BLE001
                    n = 0
                if n >= int(s.get("radar_clips", 4)):
                    hit, why = True, f"{n} viewer clips in the last 10 minutes"
            if not hit or now - _last_alarm.get(key, 0) < COOLDOWN:
                continue
            _last_alarm[key] = now
            alert = {"t": now, "platform": platform, "name": r["name"], "display": r.get("display") or r["name"],
                     "why": why, "viewers": r["viewers"], "title": r.get("title", ""), "recording": ""}
            if key in mine:
                alert["recording"] = "already in your list" + (" - recording" if manager.running else "")
            elif not window_open():  # window closed: just tell them, don't record anything
                notify(f"🚨 Something big on {alert['display']}", f"{why} - open StreamClipper to record it")
                alert["recording"] = "not recording - StreamClipper's window was closed"
            elif s.get("radar_record", True):
                res = manager.boost(platform, r["name"], float(s.get("radar_minutes", 20)), log=log,
                                    limit=int(s.get("radar_max", 1)))
                alert["recording"] = {"started": f"recording for {int(float(s.get('radar_minutes', 20)))} min",
                                      "busy": "not recording - already recording another alarm",
                                      "already": "already recording"}.get(res, "")
            with _lock:
                ALERTS.append(alert)
            fired.append(alert)
            log(f"🚨 Something big on {platform}/{r['name']}: {why} - {alert['recording'] or 'tap 🚨 to record it'}")
    return fired


def alerts(since=0):
    with _lock:
        return [a for a in ALERTS if a["t"] > since]


def loop(log=print):
    time.sleep(45)  # let StreamClipper start up first
    while True:
        try:
            check_once(log)
        except Exception as e:  # noqa: BLE001
            STATE["error"] = str(e)[:150]
        time.sleep(CHECK_SECONDS)
