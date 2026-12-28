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


def _moov_first(path):
    """True when the file's index (moov) comes before the video data, so a browser can start
    playing straight away. (Without it some browsers just show a grey box.)"""
    try:
        with open(path, "rb") as f:
            while True:
                head = f.read(8)
                if len(head) < 8:
                    return False
                size, kind = int.from_bytes(head[:4], "big"), head[4:8]
                if kind == b"moov":
                    return True
                if kind == b"mdat":
                    return False
                if size == 1:
                    size = int.from_bytes(f.read(8), "big") - 8
                elif size < 8:
                    return False
                f.seek(size - 8, 1)
    except OSError:
        return False


def needs_fix(path):
    """Why a browser might not play this clip - or None when it's fine."""
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "stream=codec_type,codec_name,pix_fmt,profile,width,height", "-of", "json", str(path)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        return "damaged"
    import json
    streams = json.loads(r.stdout or "{}").get("streams") or []
    video = next((x for x in streams if x.get("codec_type") == "video"), None)
    audio = next((x for x in streams if x.get("codec_type") == "audio"), None)
    if video is None:
        return "no picture"
    if video.get("codec_name") != "h264" or video.get("pix_fmt") not in ("yuv420p", "yuvj420p"):
        return f"{video.get('codec_name')} {video.get('pix_fmt')}"
    if any(w in (video.get("profile") or "") for w in ("10", "4:2:2", "4:4:4")):
        return video.get("profile")
    if (video.get("width") or 0) % 2 or (video.get("height") or 0) % 2:
        return "odd size"
    if audio is not None and audio.get("codec_name") not in ("aac", "mp3"):
        return f"{audio.get('codec_name')} sound"
    if str(path).lower().endswith(".mp4") and not _moov_first(path):
        return "slow start"
    if _cut_short(path):
        return "cut short"
    return None


def _cut_short(path):
    """The file says it's N seconds long but the video data stops early (a copy / download that
    didn't finish) - browsers often show a grey box for these."""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "format=duration:packet=pts_time",
                        "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    nums = []
    for line in r.stdout.split():
        try:
            nums.append(float(line.strip(",")))
        except ValueError:
            pass
    if len(nums) < 2:
        return False
    total, last = nums[-1], max(nums[:-1])  # (the format duration comes last)
    return total > 3 and last < total * 0.9 - 1


def playable(path):
    """Can a browser play this clip?"""
    return needs_fix(path) is None


def repair(path, force=False):
    """Re-save a clip a browser can't play as normal H.264 / AAC with a fast start.
    Returns True if it changed. force: the browser said it can't play it, so re-save it anyway."""
    path = Path(path)
    why = needs_fix(path)
    if why is None and not force:
        return False
    tmp = path.with_name(f".{path.stem}_fix.mp4")
    try:
        if why == "cut short":  # keep what's there: a shorter clip that plays beats a grey box
            cmd = ["ffmpeg", "-y", "-v", "error", "-err_detect", "ignore_err", "-i", str(path), "-map", "0:v:0", "-map", "0:a:0?",
                   "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2", "-ac", "2", "-ar", "48000", *ENCODE, str(tmp)]
            subprocess.run(cmd, capture_output=True)  # (errors at the broken end are expected)
            if not tmp.exists() or tmp.stat().st_size < 10_000 or needs_fix(tmp) not in (None, "cut short"):
                raise RuntimeError("nothing could be saved")
            tmp.replace(path)
            return True
        if why == "slow start":  # only the index is in the wrong place: quick, no quality loss
            cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(path), "-map", "0", "-c", "copy",
                   "-movflags", "+faststart", str(tmp)]
        else:
            cmd = ["ffmpeg", "-y", "-v", "error", "-fflags", "+genpts", "-i", str(path), "-map", "0:v:0", "-map", "0:a:0?",
                   "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2", "-ac", "2", "-ar", "48000", *ENCODE, str(tmp)]
        subprocess.run(cmd, check=True, capture_output=True)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
    return True


THUMBS = CLIPS_DIR / ".thumbs"


def thumbnail(name):
    """A small still picture for the clip card (so the page doesn't load every video at once)."""
    src = CLIPS_DIR / name
    out = THUMBS / (Path(name).stem + ".jpg")
    if out.exists() and out.stat().st_mtime >= src.stat().st_mtime:
        return out
    THUMBS.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name("." + out.name)
    for at in ("1.5", "0"):  # (a very short clip: the first frame)
        r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", at, "-i", str(src), "-frames:v", "1",
                            "-vf", "scale=480:-2", "-q:v", "4", "-f", "image2", str(tmp)], capture_output=True)
        if r.returncode == 0 and tmp.exists() and tmp.stat().st_size > 0:
            tmp.replace(out)
            return out
    tmp.unlink(missing_ok=True)
    return None


# even, phone-friendly loudness (what YouTube / TikTok aim for): quiet streamers come up, screams
# don't blast ears, nothing crackles
SOUND = ["-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", "48000"]


def cut(video, start, end, name):
    """Plain clip [start, end) seconds out of one video file."""
    CLIPS_DIR.mkdir(parents=True, exist_ok=True)
    out = CLIPS_DIR / f"{name}.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{start:.2f}", "-i", str(video),
                    "-t", f"{end - start:.2f}", *SOUND, *ENCODE, str(out)], check=True)
    return out


def cut_segments(segments, start, end, name):
    """Plain clip [start, end) seconds out of consecutive recorded live segments."""
    CLIPS_DIR.mkdir(parents=True, exist_ok=True)
    listing = CLIPS_DIR / f".{name}.txt"
    listing.write_text("".join(f"file '{Path(f).resolve().as_posix()}'\n" for f in segments))
    try:
        out = CLIPS_DIR / f"{name}.mp4"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
                        "-ss", f"{start:.2f}", "-t", f"{end - start:.2f}", *SOUND, *ENCODE, str(out)], check=True)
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
