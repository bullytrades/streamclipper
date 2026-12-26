"""Shared clip list for a team (you + your partner) through a cloud folder both PCs sync
(OneDrive, Google Drive, Dropbox...). No server needed: each PC

  * copies the clips it makes into  <team folder>/StreamClipper team/clips/   (video + a small .json)
  * writes what happened to clips here (👍/👎, posted where & by whom, deleted) to  state/<name>.json
  * picks up the other PC's clips and changes from the same folder.

Files are written under a temporary name and then renamed, and a clip is only picked up once its video
has fully arrived, so half-synced files are never used.
"""
import json
import shutil
import threading
import time
from pathlib import Path

from . import store
from .cut import CLIPS_DIR

SYNC_SECONDS = 45
_last = {"t": 0, "status": "", "members": [], "shared": 0, "error": ""}
_lock = threading.Lock()


def root(settings):
    folder = (settings.get("team_folder") or "").strip()
    if not folder:
        return None
    return Path(folder).expanduser() / "StreamClipper team"


def _safe(name):
    return "".join(ch for ch in (name or "me") if ch.isalnum() or ch in " _-").strip()[:40] or "me"


def _write_json(path, data):
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def _read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _copy(src, dst):
    tmp = dst.with_name(f".{dst.name}.part")
    shutil.copyfile(src, tmp)
    tmp.replace(dst)


# fields that are this PC's own business, not shared
_LOCAL = {"shared", "team_version", "folder"}


def _to_export(db):
    """Clips made here (new or edited) that the team folder doesn't have yet. Only recent ones, so
    turning the team on doesn't copy gigabytes of old clips."""
    since = db.setdefault("team_since", int(time.time())) - 3 * 86400
    out = []
    for c in db["clips"]:
        if c.get("team_from") or c.get("shared") or not c.get("files"):
            continue
        if not c.get("send_now") and (c.get("long") or c.get("created", 0) < since):  # (a clip sent in chat always goes)
            continue
        files = [f for f in c["files"] if (CLIPS_DIR / f).exists()]
        if files:
            out.append(({k: v for k, v in c.items() if k not in _LOCAL}, files))
    return out


def _export(todo, team, me):
    """Copy the videos, then write the .json last (so the other PC never sees a clip without its video)."""
    clips_dir, versions = team / "clips", {}
    for meta, files in todo:
        for f in files:
            if not (clips_dir / f).exists() or (clips_dir / f).stat().st_size != (CLIPS_DIR / f).stat().st_size:
                _copy(CLIPS_DIR / f, clips_dir / f)
        meta.update(owner=me, version=int(time.time()), sizes={f: (CLIPS_DIR / f).stat().st_size for f in files},
                    files=files)
        old = _read_json(clips_dir / f"{meta['uid']}.json") or {}
        _write_json(clips_dir / f"{meta['uid']}.json", meta)
        for f in set(old.get("files") or []) - set(files):  # an edited clip: the old video isn't needed
            (clips_dir / f).unlink(missing_ok=True)
        versions[meta["uid"]] = meta["version"]
    return versions


def _my_state(db):
    clips = {}
    for c in db["clips"]:
        if c.get("uid"):
            clips[c["uid"]] = {"rating": c.get("rating", 0), "rating_t": c.get("rating_t", 0),
                               "posted_by": c.get("posted_by") or {}, "posted": c.get("posted") or []}
    return {"clips": clips, "deleted": db.get("team_deleted", {}), "t": int(time.time())}


def _same_moment(a, b):
    if a.get("streamer") != b.get("streamer"):
        return False
    if a.get("wall_peak") and b.get("wall_peak"):
        return abs(a["wall_peak"] - b["wall_peak"]) <= 25
    if a.get("source") and a.get("source") == b.get("source") and not a.get("live"):
        return a.get("start", 0) < b.get("end", 0) and b.get("start", 0) < a.get("end", 0)
    return False


_sync_lock = threading.Lock()


def sync_once(log=print):
    with _sync_lock:  # the background loop and "send now" never run at the same time
        _sync(log)


def _sync(log=print):
    db = store.load()
    s = db["settings"]
    team = root(s)
    if team is None:
        return
    if not team.parent.exists():
        raise OSError(f"team folder not found: {team.parent}")
    from .web import my_name
    me = _safe(my_name(db))
    (team / "clips").mkdir(parents=True, exist_ok=True)
    (team / "state").mkdir(parents=True, exist_ok=True)

    # 1) share clips made here (copying videos happens outside the lock - it can take a while)
    with store._lock:
        db = store.load()
        todo = _to_export(db)
        store.save(db)  # (remembers when the team was turned on)
    versions = _export(todo, team, me)
    shared = len(versions)
    if versions:
        with store._lock:
            db = store.load()
            for c in db["clips"]:
                if c.get("uid") in versions:
                    c["shared"], c["team_version"] = True, versions[c["uid"]]
            store.save(db)

    # 2) what the others did
    others = {}
    for f in (team / "state").glob("*.json"):
        if f.stem != me:
            st = _read_json(f)
            if st:
                others[f.stem] = st
    gone = {}
    for st in others.values():
        gone.update(st.get("deleted") or {})

    # 3) clips from the others (only once their video has fully synced)
    new, to_copy, stale = [], [], []
    with store._lock:
        db = store.load()
        local = {c.get("uid"): c for c in db["clips"]}
        for meta_file in (team / "clips").glob("*.json"):
            meta = _read_json(meta_file)
            if not meta or meta.get("owner") == me or meta["uid"] in gone or meta["uid"] in db["team_deleted"]:
                continue
            have = local.get(meta["uid"])
            if have and have.get("team_version", 0) >= meta.get("version", 0):
                continue
            sizes = meta.get("sizes") or {}
            ready = all((team / "clips" / f).exists() and (team / "clips" / f).stat().st_size == sizes.get(f, -1)
                        for f in meta.get("files", []))
            if not ready:
                continue  # still syncing - next time
            to_copy.append(meta)
    for meta in to_copy:  # copy the videos in without holding the lock
        for f in meta["files"]:
            if not (CLIPS_DIR / f).exists() or (CLIPS_DIR / f).stat().st_size != meta["sizes"][f]:
                CLIPS_DIR.mkdir(parents=True, exist_ok=True)
                _copy(team / "clips" / f, CLIPS_DIR / f)

    with store._lock:
        db = store.load()
        local = {c.get("uid"): c for c in db["clips"]}
        for meta in to_copy:
            clip = {k: v for k, v in meta.items() if k not in ("owner", "version", "sizes")}
            clip.update(team_from=meta["owner"], team_version=meta["version"], shared=True)
            old = local.get(meta["uid"])
            if old:  # an edited clip: new files, keep what was decided here
                for k in ("rating", "rating_t", "posted", "posted_by", "folder"):
                    if k in old:
                        clip[k] = old[k]
                db["clips"][db["clips"].index(old)] = clip
                stale.extend(set(old.get("files") or []) - set(clip["files"]))
            else:
                dup = next((c for c in db["clips"] if c is not clip and not c.get("team_from") and _same_moment(c, clip)), None)
                if dup:
                    clip["dup_of"] = dup["uid"]
                    dup["dup_of"] = clip["uid"]
                db["clips"].append(clip)
                new.append(clip)

        # 4) merge 👍/👎 and posts made on the other PCs; delete what they deleted
        changed = 0
        for st in others.values():
            for uid, o in (st.get("clips") or {}).items():
                c = local.get(uid)
                if not c:
                    continue
                if o.get("rating_t", 0) > c.get("rating_t", 0):
                    c["rating"], c["rating_t"] = o.get("rating", 0), o["rating_t"]
                    changed += 1
                for where, info in (o.get("posted_by") or {}).items():
                    if where not in (c.get("posted_by") or {}):
                        c.setdefault("posted_by", {})[where] = info
                        c["posted"] = sorted(set(c.get("posted") or []) | {where})
                        changed += 1
        uids = {c.get("uid") for c in db["clips"]}
        for c in db["clips"]:  # its twin was deleted: no longer a double
            if c.get("dup_of") and (c["dup_of"] not in uids or c["dup_of"] in gone):
                c.pop("dup_of")
        removed = [c for c in db["clips"] if c.get("uid") in gone]
        for c in removed:
            db["clips"].remove(c)
            db["team_deleted"][c["uid"]] = gone[c["uid"]]
        store.save(db)
        _write_json(team / "state" / f"{me}.json", _my_state(db))
    from .web import _remove_file
    for f in stale + [f for c in removed for f in c.get("files") or []]:
        _remove_file(CLIPS_DIR / f)

    with _lock:
        _last.update(t=int(time.time()), members=sorted(others), error="",
                     shared=sum(1 for c in db["clips"] if c.get("shared")))
    if shared:
        log(f"👥 shared {shared} clip(s) with your team")
    if new:
        log(f"👥 got {len(new)} clip(s) from {', '.join(sorted({c['team_from'] for c in new}))}")
    if removed:
        log(f"👥 {len(removed)} clip(s) were deleted on the other PC - removed here too")


def forget(clip, settings):
    """A clip deleted here: take it out of the team folder (the others delete it when they see the state)."""
    team = root(settings)
    if team is None or not clip.get("uid"):
        return
    try:
        meta = team / "clips" / f"{clip['uid']}.json"
        meta.unlink(missing_ok=True)
        for f in clip.get("files") or []:
            (team / "clips" / f).unlink(missing_ok=True)
    except OSError:
        pass


# ----------------------------------------------------------------------------- chat

def _chat_dir(settings):
    team = root(settings)
    if team is None:
        return None
    d = team / "chat"
    d.mkdir(parents=True, exist_ok=True)
    return d


def send(settings, me, text="", clip_uid=None):
    """Drop a message in the team folder (one small file per message: two PCs never write the same file)."""
    import uuid
    d = _chat_dir(settings)
    if d is None:
        raise ValueError("Set up the team folder first (Settings → 👥 Team)")
    msg = {"id": uuid.uuid4().hex[:12], "from": _safe(me), "text": (text or "").strip()[:1000],
           "clip": clip_uid, "t": time.time()}
    _write_json(d / f"{int(msg['t'] * 1000)}_{msg['from']}_{msg['id']}.json", msg)
    return msg


def messages(settings, limit=200):
    d = _chat_dir(settings)
    if d is None:
        return []
    files = sorted((f for f in d.glob("*.json") if not f.name.startswith(".")), key=lambda f: f.name)[-limit:]
    out = []
    for f in files:
        m = _read_json(f)
        if m and m.get("id"):
            out.append(m)
    return sorted(out, key=lambda m: m.get("t", 0))


def unread(settings, me, read_t):
    d = _chat_dir(settings) if root(settings) and root(settings).parent.exists() else None
    if d is None:
        return 0
    me = _safe(me)
    n = 0
    for f in d.glob("*.json"):
        try:
            t, who = f.name.split("_", 2)[:2]
            if who != me and int(t) / 1000 > read_t:
                n += 1
        except ValueError:
            continue
    return n


def status():
    with _lock:
        return dict(_last)


def loop(log=print):
    while True:
        try:
            sync_once(log)
        except Exception as e:  # noqa: BLE001 - try again next round
            with _lock:
                if _last.get("error") != str(e)[:200]:
                    log(f"👥 team sync problem: {str(e)[:200]}")
                _last["error"] = str(e)[:200]
        time.sleep(SYNC_SECONDS)
