"""Cutting clips out of a video with ffmpeg."""
import subprocess
from pathlib import Path

from .store import DATA_DIR

CLIPS_DIR = DATA_DIR / "clips"

# 9:16 layout: the full frame centered on top of a blurred, zoomed copy of itself
VERTICAL_FILTER = (
    "[0:v]split=2[bg][fg];"
    "[bg]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=20:2[bgb];"
    "[fg]scale=1080:-2[fgs];"
    "[bgb][fgs]overlay=(W-w)/2:(H-h)/2[v]"
)


def cut(video, start, end, name, vertical=False):
    CLIPS_DIR.mkdir(parents=True, exist_ok=True)
    out = CLIPS_DIR / f"{name}{'_vertical' if vertical else ''}.mp4"
    cmd = ["ffmpeg", "-y", "-v", "error", "-ss", f"{start:.2f}", "-i", str(video),
           "-t", f"{end - start:.2f}"]
    if vertical:
        cmd += ["-filter_complex", VERTICAL_FILTER, "-map", "[v]", "-map", "0:a?"]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out)]
    subprocess.run(cmd, check=True)
    return out


def cut_segments(segments, start, end, name, vertical=False):
    """Cut [start, end) seconds out of a list of consecutive recorded segment files."""
    CLIPS_DIR.mkdir(parents=True, exist_ok=True)
    listing = CLIPS_DIR / f".{name}.txt"
    listing.write_text("".join(f"file '{Path(f).resolve()}'\n" for f in segments))
    try:
        out = CLIPS_DIR / f"{name}{'_vertical' if vertical else ''}.mp4"
        cmd = ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
               "-ss", f"{start:.2f}", "-t", f"{end - start:.2f}"]
        if vertical:
            cmd += ["-filter_complex", VERTICAL_FILTER, "-map", "[v]", "-map", "0:a?"]
        cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out)]
        subprocess.run(cmd, check=True)
        return out
    finally:
        listing.unlink(missing_ok=True)
