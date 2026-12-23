"""Long videos: stitch your best clips into one YouTube video (with chapters) - e.g. a 5-10 minute
"funniest moments" compilation.

Every clip is re-encoded to the same size / frame rate / audio format with a quick fade in and out,
then everything is joined without another re-encode.
"""
import json
import os
import subprocess
import time

from . import store
from .cut import CLIPS_DIR, ENCODE


def _duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return float(json.loads(out)["format"]["duration"])


def _has_audio(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index",
                          "-of", "csv=p=0", str(path)], capture_output=True, text=True).stdout
    return bool(out.strip())


def _normalise(src, out, w, h):
    """Same size, 30 fps, stereo 48 kHz audio, short fades - so the parts join cleanly."""
    d = _duration(src)
    fade_out = max(0.0, d - 0.35)
    vf = (f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,"
          f"fps=30,format=yuv420p,fade=t=in:st=0:d=0.25,fade=t=out:st={fade_out:.2f}:d=0.35")
    af = f"aresample=48000,afade=t=in:st=0:d=0.2,afade=t=out:st={fade_out:.2f}:d=0.35"
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(src)]
    if not _has_audio(src):  # silent clip: add silence so every part has the same streams
        cmd += ["-f", "lavfi", "-t", f"{d:.2f}", "-i", "anullsrc=r=48000:cl=stereo"]
    cmd += ["-map", "0:v:0", "-map", "1:a:0" if not _has_audio(src) else "0:a:0",
            "-vf", vf, "-af", af, "-ac", "2", "-ar", "48000", *ENCODE, str(out)]
    subprocess.run(cmd, check=True)
    return d


def choose_clips(db, count=10, order="best", streamer="", skip_posted=True, folder="", files=None):
    """Which clips go in: no long videos, no 👎, optionally only one streamer / folder / not posted yet.
    With `files`: exactly those clips, in that order."""
    if files:
        by_file = {c["files"][0]: c for c in db["clips"] if c.get("files") and not c.get("long")}
        picked = [by_file[f] for f in dict.fromkeys(files) if f in by_file]
        return [c for c in picked if (CLIPS_DIR / c["files"][0]).exists()]
    clips = [c for c in db["clips"] if not c.get("long") and c.get("files")
             and c.get("rating") != -1 and (CLIPS_DIR / c["files"][0]).exists()]
    if folder == "_none":
        clips = [c for c in clips if not c.get("folder")]
    elif folder:
        clips = [c for c in clips if c.get("folder") == folder]
    if streamer:
        clips = [c for c in clips if c.get("streamer") == streamer]
    if skip_posted:
        clips = [c for c in clips if not c.get("posted") and not c.get("in_long")]
    if order == "new":
        clips.sort(key=lambda c: c.get("created", 0), reverse=True)
    else:  # 👍 first, then by how hype the moment was
        clips.sort(key=lambda c: (c.get("rating") == 1, c.get("score", 0)), reverse=True)
    picked = clips[:count]
    if order != "new" and len(picked) > 2:
        # open with the best moment (the hook), then build up so it ends strong
        picked = [picked[0]] + sorted(picked[1:], key=lambda c: c.get("score", 0))
    return picked


def make_long_video(count=10, order="best", streamer="", skip_posted=True, folder="", files=None, log=print):
    from .posting import make_title, _who  # here to avoid an import loop
    db = store.load()
    picked = choose_clips(db, count, order, streamer, skip_posted, folder, files)
    if len(picked) < 2 and files:
        log("🎬 Pick at least 2 clips for a long video.")
        return []
    if len(picked) < 2:
        log("🎬 Need at least 2 clips for a long video - scan for more clips first "
            "(or untick 'skip clips already posted').")
        return []
    w, h = (1280, 720) if os.environ.get("HOSTED") else (1920, 1080)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    name = f"long_video_{stamp}.mp4"
    log(f"🎬 making a long video from {len(picked)} clips…")
    tmp, parts, t = [], [], 0.0
    try:
        for i, c in enumerate(picked, 1):
            part = CLIPS_DIR / f".long_{stamp}_{i:02d}.mp4"
            tmp.append(part)
            d = _normalise(CLIPS_DIR / c["files"][0], part, w, h)
            _, _, display = _who(c, db["streamers"])
            parts.append({"file": c["files"][0], "at": round(t, 2), "length": round(d, 2),
                          "streamer": c.get("streamer"), "title": make_title(c, display, False, db["settings"])})
            t += d
            log(f"  {i}/{len(picked)} ready")
        listing = CLIPS_DIR / f".long_{stamp}.txt"
        tmp.append(listing)
        listing.write_text("".join(f"file '{p.name}'\n" for p in tmp if p.suffix == ".mp4"))
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", listing.name,
                        "-c", "copy", "-movflags", "+faststart", name], check=True, cwd=CLIPS_DIR)
    finally:
        for f in tmp:
            f.unlink(missing_ok=True)

    who = {c.get("streamer") for c in picked}
    video = {"long": True, "files": [name], "parts": parts, "streamer": who.pop() if len(who) == 1 else "",
             "title": f"Long video · {len(parts)} clips", "source": "", "reason": "long video",
             "score": max(c.get("score", 0) for c in picked), "start": 0, "end": int(t), "peak": 0,
             "created": int(time.time())}
    with store._lock:
        db = store.load()
        used = {c["files"][0] for c in picked}
        for c in db["clips"]:
            if c.get("files") and c["files"][0] in used:
                c["in_long"] = True
        db["clips"].append(video)
        store.save(db)
    log(f"🎬 long video ready: {int(t // 60)}:{int(t % 60):02d} long, {len(parts)} clips - tap 📤 Post on it")
    return [video]
