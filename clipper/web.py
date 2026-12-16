"""Web dashboard: add streamers, start scans/clips, watch & download clips."""
import os
import threading
from collections import deque

from flask import Flask, jsonify, redirect, render_template, request, send_from_directory, url_for

from . import pipeline, store
from .live import manager as live
from .cut import CLIPS_DIR

app = Flask(__name__)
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
            _log(f"❌ {e}")
        finally:
            JOB["running"] = False
    threading.Thread(target=work, daemon=True).start()
    return True


@app.get("/")
def index():
    db = store.load()
    clips = sorted(db["clips"], key=lambda c: c["created"], reverse=True)
    return render_template("index.html", db=db, clips=clips, platforms=store.PLATFORMS, live_running=live.running,
                           error=request.args.get("error"))


@app.post("/streamers")
def add():
    try:
        store.add_streamer(request.form["streamer"], request.form.get("platform"))
    except ValueError as e:
        return redirect(url_for("index", error=str(e)))
    live.sync()
    return redirect(url_for("index"))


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
        elif k in request.form and request.form[k] != "":
            db["settings"][k] = type(default)(float(request.form[k])) if isinstance(default, int) \
                else type(default)(request.form[k])
    store.save(db)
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


@app.post("/clips/delete")
def delete_clip():
    db = store.load()
    target = request.form["file"]
    for c in [c for c in db["clips"] if target in c["files"]]:
        for f in c["files"]:
            (CLIPS_DIR / f).unlink(missing_ok=True)
        db["clips"].remove(c)
    store.save(db)
    return redirect(url_for("index"))


@app.post("/live")
def live_toggle():
    if live.running:
        live.stop()
        _log("Live watching stopped")
    else:
        _log("Live watching started")
        live.start(log=_log)
    return redirect(url_for("index"))


@app.get("/status")
def status():
    return jsonify(running=JOB["running"], log=list(LOG)[-40:],
                   live_running=live.running, live=live.status(),
                   clips=len(store.load()["clips"]))


@app.post("/quit")
def quit_app():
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


@app.get("/clips/<path:name>")
def clip_file(name):
    return send_from_directory(CLIPS_DIR, name)
