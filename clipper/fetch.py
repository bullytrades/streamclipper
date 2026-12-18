"""Finding and downloading streamer videos with yt-dlp."""
import re
from pathlib import Path

import yt_dlp

from .store import DATA_DIR

DOWNLOAD_DIR = DATA_DIR / "downloads"


def youtube_channel(name):
    return f"https://www.youtube.com/channel/{name}" if re.fullmatch(r"UC[\w-]{22}", name) \
        else f"https://www.youtube.com/@{name}"


def channel_url(platform, name):
    if platform == "youtube":  # past livestreams first; latest_videos falls back to /videos
        return youtube_channel(name) + "/streams"
    return {
        "twitch": f"https://www.twitch.tv/{name}/videos?filter=archives&sort=time",
        "tiktok": f"https://www.tiktok.com/@{name}",
        "kick": f"https://kick.com/{name}/videos",
    }[platform]


def latest_videos(platform, name, limit=2):
    """Return [{'id','url','title'}] for the newest videos/VODs of a streamer."""
    opts = {"quiet": True, "no_warnings": True, "extract_flat": True, "playlistend": limit}
    with yt_dlp.YoutubeDL(opts) as ydl:
        try:
            info = ydl.extract_info(channel_url(platform, name), download=False)
        except yt_dlp.utils.DownloadError:
            if platform != "youtube":
                raise
            info = None
        if platform == "youtube" and not (info or {}).get("entries"):
            # channel has no past streams - use their normal uploads instead
            info = ydl.extract_info(youtube_channel(name) + "/videos", download=False)
    out = []
    for e in (info.get("entries") or [])[:limit]:
        url = e.get("url") or e.get("webpage_url")
        if not url:
            continue
        if platform == "twitch" and not url.startswith("http"):
            url = f"https://www.twitch.tv/videos/{url.lstrip('v')}"
        if platform == "youtube" and not url.startswith("http"):
            url = f"https://www.youtube.com/watch?v={url}"
        out.append({"id": f"{platform}:{e.get('id') or url}", "url": url, "title": e.get("title") or url})
    return out


def download(url, max_height=1080, log=print):
    """Download a video (plus Twitch chat replay when available). Returns (video_path, chat_path, info)."""
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    opts = {
        "quiet": True,
        "no_warnings": True,
        "outtmpl": str(DOWNLOAD_DIR / "%(extractor_key)s_%(id)s.%(ext)s"),
        "format": f"bv*[height<={max_height}]+ba/b[height<={max_height}]/b",
        "merge_output_format": "mp4",
        # Twitch VOD chat replay comes through as the 'rechat' subtitle track
        "writesubtitles": True,
        "subtitleslangs": ["rechat", "live_chat"],
        "progress_hooks": [_progress(log)],
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        video = Path(ydl.prepare_filename(info)).with_suffix(".mp4")
        if not video.exists():
            video = Path(ydl.prepare_filename(info))
    chat = None
    for sub in (info.get("requested_subtitles") or {}).values():
        if sub and sub.get("filepath") and Path(sub["filepath"]).exists():
            chat = Path(sub["filepath"])
    return video, chat, info


def _progress(log):
    state = {"last": -10}

    def hook(d):
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            if total:
                pct = int(d.get("downloaded_bytes", 0) * 100 / total)
                if pct >= state["last"] + 10:
                    state["last"] = pct
                    log(f"  downloading… {pct}%")
        elif d.get("status") == "finished":
            log("  download finished")
    return hook
