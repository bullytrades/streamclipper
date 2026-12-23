"""Simple clip editing: trim the start/end off a clip, or join several clips into one.

Every file of a clip is edited the same way (the normal one and the 9:16 TikTok one), and the
result is a new file, so a file the page is still playing never has to be overwritten.
"""
import json
import subprocess
import time
from datetime import datetime

from .cut import CLIPS_DIR, ENCODE


def duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True)
    try:
        return float(out.stdout.strip())
    except ValueError:
        return 0.0


def _probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height",
                          "-of", "json", str(path)], capture_output=True, text=True)
    streams = json.loads(out.stdout or "{}").get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), {})
    return video.get("width") or 1920, video.get("height") or 1080, any(s.get("codec_type") == "audio" for s in streams)


def _stamp():
    return f"{datetime.now():%Y%m%d_%H%M%S}_{int(time.time() * 1000) % 1000:03d}"


def trim(clip, start, end):
    """New files for `clip` keeping only [start, end) seconds. Returns (file names, new length)."""
    files = clip.get("files") or []
    if not files:
        raise ValueError("this clip has no video file")
    length = duration(CLIPS_DIR / files[0])
    start, end = max(0.0, float(start)), min(float(end), length or float(end))
    if end - start < 1:
        raise ValueError("keep at least 1 second")
    stamp, out = _stamp(), []
    for f in files:
        src = CLIPS_DIR / f
        if not src.exists():
            continue
        base = src.stem.replace("_vertical", "").split("_edit")[0]
        name = f"{base}_edit{stamp}{'_vertical' if 'vertical' in f else ''}.mp4"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{start:.3f}", "-i", str(src),
                        "-t", f"{end - start:.3f}", "-map", "0:v:0", "-map", "0:a?", *ENCODE, str(CLIPS_DIR / name)],
                       check=True)
        out.append(name)
    if not out:
        raise ValueError("the video file is missing")
    return out, end - start


def _join(sources, out):
    """Join videos one after another, fitting them all to the first one's size."""
    w, h, _ = _probe(sources[0])
    w, h = w // 2 * 2, h // 2 * 2
    cmd, parts = ["ffmpeg", "-y", "-v", "error"], []
    for src in sources:
        cmd += ["-i", str(src)]
    chain = []
    for i, src in enumerate(sources):
        _, _, has_audio = _probe(src)
        chain.append(f"[{i}:v]scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,"
                     f"setsar=1,fps=30,format=yuv420p[v{i}]")
        if has_audio:
            chain.append(f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo[a{i}]")
        else:  # a clip without sound: silence of the same length
            chain.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{duration(src):.3f}[a{i}]")
        parts.append(f"[v{i}][a{i}]")
    chain.append("".join(parts) + f"concat=n={len(sources)}:v=1:a=1[v][a]")
    cmd += ["-filter_complex", ";".join(chain), "-map", "[v]", "-map", "[a]", *ENCODE, str(out)]
    subprocess.run(cmd, check=True)
    return out


def combine(clips):
    """One new clip made of `clips` in this order. Returns (file names, length)."""
    if len(clips) < 2:
        raise ValueError("pick at least 2 clips")
    stamp = _stamp()
    normal = [CLIPS_DIR / c["files"][0] for c in clips if c.get("files")]
    vertical = [CLIPS_DIR / next((f for f in c.get("files") or [] if "vertical" in f), "") for c in clips]
    if any(not p.exists() for p in normal):
        raise ValueError("a video file is missing")
    out = [_join(normal, CLIPS_DIR / f"COMBINED_{stamp}.mp4").name]
    if all(p.name and p.is_file() for p in vertical):  # every clip has a TikTok version: join those too
        out.append(_join(vertical, CLIPS_DIR / f"COMBINED_{stamp}_vertical.mp4").name)
    return out, duration(CLIPS_DIR / out[0])
