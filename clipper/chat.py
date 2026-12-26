"""Team chat on the PC app: messages and clips go through the StreamClipper website's mailbox
(see relay.py). Each PC keeps its own history in the clip list's database (db["chat"])."""
import json
import threading
import time
import uuid

from . import store
from .cut import CLIPS_DIR

DEFAULT_SITE = "https://streamclipper-9hzd.onrender.com"
CLIP_KEYS = ("streamer", "start", "end", "score", "reason", "title", "quote", "transcript", "source",
             "game", "action", "wall_peak", "uid", "url", "created", "lang")
_poll_lock = threading.Lock()
STATE = {"ok": None, "error": "", "t": 0}


def site(settings):
    return (settings.get("team_site") or DEFAULT_SITE).strip().rstrip("/")


def ready(settings):
    return bool((settings.get("team_password") or "").strip() and (settings.get("my_name") or "").strip())


def _headers(settings):
    return {"X-Team-Password": (settings.get("team_password") or "").strip()}


def _http():
    import requests
    return requests


def _err(r):
    if r.status_code == 401:
        return "Wrong website password (Settings → 👥 Team)"
    try:
        return r.json().get("error") or f"website said {r.status_code}"
    except ValueError:
        return f"website said {r.status_code}"


def _set_state(ok, error=""):
    STATE.update(ok=ok, error=error, t=time.time())


def send(text, file=None, log=print):
    """Add the message to my history now; upload it in the background (the website may need a
    minute to wake up)."""
    with store._lock:
        db = store.load()
        s = db["settings"]
        if not ready(s):
            raise ValueError("Set Your name and the website password first (Settings → 👥 Team)")
        clip = None
        if file:
            clip = next((c for c in db["clips"] if file in (c.get("files") or [])), None)
            if not clip:
                raise ValueError("That clip is gone")
        msg = {"id": uuid.uuid4().hex[:12], "from": s["my_name"].strip(), "me": True, "text": (text or "").strip()[:1000],
               "t": time.time(), "clip_uid": clip.get("uid") if clip else None, "status": "sending"}
        db.setdefault("chat", []).append(msg)
        store.save(db)
    threading.Thread(target=_upload, args=(msg["id"], clip, log), daemon=True).start()
    return msg


def _upload(mid, clip, log):
    db = store.load()
    s = db["settings"]
    msg = next(m for m in db["chat"] if m["id"] == mid)
    meta = {k: clip[k] for k in CLIP_KEYS if clip and k in clip} if clip else None
    if clip:
        meta["posted_title"] = clip.get("title", "")
    ok, error = False, ""
    for attempt in range(4):
        opened = []
        try:
            files = []
            for name in (clip or {}).get("files") or []:
                p = CLIPS_DIR / name
                if p.exists():
                    f = open(p, "rb")
                    opened.append(f)
                    files.append(("video", (name, f, "video/mp4")))
            r = _http().post(site(s) + "/relay/send", headers=_headers(s), timeout=600, files=files or None,
                             data={"id": mid, "from": msg["from"], "text": msg["text"], "clip": json.dumps(meta) if meta else ""})
            if r.ok:
                ok = True
                break
            error = _err(r)
            if r.status_code in (401, 413):
                break
        except Exception as e:  # noqa: BLE001  (website asleep / no internet - try again)
            error = "can't reach the StreamClipper website - " + str(e)[:120]
        finally:
            for f in opened:
                f.close()
        time.sleep(10 * (attempt + 1))
    _set_state(ok, "" if ok else error)
    with store._lock:
        d = store.load()
        for m in d.get("chat", []):
            if m["id"] == mid:
                m["status"] = "sent" if ok else "failed"
                m["error"] = "" if ok else error
        store.save(d)
    if not ok:
        log(f"💬 couldn't send the chat message: {error}")


def retry(mid, log=print):
    with store._lock:
        db = store.load()
        msg = next((m for m in db.get("chat", []) if m["id"] == mid and m.get("me")), None)
        if not msg:
            return False
        msg["status"] = "sending"
        clip = next((c for c in db["clips"] if msg.get("clip_uid") and c.get("uid") == msg["clip_uid"]), None)
        store.save(db)
    threading.Thread(target=_upload, args=(mid, clip, log), daemon=True).start()
    return True


def poll(log=print):
    """Pick up new messages; download any clips into the clip list."""
    if not _poll_lock.acquire(blocking=False):
        return 0
    try:
        s = store.load()["settings"]
        if not ready(s):
            return 0
        http = _http()
        try:
            r = http.get(site(s) + "/relay/inbox", headers=_headers(s), params={"me": s["my_name"].strip()}, timeout=90)
        except Exception as e:  # noqa: BLE001
            _set_state(False, "can't reach the StreamClipper website - " + str(e)[:120])
            return 0
        if not r.ok:
            _set_state(False, _err(r))
            return 0
        _set_state(True)
        got = 0
        for m in r.json().get("messages", []):
            with store._lock:
                have = any(x["id"] == m["id"] for x in store.load().get("chat", []))
            if not have:
                uid = _take_clip(http, s, m, log) if m.get("files") else None
                if m.get("files") and uid is None:
                    continue  # download failed - try again next time
                with store._lock:
                    db = store.load()
                    db.setdefault("chat", []).append({"id": m["id"], "from": m["from"], "text": m.get("text", ""),
                                                      "t": m.get("t", time.time()), "clip_uid": uid})
                    store.save(db)
                got += 1
                if uid:
                    log(f"💬 {m['from']} sent you a clip")
            try:
                http.post(site(s) + "/relay/ack", headers=_headers(s), data={"me": s["my_name"].strip(), "id": m["id"]}, timeout=60)
            except Exception:  # noqa: BLE001
                pass
        return got
    finally:
        _poll_lock.release()


def _take_clip(http, s, m, log):
    meta = m.get("clip") or {}
    uid = meta.get("uid") or uuid.uuid4().hex[:12]
    with store._lock:
        if any(c.get("uid") == uid for c in store.load()["clips"]):
            return uid  # we already have it (e.g. from the team folder)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    names = []
    try:
        for name in m["files"]:
            local = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in f"from_{m['from']}_{stamp}_{name}")
            with http.get(f"{site(s)}/relay/file/{m['id']}/{name}", headers=_headers(s), timeout=600, stream=True) as r:
                if not r.ok:
                    raise OSError(_err(r))
                tmp = CLIPS_DIR / ("." + local + ".part")
                CLIPS_DIR.mkdir(parents=True, exist_ok=True)
                with open(tmp, "wb") as f:
                    for chunk in r.iter_content(1 << 20):
                        f.write(chunk)
                tmp.replace(CLIPS_DIR / local)
            names.append(local)
    except Exception as e:  # noqa: BLE001
        log(f"💬 couldn't download the clip from {m['from']} yet: {str(e)[:150]}")
        for n in names:
            (CLIPS_DIR / n).unlink(missing_ok=True)
        return None
    names.sort(key=lambda n: "vertical" in n)  # the normal video first
    clip = {k: meta[k] for k in CLIP_KEYS if k in meta}
    clip.update(files=names, uid=uid, team_from=m["from"], created=int(time.time()))
    clip.setdefault("streamer", "unknown")
    clip.setdefault("start", 0)
    clip.setdefault("end", 0)
    with store._lock:
        db = store.load()
        db["clips"].insert(0, clip)
        store.save(db)
    return uid


def unread(db):
    read_t = db.get("chat_read", 0)
    return sum(1 for m in db.get("chat", []) if not m.get("me") and m.get("t", 0) > read_t)


def loop(log=print):
    """Check for new messages every 2 minutes (the chat window checks more often while it's open)."""
    while True:
        try:
            poll(log)
        except Exception as e:  # noqa: BLE001
            log(f"💬 chat problem: {str(e)[:200]}")
        time.sleep(120)
