"""Glue: download -> detect -> cut, for single videos or every saved streamer."""
import re
import time
from pathlib import Path

from . import detect, fetch, gameplay, store
from .cut import cut, finish
from . import captions, quality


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
    only_game = bool(s.get("gameplay_only", True))
    masks = []

    def allowed(n):
        mask = gameplay.allowed_seconds(info, n, s) if only_game else None
        masks.append(mask)
        return mask
    count = int(s["clips_per_video"])
    moments = detect.find_highlights(video, chat, count=count * 3,  # spares: boring ones get turned down
                                     before=int(s["clip_before"]), after=int(s["clip_after"]),
                                     sensitivity=float(s["sensitivity"]),
                                     chat_weight=float(s["chat_weight"]),
                                     skip_ends=bool(s.get("skip_intro_outro", True)), allowed=allowed,
                                     action_max=int(s.get("action_max_seconds", 180)))
    mask = masks[0] if masks else None
    if mask is not None and not mask.any():
        log("  ⏭ skipped: this stream wasn't gameplay of your loadout's game (e.g. Just Chatting)")
    if only_game:
        # best first; when the video doesn't say what was played, look at the picture
        keep, talking = [], 0
        for m in sorted(moments, key=lambda m: -m["score"]):
            if len(keep) >= count:
                break
            if mask is None and gameplay.looks_like_talking(video, m["start"], m["end"] - m["start"]):
                talking += 1
                continue
            keep.append(m)
        if not keep and moments:  # never end up with nothing because of the picture check
            keep = sorted(moments, key=lambda m: -m["score"])[:count]
            talking = 0
        if talking:
            log(f"  ⏭ skipped {talking} moment(s) that looked like just talking, not gameplay")
        moments = keep + [m for m in sorted(moments, key=lambda m: -m["score"]) if m not in keep]
    else:
        moments = sorted(moments, key=lambda m: -m["score"])
    log(f"  checking the {len(moments)} best moment(s) for anything boring…")
    made, boring = [], 0
    base = f"{_slug(streamer, 20)}_{_slug(title)}"
    use_captions = bool(s.get("captions")) and captions.available()
    for m in moments:
        if len(made) >= count:
            break
        i = len(made) + 1
        name = f"{base}_{i:02d}_{int(m['peak'])}s"
        plain = cut(video, m["start"], m["end"], name)
        words = captions.transcribe(plain, s.get("caption_model", "base"), log=log) if use_captions else []
        ok, points, why = quality.worth_it(words, m["end"] - m["start"], m.get("action", 0), m["score"],
                                           float(s["sensitivity"]), float(s.get("quality_bar", 0)))
        if not ok:
            boring += 1
            plain.unlink(missing_ok=True)
            log(f"  ⏭ skipped a boring moment at {m['peak'] // 60}:{m['peak'] % 60:02d} ({', '.join(why) or 'not much going on'})")
            continue
        m["quality"] = points
        files, extra = finish(plain, m["peak"] - m["start"], s, log=log, words=words if use_captions else None)
        clip = {**m, **extra, "streamer": streamer, "title": title, "source": url,
                "files": files, "created": int(time.time())}
        made.append(clip)
        log(f"  ✂ clip {i}: {m['start']}s–{m['end']}s ({m['reason']}, score {m['score']})")
    if not made:
        log("  nothing worth clipping in this one" + (f" ({boring} boring moment(s) skipped)" if boring else ""))
    made.sort(key=lambda c: c["start"])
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
