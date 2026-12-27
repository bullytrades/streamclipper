"""Web dashboard: add streamers, start scans/clips, watch & download clips."""
import hashlib
import hmac
import json
import os
import re
import sys
import time
import threading
from collections import deque
from pathlib import Path

from flask import (Flask, jsonify, send_file, redirect, render_template, request, send_from_directory, session,
                   url_for)

from . import fetch, learn, longvideo, pipeline, posting, profiles, store
from .captions import available as captions_available
from .live import manager as live
from .cut import CLIPS_DIR

app = Flask(__name__)

# When hosted online, set APP_PASSWORD so only you can use it.
PASSWORD = os.environ.get("APP_PASSWORD", "")
HOSTED = bool(os.environ.get("HOSTED"))
app.secret_key = os.environ.get("SECRET_KEY") or hashlib.sha256(
    ("streamclipper:" + PASSWORD).encode()).hexdigest()
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                  PERMANENT_SESSION_LIFETIME=60 * 60 * 24 * 90)
OPEN_PATHS = ("/login", "/static/", "/manifest.webmanifest", "/healthz", "/relay/")  # /relay/ checks its own password


@app.before_request
def require_login():
    if not HOSTED and not request.path.startswith(("/relay/", "/healthz")):
        from . import presence
        presence.seen()  # the window is open
    if HOSTED and not PASSWORD and request.path != "/healthz":
        return ("StreamClipper is locked: set the APP_PASSWORD setting on your host "
                "(Render → your service → Environment), then reload this page."), 503
    if PASSWORD and not session.get("ok") and not request.path.startswith(OPEN_PATHS):
        return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if not PASSWORD:
        return redirect(url_for("index"))
    wrong = False
    if request.method == "POST":
        if hmac.compare_digest(request.form.get("password", "").encode(), PASSWORD.encode()):
            session.permanent = True
            session["ok"] = True
            return redirect(url_for("index"))
        wrong = True
    return render_template("login.html", wrong=wrong)


@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.get("/healthz")
def healthz():
    return "ok"
LOG = deque(maxlen=300)
JOB = {"running": False}


def _log(msg):
    LOG.append(msg)
    print(msg)


def _run(fn, *a, **kw):
    if JOB["running"]:
        return False

    def work():
        JOB["running"] = True
        try:
            fn(*a, log=_log, **kw)
        except Exception as e:
            _log(f"❌ {fetch.explain(e)}")
        finally:
            JOB["running"] = False
    threading.Thread(target=work, daemon=True).start()
    return True


@app.get("/")
def index():
    db = store.load()
    sort = request.args.get("sort", "new")
    folder = request.args.get("folder", "_none")  # opens on Unsorted: clips leave it once filed in a folder
    counts = {"_all": len(db["clips"]), "_none": sum(1 for c in db["clips"] if not c.get("folder"))}
    for f in db["folders"]:
        counts[f] = sum(1 for c in db["clips"] if c.get("folder") == f)
    if folder == "_none":
        shown = [c for c in db["clips"] if not c.get("folder")]
    elif folder in db["folders"]:
        shown = [c for c in db["clips"] if c.get("folder") == folder]
    else:
        folder, shown = "_all", db["clips"]
    all_titles = _post_titles(db["clips"], db)
    clips = sorted(shown, key=(lambda c: c.get("score", 0)) if sort == "best" else (lambda c: c["created"]),
                   reverse=True)
    return render_template("index.html", db=db, clips=clips, platforms=store.PLATFORMS, live_running=live.running, sort=sort,
                           folder=folder, folder_counts=counts,
                           long_choices=[{"file": c["files"][0], "folder": c.get("folder", ""),
                                          "len": (c.get("end", 0) or 0) - (c.get("start", 0) or 0),
                                          "title": all_titles.get(c["files"][0], c.get("title", "")).replace(" #shorts", "")}
                                         for c in sorted(db["clips"], key=lambda c: c.get("created", 0), reverse=True)
                                         if c.get("files") and not c.get("long")],
                           hosted=HOSTED, has_password=bool(PASSWORD), fresh=store.is_fresh(),
                           captions_ok=captions_available(), cookies=fetch.cookies_path(),
                           secret_cookies=fetch.cookies_path() == fetch.SECRET_COOKIES,
                           error=request.args.get("error"),
                           post_titles=all_titles,
                           main_game=posting.channel_game({**db["settings"], "main_game": ""}))


def _post_titles(clips, db):
    """Suggested title per clip - a clip that can't get one just shows its stream title."""
    out = {}
    posting.title_plan(db["clips"], db["settings"], db["streamers"])  # every clip gets its own style
    for c in clips:
        try:
            if c.get("files"):
                out[c["files"][0]] = posting.post_text(c, db["settings"], db["streamers"])["title"]
        except Exception as e:  # noqa: BLE001 - never let one clip break the whole page
            print(f"title failed for {c.get('files')}: {e}")
    return out


@app.post("/streamers")
def add():
    try:
        text, plat = request.form["streamer"], request.form.get("platform")
        store.add_streamer(text, plat, profile=profiles.lookup(text, plat))
    except ValueError as e:
        return redirect(url_for("index", error=str(e)))
    live.sync()
    return redirect(url_for("index"))


@app.get("/discover/data")
def discover_data():
    """Popular streamers for the current loadout's kind of channel (IRL, Roblox, GTA 6…)."""
    from . import discover
    from .posting import channel_game
    db = store.load()
    fam = channel_game(db["settings"]) or ""
    english = request.args.get("lang", "en") == "en"
    data = discover.popular(fam, refresh=request.args.get("refresh") == "1", english=english)
    saved = [f"{s['platform']}/{s['name'].lower()}" for s in db["streamers"]]
    return jsonify(fam=fam or "Just Chatting", loadout=db.get("loadout", ""), data=data, saved=saved, english=english)


@app.post("/discover/add")
def discover_add():
    try:
        store.add_streamer(request.form["name"], request.form["platform"],
                           profile={"found": True, "display": request.form.get("display", ""),
                                    "avatar": request.form.get("avatar", "")})
    except ValueError as e:
        return jsonify(ok=False, error=str(e))
    live.sync()
    return jsonify(ok=True)


@app.get("/chat")
def chat_list():
    """The team chat: my history + anything new from the website's mailbox."""
    from . import chat
    db = store.load()
    s = db["settings"]
    if not chat.ready(s):
        return jsonify(ready=False, messages=[])
    if time.time() - chat.STATE["t"] > 2:
        threading.Thread(target=chat.poll, kwargs={"log": _log}, daemon=True).start()
    by_uid = {c.get("uid"): c for c in db["clips"] if c.get("uid")}
    msgs = []
    for m in db.get("chat", [])[-300:]:
        m = dict(m)
        c = by_uid.get(m.get("clip_uid")) if m.get("clip_uid") else None
        if m.get("clip_uid"):
            m["clip"] = True
            m["clip_file"] = c["files"][0] if c and c.get("files") else None
            m["clip_title"] = (c or {}).get("title", "")
            m["clip_posted"] = (c or {}).get("posted") or []
        msgs.append(m)
    if msgs:
        titles = _post_titles([by_uid[m["clip_uid"]] for m in msgs if m.get("clip_file")], db)
        for m in msgs:
            if m.get("clip_file"):
                m["clip_title"] = titles.get(m["clip_file"], m["clip_title"])
    return jsonify(ready=True, messages=msgs, online=chat.STATE["ok"], error=chat.STATE["error"])


@app.post("/chat/send")
def chat_send():
    from . import chat
    text, target = request.form.get("text", ""), request.form.get("file", "")
    if not text.strip() and not target:
        return jsonify(ok=False, error="Type a message"), 400
    try:
        msg = chat.send(text, target or None, _log)
    except ValueError as e:
        return jsonify(ok=False, error=str(e)), 400
    return jsonify(ok=True, message=msg)


# ---- 🎯 viewer clips + 🚨 something-big alarm ----
def _viewer_sources(db):
    from . import discover
    from .posting import channel_game
    out = [(s["platform"], s["name"]) for s in db["streamers"] if s["platform"] in ("twitch", "kick", "youtube")]
    fam = channel_game(db["settings"]) or ""
    for p in ("kick", "twitch", "youtube"):  # the well-known names for this kind of channel - even when Kick's live list is blocked
        out += [(p, n) for n in (discover.FAMOUS.get(fam) or {}).get(p, [])]
    try:  # plus the biggest live streamers for this loadout (cached lists - no extra wait)
        data = discover.popular(fam, english=True)
        for p, n in (("twitch", 12), ("kick", 12), ("youtube", 6)):
            out += [(p, r["name"]) for r in (data.get(p) or {}).get("live", [])[:n]]
    except Exception:  # noqa: BLE001
        pass
    seen, uniq = set(), []
    for p, n in out:
        if (p, n.lower()) not in seen:
            seen.add((p, n.lower()))
            uniq.append((p, n))
    # every platform gets a fair share (YouTube is slower to look at: fewer)
    return ([x for x in uniq if x[0] == "kick"][:12] + [x for x in uniq if x[0] == "twitch"][:12]
            + [x for x in uniq if x[0] == "youtube"][:6])


@app.get("/viewerclips/data")
def viewerclips_data():
    from . import viewerclips
    db = store.load()
    only = request.args.get("streamer", "")
    sources = [tuple(only.split("/", 1))] if "/" in only else _viewer_sources(db)
    res = viewerclips.hot(sources, refresh=request.args.get("refresh") == "1", log=_log)
    from .viewerclips import STATE
    return jsonify(moments=res["moments"][:60], errors=res["errors"], checked=len(sources), updated=STATE["t"])


@app.post("/viewerclips/make")
def viewerclips_make():
    from . import viewerclips
    key = request.form.get("key", "")
    with viewerclips._lock:
        hit = next((m for _, ms in viewerclips._cache.values() for m in ms if m["key"] == key), None)
    if not hit:
        return jsonify(ok=False, error="Refresh the list and try again"), 404
    viewerclips.make_async(hit, log=_log)
    return jsonify(ok=True)


@app.post("/radar/record")
def radar_record():
    db = store.load()
    p, n = request.form.get("platform", ""), request.form.get("name", "")
    if p not in ("twitch", "kick", "youtube", "tiktok") or not n:
        return jsonify(ok=False, error="bad streamer"), 400
    if request.form.get("stop"):
        live.end_boost(p, n)
        return jsonify(ok=True, result="stopping")
    res = live.boost(p, n, float(db["settings"].get("radar_minutes", 20)), log=_log, limit=int(db["settings"].get("radar_max", 1)) + 1)
    return jsonify(ok=True, result=res)


@app.post("/clips/repair")
def repair_clip():
    """A clip the browser couldn't play: re-save it (and its other versions) in a format every browser plays."""
    from .cut import repair
    target = request.form.get("file", "")
    clip = next((c for c in store.load()["clips"] if target in (c.get("files") or [])), None)
    if not clip:
        return jsonify(ok=False, error="Clip not found"), 404
    fixed, force = [], request.form.get("force") == "1"
    try:
        for f in clip["files"]:
            p = CLIPS_DIR / f
            if p.exists() and repair(p, force=force and f == target):  # force: the browser said it can't play it
                fixed.append(f)
    except Exception as e:  # noqa: BLE001
        _log(f"❌ couldn't fix {target}: {str(e)[:200]}")
        return jsonify(ok=False, error="This video file is damaged - it can't be fixed"), 500
    if fixed:
        _log(f"🔧 fixed {len(fixed)} video(s) so they play: {', '.join(fixed)}")
    return jsonify(ok=True, fixed=fixed)


@app.post("/chat/retry")
def chat_retry():
    from . import chat
    return jsonify(ok=chat.retry(request.form.get("id", ""), _log))


# ---- the mailbox on the website, used by the PC apps' team chat (needs the website password) ----
def _relay_ok():
    from . import relay
    return relay.allowed(PASSWORD, request.headers.get("X-Team-Password", ""))


@app.post("/relay/send")
def relay_send():
    from . import relay
    if not _relay_ok():
        return jsonify(ok=False, error="wrong password"), 401
    try:
        clip = json.loads(request.form.get("clip") or "null")
    except ValueError:
        clip = None
    msg = relay.put(request.form.get("from", ""), request.form.get("text", ""), clip,
                    [(f.filename, f) for f in request.files.getlist("video") if f.filename], request.form.get("id"))
    return jsonify(ok=True, id=msg["id"])


@app.get("/relay/inbox")
def relay_inbox():
    from . import relay
    if not _relay_ok():
        return jsonify(ok=False, error="wrong password"), 401
    return jsonify(ok=True, messages=relay.inbox(request.args.get("me", "")))


@app.get("/relay/file/<mid>/<name>")
def relay_file(mid, name):
    from . import relay
    if not _relay_ok():
        return jsonify(ok=False, error="wrong password"), 401
    p = relay.file_path(mid, name)
    if not p:
        return jsonify(ok=False, error="already picked up"), 404
    return send_file(p, mimetype="video/mp4")


@app.post("/relay/ack")
def relay_ack():
    from . import relay
    if not _relay_ok():
        return jsonify(ok=False, error="wrong password"), 401
    relay.ack(request.form.get("me", ""), request.form.get("id", ""))
    return jsonify(ok=True)


@app.post("/chat/read")
def chat_read():
    with store._lock:
        db = store.load()
        db["chat_read"] = time.time()
        store.save(db)
    return jsonify(ok=True)


@app.get("/scoreboard/data")
def scoreboard_data():
    """Which streamers give the best clips: 👍, posted and kept clips count for them; 👎 and deleted against."""
    db = store.load()
    days = int(request.args.get("days", 0) or 0)
    since = time.time() - days * 86400 if days else 0
    info = {f"{s['platform']}/{s['name']}": s for s in db["streamers"]}
    rows = {}
    for c in db["clips"]:
        who = c.get("streamer") or ""
        if c.get("long") or not who or who == "manual" or c.get("created", 0) < since:
            continue
        r = rows.setdefault(who, {"clips": 0, "liked": 0, "disliked": 0, "posted": 0, "deleted": 0, "live": 0, "last": 0})
        r["clips"] += 1
        r["liked"] += c.get("rating") == 1
        r["disliked"] += c.get("rating") == -1
        r["posted"] += bool(c.get("posted"))
        r["live"] += bool(c.get("live"))
        r["good"] = r.get("good", 0) + bool(c.get("posted") or c.get("rating") == 1)
        r["last"] = max(r["last"], c.get("created", 0))
    if not days:  # deleted clips only have totals (no dates), so they count in the all-time view
        for who, t in db["tally"].items():
            if who not in info and who not in rows:
                continue
            r = rows.setdefault(who, {"clips": 0, "liked": 0, "disliked": 0, "posted": 0, "deleted": 0, "live": 0, "last": 0})
            r["clips"] += sum(t.values())
            r["posted"] += t.get("posted", 0)
            r["liked"] += t.get("liked", 0)
            r["disliked"] += t.get("disliked", 0)
            r["deleted"] += t.get("unused", 0) + t.get("disliked", 0)
            r["good"] = r.get("good", 0) + t.get("posted", 0) + t.get("liked", 0)
    for s in db["streamers"]:  # watched streamers with no clips yet show up too
        rows.setdefault(f"{s['platform']}/{s['name']}", {"clips": 0, "liked": 0, "disliked": 0, "posted": 0,
                                                       "deleted": 0, "live": 0, "last": 0})
    out = []
    for who, r in rows.items():
        good = r.get("good", 0)
        bad = r["disliked"] + r["deleted"]
        # points: what you liked/posted, minus what you threw away; hit rate = share of clips worth keeping
        r["points"] = round(r["posted"] * 3 + r["liked"] * 2 - r["disliked"] * 2 - r["deleted"] * 0.5 + r["clips"] * 0.2, 1)
        r["hit"] = round(100 * good / r["clips"]) if r["clips"] else 0
        if r["clips"] >= 5 and bad >= max(3, good * 2):
            r["advice"] = "mostly 👎 / deleted - think about removing"
        elif r["clips"] == 0:
            r["advice"] = "no clips yet"
        elif r["last"] and time.time() - r["last"] > 14 * 86400 and who in info:
            r["advice"] = "no new clips in 2+ weeks"
        elif r["hit"] >= 50 and r["clips"] >= 3:
            r["advice"] = "🔥 great clips - keep them"
        else:
            r["advice"] = ""
        s = info.get(who, {})
        platform, _, name = who.partition("/")
        out.append({**r, "who": who, "platform": platform, "name": name, "display": s.get("display") or name,
                    "avatar": s.get("avatar", ""), "watched": who in info})
    out.sort(key=lambda r: (r["clips"] == 0, -r["points"], -r["clips"]))
    return jsonify(rows=out, days=days)


@app.get("/lookup")
def lookup():
    """Profile card data for the streamer being typed (or a saved one)."""
    q = request.args.get("q", "").strip()
    if len(q) < 2:
        return jsonify(error="short")
    try:
        p = profiles.lookup(q, request.args.get("platform"))
    except ValueError as e:
        return jsonify(error="bad", detail=str(e))
    p["saved"] = any(x["platform"] == p["platform"] and x["name"].lower() == p["name"].lower()
                     for x in store.load()["streamers"])
    return jsonify(p)


@app.post("/streamers/delete")
def delete():
    store.remove_streamer(request.form["platform"], request.form["name"])
    live.sync()
    return redirect(url_for("index"))


@app.post("/settings")
def settings():
    db = store.load()
    for k, default in store.DEFAULT_SETTINGS.items():
        if isinstance(default, bool):
            db["settings"][k] = k in request.form
        elif k in ("watermark", "main_game", "my_name") and k in request.form:
            db["settings"][k] = request.form[k].strip()[:40]
        elif k == "team_password" and request.form.get(k, "").strip():  # blank = keep the saved one
            db["settings"][k] = request.form[k].strip()[:200]
        elif k == "team_folder" and k in request.form:
            db["settings"][k] = request.form[k].strip().strip('"')[:300]
        elif k in request.form and request.form[k] != "":
            db["settings"][k] = type(default)(float(request.form[k])) if isinstance(default, int) \
                else type(default)(request.form[k])
    # saving also updates the active loadout - or creates a new one if a new name was typed
    store.save_loadout(db, request.form.get("loadout_name", "") or db["loadout"])
    store.save(db)
    if not HOSTED and sys.platform == "win32":
        from .app import set_startup
        if not set_startup(db["settings"].get("start_with_windows", False)):
            _log("❌ couldn't change 'Start with Windows' - try running Install StreamClipper.bat again")
    return redirect(url_for("index"))


@app.post("/loadout")
def loadout():
    """Switch to, or delete, a saved settings loadout (one per channel)."""
    name = request.form.get("name", "")
    if request.form.get("action") == "delete":
        store.delete_loadout(name)
    else:
        store.use_loadout(name)
    return redirect(url_for("index"))


@app.post("/scan")
def scan():
    _run(pipeline.scan_all)
    return redirect(url_for("index"))


@app.post("/clip")
def clip_url():
    url = request.form["url"].strip()
    if url:
        _run(pipeline.process_video, url)
    return redirect(url_for("index"))


@app.post("/upload")
def upload_video():
    """Clip a video file sent from a phone (camera roll / screen recording) or a PC."""
    f = request.files.get("video")
    if not f or not f.filename:
        return redirect(url_for("index", error="Pick a video first"))
    if JOB["running"]:
        return redirect(url_for("index", error="Wait for the current job to finish, then upload again"))
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", f.filename)[-80:] or "video.mp4"
    title = re.sub(r"\.[A-Za-z0-9]+$", "", f.filename).replace("_", " ").strip() or "Uploaded video"
    dest = fetch.DOWNLOAD_DIR / f"upload_{int(time.time())}_{name}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    f.save(dest)
    _log(f"📤 got your video ({dest.stat().st_size // 1_000_000} MB)")
    streamer = request.form.get("streamer", "")
    if not _run(pipeline.process_video, str(dest), streamer=streamer or "manual", title=title):
        dest.unlink(missing_ok=True)
    return redirect(url_for("index"))


@app.post("/long")
def long_video():
    """Stitch the best clips into one long YouTube video."""
    try:
        count = max(2, min(40, int(request.form.get("count", 10))))
    except ValueError:
        count = 10
    order = request.form.get("order", "best")
    files = request.form.getlist("file") if order == "pick" else None
    if order == "pick" and len(files or []) < 2:
        _log("🎬 Pick at least 2 clips for the long video (Pick → Clips I choose)")
        return redirect(url_for("index"))
    if not _run(longvideo.make_long_video, count=count, order=order, streamer=request.form.get("streamer", ""),
                skip_posted="skip_posted" in request.form, folder=request.form.get("folder", ""), files=files):
        _log("⏳ Still busy with something else - try again when it's done")
    return redirect(url_for("index"))


@app.post("/cookies")
def upload_cookies():
    """Save a cookies.txt so YouTube stops asking this server to prove it's not a bot."""
    f = request.files.get("cookies")
    if request.form.get("remove"):
        fetch.COOKIES_FILE.unlink(missing_ok=True)
        _log("YouTube cookies removed")
        return redirect(url_for("index"))
    data = f.read(2_000_000) if f else b""
    text = data.decode("utf-8", "ignore")
    if "youtube.com" not in text or "\t" not in text:
        return redirect(url_for("index", error="That doesn't look like a YouTube cookies.txt file (see README)."))
    fetch.COOKIES_FILE.parent.mkdir(parents=True, exist_ok=True)
    fetch.COOKIES_FILE.write_text(text, encoding="utf-8")
    _log("🍪 YouTube cookies saved")
    return redirect(url_for("index"))


@app.get("/clips/post")
def clip_post_text():
    """Title, description and caption ready to paste into YouTube / TikTok."""
    db = store.load()
    clip = next((c for c in db["clips"] if request.args.get("file") in c["files"]), None)
    if not clip:
        return jsonify(error="not_found"), 404
    variant = request.args.get("v", "0")
    posting.title_plan(db["clips"], db["settings"], db["streamers"])
    fmt = request.args.get("fmt") if request.args.get("fmt") in ("short", "wide") else None
    return jsonify(posting.post_text(clip, db["settings"], db["streamers"], int(variant) if variant.isdigit() else 0, fmt))


VERTICAL_BUSY = set()


@app.post("/clips/vertical")
def make_vertical():
    """Make the 9:16 (Shorts / TikTok) version of an existing clip in the background."""
    target = request.form.get("file", "")
    db = store.load()
    clip = next((c for c in db["clips"] if target in c["files"]
                 and (not c.get("long") or posting.short_ok(c))), None)  # long videos up to 3 min too
    if not clip:
        return jsonify(ok=False, error="Clip not found (long videos over 3 minutes can't be Shorts)"), 404
    if any("vertical" in f for f in clip["files"]):
        return jsonify(ok=True, done=True)
    plain = clip["files"][0]
    if plain in VERTICAL_BUSY:
        return jsonify(ok=True, done=False)
    VERTICAL_BUSY.add(plain)

    def work():
        from .cut import _render
        try:
            from .captions import write_watermark
            src = CLIPS_DIR / plain
            mark = (db["settings"].get("watermark") or "").strip()
            layer = write_watermark(mark, CLIPS_DIR / f".{src.stem}_vw.ass", 1080, 1920, True) \
                if mark and not clip.get("watermarked") else None
            try:
                from .cut import vertical_style
                out = _render(src, src.with_name(f"{src.stem}_vertical.mp4"), vertical=True, ass=layer,
                              style=vertical_style(db["settings"]), log=_log)
            finally:
                if layer:
                    layer.unlink(missing_ok=True)
            with store._lock:
                d = store.load()
                for c in d["clips"]:
                    if c["files"] and c["files"][0] == plain and out.name not in c["files"]:
                        c["files"].append(out.name)
                store.save(d)
            _log(f"📱 made the Shorts/TikTok version of {plain}")
        except Exception as e:  # noqa: BLE001
            _log(f"❌ could not make the vertical version: {e}")
        finally:
            VERTICAL_BUSY.discard(plain)
    threading.Thread(target=work, daemon=True).start()
    return jsonify(ok=True, done=False)


def my_name(db=None):
    """Who is using this PC (Settings → Your name, else the Windows user name)."""
    import getpass
    s = (db or store.load())["settings"]
    if s.get("my_name"):
        return s["my_name"]
    try:
        return getpass.getuser()[:40] or "me"
    except Exception:  # noqa: BLE001
        return "me"


@app.post("/clips/posted")
def clip_posted():
    """Remember where a clip was posted so the dashboard can show it."""
    where = request.form.get("where", "")
    if where not in ("youtube", "tiktok", "other"):
        return jsonify(ok=False), 400
    with store._lock:
        db = store.load()
        me = my_name(db)
        for c in db["clips"]:
            if request.form.get("file") in c["files"]:
                c["posted"] = sorted(set(c.get("posted") or []) | {where})
                c.setdefault("posted_by", {})[where] = {"by": me, "t": int(time.time())}
        store.save(db)
    return jsonify(ok=True)


@app.post("/clips/rate")
def rate_clip():
    """👍 / 👎 a clip (press the same one again to clear) and retune detection."""
    target, r = request.form["file"], int(request.form.get("r", 0))
    db = store.load()
    for c in db["clips"]:
        if target in c["files"]:
            c["rating"] = 0 if c.get("rating") == r else r
            c["rating_t"] = int(time.time())  # newest 👍/👎 wins when the team folder merges
    for change in learn.retune(db):
        _log(f"🧠 learned from your ratings: {change}")
    store.save(db)
    return redirect(request.referrer or url_for("index"))


@app.post("/restore")
def restore():
    """Re-add streamers/settings saved in this browser after the server lost them (e.g. Render restart)."""
    data = request.get_json(silent=True) or {}
    if not store.is_fresh():
        return jsonify(restored=0)
    db = store.load()
    have = {(x["platform"], x["name"].lower()) for x in db["streamers"]}
    n = 0
    for st in data.get("streamers", [])[:200]:
        p, name = str(st.get("platform", "")), str(st.get("name", "")).strip()[:100]
        if p in store.PLATFORMS and name and (p, name.lower()) not in have:
            entry = {"platform": p, "name": name}
            if str(st.get("avatar", "")).startswith("https://"):
                entry["avatar"] = str(st["avatar"])[:500]
            if st.get("display"):
                entry["display"] = str(st["display"])[:100]
            db["streamers"].append(entry)
            have.add((p, name.lower()))
            n += 1
    for k, v in (data.get("settings") or {}).items():
        default = store.DEFAULT_SETTINGS.get(k)
        if default is not None and type(v) in (type(default), int, float) and not isinstance(default, str):
            db["settings"][k] = type(default)(v)
        elif isinstance(default, str) and isinstance(v, str) and len(v) < 40:
            db["settings"][k] = v
    store.save(db)
    live.sync()
    if n:
        _log(f"♻️ restored {n} saved streamer(s) from this device")
    return jsonify(restored=n)


PENDING_DELETE = store.DATA_DIR / "delete_later.txt"


def _remove_file(path):
    """Delete a clip file. On Windows a file the browser is still playing can't be deleted yet:
    it's put on a list and deleted a bit later instead of showing an error."""
    for i in range(4):
        try:
            path.unlink(missing_ok=True)
            return True
        except PermissionError:
            time.sleep(0.25 * (i + 1))
        except OSError:
            break
    with open(PENDING_DELETE, "a", encoding="utf-8") as f:
        f.write(path.name + "\n")
    return False


def _delete_pending():
    """Try again to delete files that were still in use."""
    if not PENDING_DELETE.exists():
        return
    left = []
    for name in dict.fromkeys(PENDING_DELETE.read_text(encoding="utf-8").split()):
        try:
            (CLIPS_DIR / name).unlink(missing_ok=True)
        except OSError:
            left.append(name)
    if left:
        PENDING_DELETE.write_text("\n".join(left) + "\n", encoding="utf-8")
    else:
        PENDING_DELETE.unlink(missing_ok=True)


def _folder_name(text):
    return re.sub(r"\s+", " ", (text or "").replace("/", "-")).strip()[:30]


@app.post("/folders")
def folders():
    """Create, rename or delete a clip folder (deleting puts its clips back in Unsorted)."""
    action, name = request.form.get("action"), _folder_name(request.form.get("name"))
    new = _folder_name(request.form.get("new"))
    with store._lock:
        db = store.load()
        if action == "create" and name and name not in db["folders"] and not name.startswith("_"):
            db["folders"].append(name)
            new = name
        elif action == "rename" and name in db["folders"] and new and new not in db["folders"]:
            db["folders"][db["folders"].index(name)] = new
            for c in db["clips"]:
                if c.get("folder") == name:
                    c["folder"] = new
        elif action == "delete" and name in db["folders"]:
            db["folders"].remove(name)
            for c in db["clips"]:
                if c.get("folder") == name:
                    c.pop("folder", None)
            new = ""
        else:
            new = name if name in db["folders"] else ""
        store.save(db)
    return redirect(url_for("index", folder=new, _anchor="clips") if new else url_for("index", _anchor="clips"))


@app.post("/clips/folder")
def move_to_folder():
    """Move one or more clips into a folder ('' = Unsorted)."""
    files = set(request.form.getlist("file"))
    with store._lock:
        db = store.load()
        target = request.form.get("folder", "")
        if target and target not in db["folders"]:
            return jsonify(ok=False, error="That folder doesn't exist anymore"), 400
        n = 0
        for c in db["clips"]:
            if files & set(c.get("files") or []):
                if target:
                    c["folder"] = target
                else:
                    c.pop("folder", None)
                n += 1
        store.save(db)
    return jsonify(ok=True, moved=n)


@app.post("/clips/trim")
def trim_clip():
    """Cut the start and/or end off a clip (both its normal and TikTok files)."""
    from . import editor
    target = request.form.get("file", "")
    db = store.load()
    clip = next((c for c in db["clips"] if target in (c.get("files") or [])), None)
    if not clip:
        return jsonify(ok=False, error="That clip is gone"), 404
    try:
        start, end = float(request.form["start"]), float(request.form["end"])
        files, length = editor.trim(clip, start, end)
    except Exception as e:  # noqa: BLE001
        return jsonify(ok=False, error=f"Couldn't trim: {str(e)[:200]}"), 400
    keep = request.form.get("keep") == "1"
    with store._lock:
        db = store.load()
        clip = next((c for c in db["clips"] if target in (c.get("files") or [])), None)
        if clip is None:
            return jsonify(ok=False, error="That clip is gone"), 404
        old = list(clip["files"])
        base = clip.get("start", 0) or 0
        new = {**clip, "files": files, "start": int(base + start), "end": int(base + start + length),
               "edited": True, "shared": False}  # (shared again with the team, with the new files)
        new.pop("team_from", None)
        if keep:  # the trimmed one is a new clip next to the original
            new.update(created=int(time.time()), posted=[], uid=store.new_uid())
            new.pop("posted_by", None)
            new.pop("rating", None)
            db["clips"].append(new)
        else:
            db["clips"][db["clips"].index(clip)] = new
        store.save(db)
    if not keep:
        for f in old:
            _remove_file(CLIPS_DIR / f)
    _log(f"✂️ trimmed a clip to {int(length)}s")
    return jsonify(ok=True, file=files[0], length=round(length, 1))


@app.post("/clips/combine")
def combine_clips():
    """Join the picked clips, in the order given, into one new clip (the originals stay)."""
    from . import editor
    order = request.form.getlist("file")
    db = store.load()
    by_file = {f: c for c in db["clips"] for f in c.get("files") or []}
    clips = [by_file[f] for f in order if f in by_file]
    clips = list({id(c): c for c in clips}.values())
    if len(clips) < 2:
        return jsonify(ok=False, error="Pick at least 2 clips"), 400
    if sum((c.get("end", 0) - c.get("start", 0)) for c in clips) > 1800:
        return jsonify(ok=False, error="That's over 30 minutes - use Make a long video for that"), 400
    try:
        files, length = editor.combine(clips)
    except Exception as e:  # noqa: BLE001
        return jsonify(ok=False, error=f"Couldn't combine: {str(e)[:200]}"), 400
    first = clips[0]
    streamers = list(dict.fromkeys(c.get("streamer") for c in clips if c.get("streamer")))
    new = {"files": files, "start": 0, "end": int(length), "peak": 0, "score": max(c.get("score", 0) for c in clips),
           "reason": f"{len(clips)} clips combined", "streamer": streamers[0] if streamers else "manual",
           "title": first.get("title", ""), "source": first.get("source", ""), "created": int(time.time()),
           "quote": first.get("quote", ""), "transcript": " ".join(c.get("transcript", "") for c in clips).strip(),
           "combined": [c["files"][0] for c in clips], "edited": True}
    if first.get("folder"):
        new["folder"] = first["folder"]
    store.add_clips([new])
    _log(f"🔗 combined {len(clips)} clips into one ({int(length)}s)")
    return jsonify(ok=True, file=files[0], length=round(length, 1))


@app.post("/clips/delete")
def delete_clip():
    target = request.form.get("file", "")
    with store._lock:  # a live clip being saved at the same moment must not undo the delete
        db = store.load()
        gone = [c for c in db["clips"] if target in c["files"]]
        for c in gone:
            db["clips"].remove(c)
            if c.get("uid"):  # a shared team list deletes it on the other PC too
                db["team_deleted"][c["uid"]] = int(time.time())
            if not c.get("long") and c.get("streamer"):  # remember it for the scoreboard
                t = db["tally"].setdefault(c["streamer"], {})
                key = ("posted" if c.get("posted") else "liked" if c.get("rating") == 1
                       else "disliked" if c.get("rating") == -1 else "unused")
                t[key] = t.get(key, 0) + 1
        store.save(db)
    from . import team
    for c in gone:
        team.forget(c, db["settings"])
        for f in c["files"]:
            if f and "/" not in f and "\\" not in f:
                _remove_file(CLIPS_DIR / f)
    threading.Timer(20, _delete_pending).start()
    if request.headers.get("X-Requested-With") == "fetch":
        return jsonify(ok=True)
    return redirect(url_for("index"))


@app.post("/live")
def live_toggle():
    with store._lock:
        db = store.load()
        db["live_on"] = not live.running  # remembered, so it starts again by itself next time
        store.save(db)
    if live.running:
        recording = live.finishing()
        live.stop()
        _log("Live watching stopped" + (" - finishing the clips from the live you were recording (watch here)…"
                                        if recording else ""))
    else:
        _log("Live watching started - it will keep going (and start again by itself) until you stop it")
        live.start(log=_log)
    return redirect(url_for("index"))


@app.get("/status")
def status():
    from . import team
    db = store.load()
    from . import chat
    unread = chat.unread(db)
    from . import radar
    return jsonify(alerts=radar.alerts(time.time() - 3 * 3600), radar=radar.STATE,
                   running=JOB["running"], log=list(LOG)[-40:],
                   live_running=live.running, live=live.status(),
                   clips=len(db["clips"]), team=team.status(), unread=unread)


@app.get("/update/check")
def update_check():
    if HOSTED:
        return jsonify(available=False)
    from . import update
    return jsonify(update.check())


@app.post("/update")
def update_now():
    """Download the newest version, then restart StreamClipper (the page reloads by itself)."""
    if HOSTED:
        return jsonify(ok=False, error="The website updates itself.")
    if JOB["running"]:
        return jsonify(ok=False, error="Wait for the current scan / long video to finish first.")
    from . import update
    try:
        msg = update.install(log=_log)
    except Exception as e:  # noqa: BLE001
        _log(f"❌ update failed: {e}")
        return jsonify(ok=False, error=f"Update failed: {e}")

    def bye():
        live.stop(wait=True)
        update.restart()
        os._exit(0)
    threading.Timer(0.5, bye).start()
    return jsonify(ok=True, message=msg)


@app.post("/quit")
def quit_app():
    if HOSTED:
        return redirect(url_for("index"))
    """Stop StreamClipper completely (live watchers finish their current clip first)."""
    def bye():
        live.stop(wait=True)
        os._exit(0)
    threading.Timer(0.5, bye).start()
    return "<body style='background:#0e0e12;color:#ececf1;font:16px system-ui;padding:40px'>" \
           "StreamClipper stopped. You can close this window.</body>"


@app.get("/manifest.webmanifest")
def manifest():
    return send_from_directory(app.static_folder, "manifest.webmanifest",
                               mimetype="application/manifest+json")


_THUMB_SEM = threading.Semaphore(2)


@app.get("/thumb/<path:name>")
def clip_thumb(name):
    from .cut import THUMBS, thumbnail
    if "/" in name or "\\" in name or not (CLIPS_DIR / name).is_file():
        return "", 404
    ready = THUMBS / (Path(name).stem + ".jpg")
    if not ready.exists():
        with _THUMB_SEM:  # at most 2 made at once, so opening the page stays light
            ready = thumbnail(name)
    else:
        ready = thumbnail(name) or ready
    if not ready:
        return "", 404
    resp = send_file(ready, mimetype="image/jpeg")
    resp.headers["Cache-Control"] = "no-cache"
    return resp


def _video_check_loop():
    """Check every clip file once: re-save any a browser can't play (grey box), and make its picture.
    PC: only while the window is open. A few files per round, so it stays light."""
    from .cut import needs_fix, repair, thumbnail
    time.sleep(30)
    while True:
        try:
            from . import presence
            if HOSTED or presence.window_open():
                db = store.load()
                done = set(db.get("checked_files") or [])
                todo = [f for c in db["clips"] for f in (c.get("files") or []) if f not in done and (CLIPS_DIR / f).is_file()]
                for f in todo[:12]:
                    p = CLIPS_DIR / f
                    why = needs_fix(p)
                    if why and why != "damaged":
                        try:
                            repair(p)
                            _log(f"🔧 fixed a clip so it plays everywhere ({why}): {f}" if why != "cut short" else
                                 f"🔧 {f} was cut short (an unfinished copy) - saved the part that's there so it plays")
                        except Exception as e:  # noqa: BLE001
                            _log(f"⚠️ {f} couldn't be fixed ({why}): {str(e)[:120]}")
                    elif why == "damaged":
                        _log(f"⚠️ {f} is damaged (it won't play) - you can delete it")
                    try:
                        thumbnail(f)
                    except Exception:  # noqa: BLE001
                        pass
                    with store._lock:
                        d = store.load()
                        d.setdefault("checked_files", []).append(f)
                        live_names = {x for c in d["clips"] for x in (c.get("files") or [])}
                        d["checked_files"] = [x for x in d["checked_files"] if x in live_names][-5000:]
                        store.save(d)
        except Exception:  # noqa: BLE001
            pass
        time.sleep(60)


threading.Thread(target=_video_check_loop, daemon=True).start()


@app.get("/clips/<path:name>")
def clip_file(name):
    if PENDING_DELETE.exists() and name in PENDING_DELETE.read_text(encoding="utf-8").split():
        return "deleted", 404
    return send_from_directory(CLIPS_DIR, name)


def _cleanup_loop():
    while True:
        try:
            _delete_pending()
        except Exception:  # noqa: BLE001
            pass
        time.sleep(300)


threading.Thread(target=_cleanup_loop, daemon=True).start()
from . import trends as _trends
threading.Thread(target=_trends.loop, kwargs={"log": _log}, daemon=True).start()  # what's hot this week
if not HOSTED:  # 🚨 something-big alarm (a few small requests every 5 minutes)
    from . import radar as _radar
    threading.Thread(target=_radar.loop, kwargs={"log": _log}, daemon=True).start()
if not HOSTED:  # team chat: pick up messages from the website's mailbox
    from . import chat as _chat
    threading.Thread(target=_chat.loop, kwargs={"log": _log}, daemon=True).start()
if not HOSTED:  # shared clip list with a partner, through a OneDrive / Google Drive folder
    from . import team as _team
    threading.Thread(target=_team.loop, kwargs={"log": _log}, daemon=True).start()


def _viewer_refresh(log=_log):
    """Keep 🎯 Viewer clips fresh (only while the window is open)."""
    from . import viewerclips
    try:
        viewerclips.hot(_viewer_sources(store.load()), refresh=True, log=log)
        viewerclips.STATE["t"] = time.time()
    except Exception as e:  # noqa: BLE001
        viewerclips.STATE["error"] = str(e)[:150]


def _viewer_loop():
    from . import presence
    time.sleep(60)
    while True:
        if presence.window_open():
            _viewer_refresh()
        time.sleep(600)


def autostart():
    """On a server, start watching live streams as soon as it boots (AUTO_LIVE=1).
    On the PC: only once the window is open (presence.supervise starts it)."""
    if not (os.environ.get("AUTO_LIVE") or store.load().get("live_on")) or live.running:
        return
    if HOSTED or os.environ.get("AUTO_LIVE"):
        _log("Live watching started automatically")
        live.start(log=_log)
    else:
        from . import presence
        presence.STATE["paused"] = True  # starts as soon as the window is open


if not HOSTED:  # clip only while the window is open; keep 🎯 Viewer clips fresh while it is
    from . import presence as _presence
    threading.Thread(target=_presence.supervise, args=(live,), kwargs={"log": _log, "on_open": lambda: _viewer_refresh()},
                     daemon=True).start()
    threading.Thread(target=_viewer_loop, daemon=True).start()
