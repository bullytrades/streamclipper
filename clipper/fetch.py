"""Finding and downloading streamer videos with yt-dlp."""
import os
import re
import shutil
from pathlib import Path

import yt_dlp

from .store import DATA_DIR

DOWNLOAD_DIR = DATA_DIR / "downloads"
COOKIES_FILE = DATA_DIR / "youtube_cookies.txt"
# Render "Secret Files" live here and survive restarts
SECRET_COOKIES = Path("/etc/secrets/youtube_cookies.txt")
LONG_STREAM = 4 * 3600  # skip YouTube chat replay above this (downloading it takes ages)
REST_SECONDS = 2 * 3600  # after a "prove you're not a bot": no background YouTube lookups for this long
YT = {"rest_until": 0.0}


def is_bot_check(err):
    s = str(err)
    return ("confirm you" in s and "bot" in s) or "Sign in to confirm" in s


def note_youtube_error(err):
    """YouTube thinks we're a bot: stop StreamClipper's own background YouTube lookups for a while,
    so the clips you ask for get through."""
    import time
    if is_bot_check(err):
        YT["rest_until"] = time.time() + REST_SECONDS


def youtube_resting():
    import time
    return time.time() < YT["rest_until"]


def check_youtube_background():
    """Call before a background (not user-asked) YouTube lookup."""
    if youtube_resting():
        raise RuntimeError("YouTube asked for a bot check - background YouTube checks are paused for a while")


def cookies_path():
    for p in (os.environ.get("YT_COOKIES"), SECRET_COOKIES, COOKIES_FILE):
        if p and Path(p).is_file() and Path(p).stat().st_size > 0:
            return Path(p)
    return None


def _js_runtimes():
    """YouTube needs a JavaScript engine. 'deno' comes from requirements.txt; node works too."""
    found = {}
    try:
        import deno
        found["deno"] = {"path": deno.find_deno_bin()}
    except Exception:  # noqa: BLE001 - package missing or binary not found
        if shutil.which("deno"):
            found["deno"] = {}
    if shutil.which("node"):
        found["node"] = {}
    return found


def base_opts(**extra):
    """yt-dlp options every request uses (quiet, JS engine for YouTube, cookies if added)."""
    opts = {"quiet": True, "no_warnings": True, "noprogress": True}
    rt = _js_runtimes()
    if rt:
        opts["js_runtimes"] = rt
    cookies = cookies_path()
    if cookies:
        # yt-dlp may rewrite the cookie file, so give it a copy and keep the original safe
        work = DATA_DIR / ".cookies_in_use.txt"
        try:
            shutil.copyfile(cookies, work)
            opts["cookiefile"] = str(work)
        except OSError:
            pass
    opts.update(extra)
    return opts


_upgrade = {"t": 0.0}


def upgrade_downloader(log=print):
    """PC: YouTube keeps changing and blocks old downloaders (403). Get the newest one in the background
    (at most twice a day); it's used from the next restart / ⬆ Update."""
    import subprocess
    import sys
    import threading
    import time
    if os.environ.get("HOSTED") or time.time() - _upgrade["t"] < 12 * 3600:
        return
    _upgrade["t"] = time.time()
    py = Path(sys.executable)
    if py.name.lower() == "pythonw.exe":
        py = py.with_name("python.exe")
    flags = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}

    def run():
        r = subprocess.run([str(py), "-m", "pip", "install", "-q", "-U", "yt-dlp[default,curl-cffi]"],
                           capture_output=True, **flags)
        log("  📦 got the newest YouTube downloader - close StreamClipper (⏻ Quit) and open it again, then retry"
            if r.returncode == 0 else "  ⚠ couldn't update the YouTube downloader")
    threading.Thread(target=run, daemon=True).start()


def explain(err):
    """Turn common yt-dlp errors into plain English."""
    msg = str(err)
    if is_bot_check(msg):
        if os.environ.get("HOSTED"):
            return ("YouTube is asking this server to prove it's not a bot. Add YouTube cookies in Settings "
                    "(see README), or use StreamClipper on your PC.")
        return ("YouTube is asking this PC to prove it's not a bot (too many YouTube requests). StreamClipper paused "
                "its own background YouTube checks for 2 hours so your clips get through - try again in a bit. "
                "If it keeps happening: add YouTube cookies in Settings (steps in README).")
    if "HTTP Error 403" in msg or "403: Forbidden" in msg:
        return ("YouTube blocked the download (403). StreamClipper tried 4 different ways and is now getting the newest "
                "YouTube downloader. Click ⏻ Quit, open StreamClipper again, and retry. If it still happens, YouTube "
                "has flagged your connection for a while (try again in a few hours, or add YouTube cookies in Settings).")
    if "JavaScript runtime" in msg or "n challenge" in msg or "js-runtimes" in msg:
        return "YouTube needs the 'deno' helper - run: pip install -r requirements.txt"
    if "Private video" in msg or "members-only" in msg.lower():
        return "That video is private or members-only."
    if "is not available" in msg or "Video unavailable" in msg:
        return "That video isn't available (deleted, private, or blocked in this country)."
    if "Unsupported URL" in msg:
        return "That link isn't a video link StreamClipper understands."
    return re.sub(r"^ERROR:\s*", "", msg)[:300]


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
    opts = base_opts(extract_flat=True, playlistend=limit)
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


def download(url, max_height=None, log=print):
    """Download a video (plus chat replay when available). Returns (video_path, chat_path, info)."""
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    if max_height is None:  # smaller files on a small online server
        max_height = 720 if os.environ.get("HOSTED") else 1080
    try:
        with yt_dlp.YoutubeDL(base_opts()) as probe:
            info = probe.extract_info(url, download=False)
    except yt_dlp.utils.DownloadError as e:
        note_youtube_error(e)
        raise
    langs = ["rechat", "live_chat"]  # Twitch VOD chat = 'rechat', YouTube stream replay chat = 'live_chat'
    if "live_chat" in (info.get("subtitles") or {}) and (info.get("duration") or 0) > LONG_STREAM:
        log("  stream is very long - skipping its chat replay (audio still finds the moments)")
        langs = ["rechat"]
    opts = base_opts(
        outtmpl=str(DOWNLOAD_DIR / "%(extractor_key)s_%(id)s.%(ext)s"),
        format=f"bv*[height<={max_height}]+ba/b[height<={max_height}]/b",
        merge_output_format="mp4",
        writesubtitles=True,
        subtitleslangs=langs,
        progress_hooks=[_progress(log)],
    )
    is_yt = "youtube" in (info.get("extractor_key") or "").lower()
    # YouTube sometimes answers "403 Forbidden" for one way of downloading and not another:
    # try the next way (other YouTube apps' video links), then the newest downloader
    tries = [None] + ([{"youtube": {"player_client": c}} for c in (["tv", "web_safari"], ["mweb"], ["web_embedded", "tv_simply"])]
                      if is_yt else [])
    for n, args in enumerate(tries):
        try:
            if args is None:
                with yt_dlp.YoutubeDL(opts) as ydl:
                    info = ydl.process_ie_result(info, download=True)
                    video = Path(ydl.prepare_filename(info)).with_suffix(".mp4")
                    if not video.exists():
                        video = Path(ydl.prepare_filename(info))
            else:
                with yt_dlp.YoutubeDL({**opts, "extractor_args": args}) as ydl:
                    info = ydl.extract_info(url, download=True)
                    video = Path(ydl.prepare_filename(info)).with_suffix(".mp4")
                    if not video.exists():
                        video = Path(ydl.prepare_filename(info))
            break
        except yt_dlp.utils.DownloadError as e:
            note_youtube_error(e)
            if "403" not in str(e) or n == len(tries) - 1:
                if "403" in str(e):
                    upgrade_downloader(log)
                raise
            log("  YouTube blocked that download (403) - trying another way…")
            for part in DOWNLOAD_DIR.glob("*.part"):
                part.unlink(missing_ok=True)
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
