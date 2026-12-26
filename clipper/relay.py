"""The mailbox on the StreamClipper website (Render): the two PC apps leave messages and clips here
for each other, so the team chat needs no OneDrive / Google Drive or anything else.

It only holds what hasn't been picked up yet - each PC keeps its own chat history - so the
website restarting (Render does that) can only lose a message that was still waiting.
"""
import hmac
import json
import re
import shutil
import threading
import time
import uuid

from .store import DATA_DIR

BOX = DATA_DIR / "relay"
KEEP_DAYS = 7
_lock = threading.Lock()


def _safe(s, n=40):
    return re.sub(r"[^\w .-]", "", str(s or ""))[:n].strip() or "someone"


def allowed(password, given):
    return bool(password) and hmac.compare_digest((given or "").encode(), password.encode())


def _load():
    try:
        return json.loads((BOX / "box.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _save(box):
    BOX.mkdir(parents=True, exist_ok=True)
    tmp = BOX / "box.json.tmp"
    tmp.write_text(json.dumps(box), encoding="utf-8")
    tmp.replace(BOX / "box.json")


def _clean(box):
    old = time.time() - KEEP_DAYS * 86400
    keep = []
    for m in box:
        if m.get("t", 0) < old:
            shutil.rmtree(BOX / "files" / m["id"], ignore_errors=True)
        else:
            keep.append(m)
    return keep


def put(sender, text, clip, uploads, msg_id=None):
    """uploads: list of (filename, file-like with .save(path))."""
    mid = re.sub(r"\W", "", msg_id or "")[:32] or uuid.uuid4().hex[:12]
    names = []
    if uploads:
        d = BOX / "files" / mid
        d.mkdir(parents=True, exist_ok=True)
        for name, f in uploads:
            name = re.sub(r"[^\w.-]", "_", name)[:120]
            f.save(d / name)
            names.append(name)
    msg = {"id": mid, "from": _safe(sender), "text": (text or "")[:1000], "t": time.time(),
           "clip": clip if isinstance(clip, dict) else None, "files": names, "got": []}
    with _lock:
        box = [m for m in _clean(_load()) if m["id"] != mid]  # (a retried send replaces itself)
        box.append(msg)
        _save(box)
    return msg


def inbox(me):
    me = _safe(me)
    with _lock:
        box = _load()
    return [{k: v for k, v in m.items() if k != "got"} for m in box
            if m["from"] != me and me not in m.get("got", [])]


def file_path(mid, name):
    p = BOX / "files" / re.sub(r"\W", "", mid) / re.sub(r"[^\w.-]", "_", name)
    return p if p.is_file() else None


def ack(me, mid):
    """`me` has this message now: its video files aren't needed here any more."""
    me = _safe(me)
    with _lock:
        box = _load()
        for m in box:
            if m["id"] == mid and me not in m["got"]:
                m["got"].append(me)
                shutil.rmtree(BOX / "files" / m["id"], ignore_errors=True)
                m["files"] = []
        _save(box)
