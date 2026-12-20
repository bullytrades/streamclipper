"""Glue: download -> detect -> cut, for single videos or every saved streamer."""
import re
import time
from pathlib import Path

from . import detect, fetch, store
from .cut import cut, finish


def _slug(s, n=40):
    return re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_")[:n] or "video"


def process_video(url, streamer="manual", title=None, settings=None, keep_download=False, log=print):
    db = store.load()
    s = {**db["settings"], **(settings or {})}
    log(f"▶ {title or url}")
    upload = Path(url) if not re.match(r"https?://", url) else None
    if upload is not None:  # a video file uploaded from a phone / picked on the PC
        video, chat, info = upload, None, {}
        url = ""
    else:
        video, chat, info = fetch.download(url, log=log)
    title = title or info.get("title") or url
    log(f"  analysing {'audio + chat' if chat else 'audio'}…")
    moments = detect.find_highlights(video, chat, count=int(s["clips_per_video"]),
                                     before=int(s["clip_before"]), after=int(s["clip_after"]),
                                     sensitivity=float(s["sensitivity"]),
                                     chat_weight=float(s["chat_weight"]),
                                     skip_ends=bool(s.get("skip_intro_outro", True)))
    log(f"  found {len(moments)} highlight(s)")
    made = []
    base = f"{_slug(streamer, 20)}_{_slug(title)}"
    for i, m in enumerate(moments, 1):
        name = f"{base}_{i:02d}_{int(m['peak'])}s"
        plain = cut(video, m["start"], m["end"], name)
        files, extra = finish(plain, m["peak"] - m["start"], s, log=log)
        clip = {**m, **extra, "streamer": streamer, "title": title, "source": url,
                "files": files, "created": int(time.time())}
        made.append(clip)
        log(f"  ✂ clip {i}: {m['start']}s–{m['end']}s ({m['reason']}, score {m['score']})")
    store.add_clips(made)
    db = store.load()
    save_id = info.get("id")
    if save_id:
        db["processed"].append(f"{info.get('extractor_key', '').lower()}:{save_id}")
    store.save(db)
    if not keep_download or upload is not None:
        Path(video).unlink(missing_ok=True)
        if chat:
            Path(chat).unlink(missing_ok=True)
    return made


def scan_all(log=print):
    """Check every saved streamer for new videos and clip any not processed yet."""
    db = store.load()
    total = []
    if not db["streamers"]:
        log("No streamers added yet.")
    for st in db["streamers"]:
        who = f"{st['platform']}/{st['name']}"
        log(f"🔎 {who}")
        try:
            vids = fetch.latest_videos(st["platform"], st["name"], int(db["settings"]["videos_per_scan"]))
        except Exception as e:
            log(f"  could not list videos: {fetch.explain(e)}")
            continue
        processed = set(store.load()["processed"])
        for v in vids:
            vid = v["id"].split(":", 1)[1].lstrip("v")
            if any(p.endswith(":" + vid) or p.endswith(":v" + vid) for p in processed) or v["id"] in processed:
                log(f"  skip (already clipped): {v['title']}")
                continue
            try:
                total += process_video(v["url"], streamer=who, title=v["title"], log=log)
            except Exception as e:
                log(f"  failed: {fetch.explain(e)}")
    log(f"Done — {len(total)} new clip(s).")
    return total
