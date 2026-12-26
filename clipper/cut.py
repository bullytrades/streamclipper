"""Cutting clips out of a video with ffmpeg, plus vertical + caption versions."""
import os
import subprocess
from pathlib import Path

from . import captions
from .store import DATA_DIR

CLIPS_DIR = DATA_DIR / "clips"
# yuv420p: 10-bit streams (Twitch Enhanced Broadcasting / HEVC) would otherwise give "High 10"
# H.264, which Chrome / Edge / phones can't play (the clip just stays grey)
ENCODE = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-profile:v", "high",
          "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart"]

# 9:16 layout: the full frame centered on top of a blurred, zoomed copy of itself
VERTICAL_FILTER = (
    "[0:v]split=2[bg][fg];"
    "[bg]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=20:2[bgb];"
    "[fg]scale=1080:-2[fgs];"
    "[bgb][fgs]overlay=(W-w)/2:(H-h)/2"
)


# "zoom": the picture 1.5x bigger (the sides are cut a little) over the blurred background
ZOOM_FILTER = (
    "[0:v]split=2[bg][fg];"
    "[bg]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=20:2[bgb];"
    "[fg]scale=1620:-2,crop=min(iw\\,1080):min(ih\\,1920)[fgs];"
    "[bgb][fgs]overlay=(W-w)/2:(H-h)/2"
)
# "fill": full screen, keeps the middle (best when the person is in the centre)
FILL_FILTER = "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1"


def vertical_style(settings):
    """fit / zoom / fill. Auto: zoom for IRL (people should be big), fit for games (keep the whole screen)."""
    style = (settings or {}).get("vertical_style", "auto")
    if style in ("fit", "zoom", "fill", "follow"):
        return style
    from .posting import channel_game  # here to avoid an import loop
    return "follow" if channel_game(settings) == "IRL" else "fit"


def _follow_chain(src, log=print):
    """Crop that follows the streamer's face, or None (no steady face / OpenCV missing) -> use Zoom."""
    from . import follow
    if not follow.available():
        return None
    try:
        path = follow.face_path(src)
        if not path:
            return None
        w, h = follow._size(src)
        return follow.write_commands(path, w, h, CLIPS_DIR / f".{src.stem}_follow.txt")
    except Exception as e:  # noqa: BLE001 - fall back to the normal layout
        log(f"  follow-the-person skipped ({str(e)[:100]})")
        return None


def trim_file(src, start, end, out):
    """A new file with only [start, end) of src."""
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{start:.3f}", "-i", str(src), "-t", f"{end - start:.3f}",
                    "-map", "0:v:0", "-map", "0:a?", *ENCODE, str(out)], check=True)
    return out


def playable(path):
    """Can a browser play this clip? (8-bit H.264 / no video at all counts as fine.)"""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=codec_name,pix_fmt", "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    if r.returncode != 0:
        return False
    info = r.stdout.strip().split("\n")[0].strip().rstrip(",")
    return not info or info in ("h264,yuv420p", "h264,yuvj420p")


def repair(path):
    """Re-save a clip a browser can't play (e.g. 10-bit) as normal H.264. Returns True if it changed."""
    path = Path(path)
    if playable(path):
        return False
    tmp = path.with_name(f".{path.stem}_fix.mp4")
    try:
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(path), "-map", "0:v:0?", "-map", "0:a?",
                        *ENCODE, str(tmp)], check=True, capture_output=True)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
    return True


def cut(video, start, end, name):
    """Plain clip [start, end) seconds out of one video file."""
    CLIPS_DIR.mkdir(parents=True, exist_ok=True)
    out = CLIPS_DIR / f"{name}.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{start:.2f}", "-i", str(video),
                    "-t", f"{end - start:.2f}", *ENCODE, str(out)], check=True)
    return out


def cut_segments(segments, start, end, name):
    """Plain clip [start, end) seconds out of consecutive recorded live segments."""
    CLIPS_DIR.mkdir(parents=True, exist_ok=True)
    listing = CLIPS_DIR / f".{name}.txt"
    listing.write_text("".join(f"file '{Path(f).resolve().as_posix()}'\n" for f in segments))
    try:
        out = CLIPS_DIR / f"{name}.mp4"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
                        "-ss", f"{start:.2f}", "-t", f"{end - start:.2f}", *ENCODE, str(out)], check=True)
        return out
    finally:
        listing.unlink(missing_ok=True)


def _render(src, out, vertical=False, ass=None, style="fit", log=print):
    """Re-render src as out, optionally 9:16 and/or with burned-in .ass overlays (captions, watermark).
    Runs inside CLIPS_DIR with relative names so Windows paths (C:\\...) never reach the filter."""
    chain = ({"zoom": ZOOM_FILTER, "fill": FILL_FILTER}.get(style, VERTICAL_FILTER)) if vertical else "[0:v]null"
    follow_file = None
    if vertical and style == "follow":
        custom = _follow_chain(src, log)
        if custom:
            chain, follow_file = custom, CLIPS_DIR / f".{src.stem}_follow.txt"
        else:
            chain = ZOOM_FILTER
    for a in ([ass] if ass and not isinstance(ass, (list, tuple)) else (ass or [])):
        if a:
            chain += f",subtitles={a.name}"
    try:
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", src.name, "-filter_complex", chain + "[v]",
                        "-map", "[v]", "-map", "0:a?", *ENCODE, out.name], check=True, cwd=CLIPS_DIR)
    finally:
        if follow_file:
            follow_file.unlink(missing_ok=True)
    return out


def finish(plain, peak_offset, settings, log=print, words=None):
    """Turn a plain clip into the final files. Returns (file names, extra clip info).
    `words` = captions already made for this clip (so they aren't made twice)."""
    files, extra = [plain], {}
    if words is None and settings.get("captions"):
        try:
            words = captions.transcribe(plain, settings.get("caption_model", "base"), log=log)
        except Exception as e:  # noqa: BLE001 - captions are a bonus; never lose the clip
            log(f"  captions failed: {e}")
            words = []
    words = words or []
    mode = settings.get("bleep", "slurs")
    if words and mode != "off":
        from . import censor
        words, spans = censor.clean_words(words, mode)
        if spans:
            censor.bleep(plain, spans)
            log(f"  🔇 bleeped {len(spans)} word(s)")
    if words:
        extra["quote"] = captions.quote(words, peak_offset)
        extra["transcript"] = " ".join(w["word"] for w in words)
    mark = (settings.get("watermark") or "").strip()
    tmp = []
    try:
        if settings.get("vertical"):
            layers = []
            if words:
                layers.append(captions.write_ass(words, CLIPS_DIR / f".{plain.stem}_v.ass", 1080, 1920, vertical=True))
            if mark:
                layers.append(captions.write_watermark(mark, CLIPS_DIR / f".{plain.stem}_vw.ass", 1080, 1920, True))
            tmp += layers
            files.append(_render(plain, plain.with_name(f"{plain.stem}_vertical.mp4"), True, layers,
                                 vertical_style(settings), log))
        if words or mark:  # burn captions / watermark into the normal version too
            w, h = captions.video_size(plain)
            layers = []
            if words:
                layers.append(captions.write_ass(words, CLIPS_DIR / f".{plain.stem}_h.ass", w, h))
            if mark:
                layers.append(captions.write_watermark(mark, CLIPS_DIR / f".{plain.stem}_hw.ass", w, h))
            tmp += layers
            capped = _render(plain, plain.with_name(f".{plain.stem}_cap.mp4"), False, layers)
            os.replace(capped, plain)
            if mark:
                extra["watermarked"] = True
    except subprocess.CalledProcessError as e:
        log(f"  could not make extra versions: {e}")
    finally:
        for f in tmp:
            f.unlink(missing_ok=True)
    return [f.name for f in files], extra
