"""Live stream clipping (TikTok LIVE, Twitch and Kick).

For every saved streamer a watcher thread:
  1. checks every few minutes whether they are live,
  2. records the stream with ffmpeg into short segments,
  3. listens to live chat (Twitch IRC; TikTok via the optional TikTokLive package),
  4. scores each new segment as it finishes against a rolling few-minute buffer
     and cuts any highlight right away, so clips show up while the stream is still going.
Old segments are deleted as it goes, so disk use stays small however long the stream runs.
"""
import asyncio
import re
import shutil
import socket
import subprocess
import threading
import time
from collections import defaultdict, deque
from datetime import datetime

import numpy as np
import yt_dlp

from . import detect, gameplay, smartcut, store
from .cut import cut_segments, finish
from .store import DATA_DIR

LIVE_DIR = DATA_DIR / "live"
SEGMENT_SECONDS = 30
BUFFER_SECONDS = 240  # audio/video kept around the newest segment for context


def live_url(platform, name):
    if platform == "youtube":
        from .fetch import youtube_channel
        return youtube_channel(name) + "/live"
    return {
        "twitch": f"https://www.twitch.tv/{name}",
        "tiktok": f"https://www.tiktok.com/@{name}/live",
        "kick": f"https://kick.com/{name}",
    }[platform]


class _Quiet:
    def debug(self, msg): pass
    def info(self, msg): pass
    def warning(self, msg): pass
    def error(self, msg): pass


def get_stream(platform, name):
    """Return {'url','headers','title'} if the streamer is live right now, else None."""
    from .fetch import base_opts, note_youtube_error
    opts = base_opts(format="best", noplaylist=True,
                     logger=_Quiet())  # offline streamers raise errors; don't spam the console
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(live_url(platform, name), download=False)
    except yt_dlp.utils.DownloadError as e:
        note_youtube_error(e)  # (a bot check pauses the background YouTube lookups, so this gets through)
        return None  # offline (or temporarily unreachable) - try again later
    if info.get("live_status") not in (None, "is_live") or not info.get("url"):
        return None
    return {"url": info["url"], "headers": info.get("http_headers") or {},
            "title": info.get("description") or info.get("title") or "live",
            "category": next(iter(info.get("categories") or []), None)}


def _blocked_hint(platform):
    import os
    if os.environ.get("HOSTED") and platform in ("tiktok", "kick", "youtube"):
        nice = {"tiktok": "TikTok", "kick": "Kick", "youtube": "YouTube"}[platform]
        return f"{nice} usually blocks online servers like this one - run StreamClipper on your PC to clip {nice} lives."
    return "If this keeps happening, update the downloader: pip install -U yt-dlp."


# ----------------------------------------------------------------------------- chat

class ChatCollector:
    """Chat reaction weight per wall-clock second."""

    def __init__(self):
        self._w = defaultdict(float)
        self._lock = threading.Lock()
        self.connected = False
        self.warned = False

    def add(self, msg="", weight=None):
        with self._lock:
            self._w[int(time.time())] += detect.chat_weight(msg) if weight is None else weight

    def series(self, wall_start, n):
        base = int(wall_start)
        with self._lock:
            return np.array([self._w.get(base + i, 0.0) for i in range(n)])

    def prune(self, wall_before):
        with self._lock:
            for k in [k for k in self._w if k < wall_before]:
                del self._w[k]


def _twitch_chat(channel, col, stop, log):
    """Anonymous read-only Twitch IRC connection (no account needed)."""
    channel = channel.lower()
    while not stop.is_set():
        try:
            with socket.create_connection(("irc.chat.twitch.tv", 6667), timeout=10) as s:
                s.sendall(f"PASS SCHMOOPIIE\r\nNICK justinfan{int(time.time()) % 100000}\r\n"
                          f"JOIN #{channel}\r\n".encode())
                col.connected = True
                buf = b""
                while not stop.is_set():
                    try:
                        data = s.recv(4096)
                    except socket.timeout:
                        continue
                    if not data:
                        break
                    buf += data
                    *lines, buf = buf.split(b"\r\n")
                    for line in lines:
                        text = line.decode("utf-8", "ignore")
                        if text.startswith("PING"):
                            s.sendall(b"PONG :tmi.twitch.tv\r\n")
                        elif " PRIVMSG " in text:
                            col.add(text.split(" :", 1)[-1])
        except OSError as e:
            if not col.warned:
                log(f"  [{channel}] Twitch chat unavailable ({e}) - retrying quietly, clipping from audio meanwhile")
                col.warned = True
        col.connected = False
        stop.wait(5)


KICK_PUSHER = "wss://ws-us2.pusher.com/app/32cbd69e4b950bf97679?protocol=7&client=js&version=8.4.0&flash=false"


def kick_json(url):
    """GET a kick.com API url as JSON (through yt-dlp, which can look like a real browser to Kick)."""
    import json as _json
    from yt_dlp.networking import Request
    from .fetch import base_opts
    with yt_dlp.YoutubeDL(base_opts(logger=_Quiet())) as ydl:
        ext = {}
        try:
            from yt_dlp.networking.impersonate import ImpersonateTarget
            if ydl._get_available_impersonate_targets():
                ext = {"impersonate": ImpersonateTarget("chrome")}
        except Exception:  # noqa: BLE001 - older yt-dlp / no curl_cffi: plain request
            pass
        with ydl.urlopen(Request(url, headers={"Accept": "application/json"}, extensions=ext)) as r:
            return _json.loads(r.read().decode("utf-8", "ignore"))


def _kick_chat(channel, col, stop, log):
    """Kick live chat: Kick sends chat through Pusher (a websocket); reading it needs no account."""
    import json as _json
    try:
        from websockets.sync.client import connect
    except ImportError:
        log(f"  [{channel}] Kick chat off (needs the 'websockets' package - click ⬆ Update) - audio only")
        return
    room = None
    while not stop.is_set():
        try:
            if room is None:
                room = (kick_json(f"https://kick.com/api/v2/channels/{channel.lower()}").get("chatroom") or {}).get("id")
                if not room:
                    raise OSError("no chatroom id")
            with connect(KICK_PUSHER, open_timeout=15, close_timeout=3) as ws:
                ws.send(_json.dumps({"event": "pusher:subscribe",
                                     "data": {"auth": "", "channel": f"chatrooms.{room}.v2"}}))
                col.connected = True
                while not stop.is_set():
                    try:
                        raw = ws.recv(timeout=5)
                    except TimeoutError:
                        continue
                    msg = _json.loads(raw)
                    ev = msg.get("event", "")
                    if ev == "pusher:ping":
                        ws.send(_json.dumps({"event": "pusher:pong", "data": {}}))
                    elif ev.endswith("ChatMessageEvent"):
                        data = msg.get("data")
                        data = _json.loads(data) if isinstance(data, str) else (data or {})
                        # emotes arrive as [emote:123:KEKW] - the name is what counts
                        col.add(re.sub(r"\[emote:\d+:([^\]]+)\]", r" \1 ", data.get("content") or ""))
        except Exception as e:  # noqa: BLE001 - chat is a bonus; the audio keeps clipping
            if type(e).__name__ == "ConnectionClosedOK":
                pass  # Kick closed it normally: just reconnect
            elif not col.warned:
                log(f"  [{channel}] Kick chat unavailable ({str(e)[:100]}) - retrying quietly, clipping from audio meanwhile")
                col.warned = True
        col.connected = False
        stop.wait(10)


_chat_warned = set()


def _tiktok_chat(name, col, stop, log):
    """TikTok LIVE comments, gifts and likes via the optional TikTokLive package."""
    try:
        from TikTokLive import TikTokLiveClient
        from TikTokLive.events import CommentEvent, GiftEvent, LikeEvent
    except ImportError:
        log(f"  [{name}] TikTok chat off (pip install TikTokLive to use comments too) - audio only")
        return

    async def on_comment(e):
        col.add(getattr(e, "comment", "") or "")

    async def on_gift(e):
        col.add(weight=3.0)

    async def on_like(e):
        col.add(weight=min(float(getattr(e, "count", 1) or 1), 15) * 0.1)

    async def main():
        client = TikTokLiveClient(unique_id=f"@{name}")
        client.add_listener(CommentEvent, on_comment)
        client.add_listener(GiftEvent, on_gift)
        client.add_listener(LikeEvent, on_like)
        task = asyncio.create_task(client.connect())
        col.connected = True
        while not stop.is_set() and not task.done():
            await asyncio.sleep(1)
        if not task.done():
            await client.disconnect()
        try:
            await task
        except Exception as e:  # noqa: BLE001 - library raises many kinds
            if not stop.is_set() and name not in _chat_warned:
                _chat_warned.add(name)
                if "BLOCKED" in str(e).upper():
                    log(f"  [{name}] TikTok blocked live chat for this device/server - clipping from audio only")
                else:
                    log(f"  [{name}] TikTok chat unavailable ({str(e)[:120]}) - clipping from audio only")
        col.connected = False

    try:
        asyncio.run(main())
    except Exception as e:  # noqa: BLE001
        log(f"  [{name}] TikTok chat unavailable ({e}) - audio only")


def start_chat(platform, name, stop, log):
    col = ChatCollector()
    target = {"twitch": _twitch_chat, "tiktok": _tiktok_chat, "kick": _kick_chat}.get(platform)
    if target:
        threading.Thread(target=target, args=(name, col, stop, log), daemon=True).start()
    return col


# ----------------------------------------------------------------------------- recorder

class HlsRecorder(threading.Thread):
    """Records an HLS live (Twitch, Kick) by fetching the 2-second pieces itself and joining them
    into ~30 s files. A dropped connection only means that one piece is fetched again - ffmpeg's own
    reader can hang for good on Windows when Twitch resets the connection (error -10054).
    Looks like a Popen to the code that uses it: poll(), wait(), terminate(), kill()."""

    def __init__(self, url, headers, pattern, errlog):
        super().__init__(daemon=True)
        self.url, self.headers, self.pattern, self.errlog = url, dict(headers or {}), pattern, errlog
        self.headers.setdefault("User-Agent", "Mozilla/5.0")
        self.halt = threading.Event()
        self.code = None
        self.start()

    def _get(self, url, tries=4):
        import urllib.request
        last = None
        for i in range(tries):
            if self.halt.is_set():
                return None
            try:
                req = urllib.request.Request(url, headers=self.headers)
                with urllib.request.urlopen(req, timeout=15) as r:
                    return r.read()
            except Exception as e:  # noqa: BLE001 - reset / timeout / 5xx: try again
                last = e
                if getattr(e, "code", 0) in (403, 404, 410):
                    break  # gone (stream ended or the link expired)
                self.halt.wait(min(4, 0.5 * 2 ** i))
        self.errlog.write(f"fetch failed: {str(last)[:200]}\n")
        self.errlog.flush()
        raise last

    def run(self):
        from urllib.parse import urljoin
        done, piece, out, length, misses = set(), 0, None, 0.0, 0
        init, init_uri = None, None  # fMP4 streams (Twitch "Enhanced Broadcasting"): every file starts with this header
        try:
            while not self.halt.is_set():
                t = time.time()
                try:
                    text = self._get(self.url).decode("utf-8", "ignore")
                    misses = 0
                except Exception as e:  # noqa: BLE001
                    misses += 1
                    if getattr(e, "code", 0) in (403, 404, 410) or misses >= 8:
                        break  # the stream is over (or unreachable for a while): let the caller check
                    continue
                seq, dur, new_part = 0, 2.0, False
                for line in text.splitlines():
                    line = line.strip()
                    if line.startswith("#EXT-X-MEDIA-SEQUENCE:"):
                        seq = int(line.split(":", 1)[1] or 0)
                    elif line.startswith("#EXTINF:"):
                        try:
                            dur = float(line[8:].split(",")[0])
                        except ValueError:
                            dur = 2.0
                    elif line.startswith("#EXT-X-MAP:"):
                        m = re.search(r'URI="([^"]+)"', line)
                        if m and m.group(1) != init_uri:
                            try:
                                init, init_uri = self._get(urljoin(self.url, m.group(1))), m.group(1)
                            except Exception:  # noqa: BLE001 - try again on the next playlist
                                init, init_uri = None, None
                            new_part = True  # a new header = a new file
                    elif line.startswith("#EXT-X-DISCONTINUITY"):
                        new_part = True  # e.g. an ad starts/ends: begin a new file so timestamps stay clean
                    elif line and not line.startswith("#"):
                        if seq not in done:
                            done.add(seq)
                            try:
                                data = self._get(urljoin(self.url, line))
                            except Exception:  # noqa: BLE001 - lost this one piece, keep going
                                data = None
                            if data and data[4:8] in (b"moof", b"styp", b"sidx", b"emsg", b"prft") and init is None:
                                data = None  # an fMP4 piece without its header can't be read: skip until we have it
                            if data:
                                if out is not None and (length >= SEGMENT_SECONDS or (new_part and length > 0)):
                                    out.close()
                                    out, piece, length = None, piece + 1, 0.0
                                if out is None:
                                    out = open(self.pattern % piece, "wb")  # (ffmpeg reads fMP4 inside .ts fine: it looks at the data)
                                    if init:
                                        out.write(init)
                                out.write(data)
                                length += dur
                            new_part = False
                        seq += 1
                if "#EXT-X-ENDLIST" in text:
                    break
                self.halt.wait(max(0.5, 2 - (time.time() - t)))
        finally:
            if out is not None:
                out.close()
            self.code = 0

    # Popen-like
    def poll(self):
        return self.code if not self.is_alive() else None

    def wait(self, timeout=None):
        self.join(timeout)
        if self.is_alive():
            raise subprocess.TimeoutExpired("hls", timeout)
        return self.code

    def terminate(self):
        self.halt.set()

    kill = terminate


class LiveWatcher(threading.Thread):
    def __init__(self, platform, name, log=print):
        super().__init__(daemon=True)
        self.platform, self.name, self.log = platform, name, log
        self.who = f"{platform}/{name}"
        self.slug = re.sub(r"\W+", "_", self.who)
        self.stop_event = threading.Event()
        self.status = "starting"
        self.clips_made = 0

    def stop(self):
        if self.status == "recording" and not self.stop_event.is_set():
            self.status = "finishing clips"
            self.log(f"⏹ [{self.who}] stopped - making clips from what was recorded. "
                     "This takes a few minutes: keep StreamClipper open…")
        self.stop_event.set()

    def run(self):
        fails = 0
        while not self.stop_event.is_set():
            if self.platform == "youtube":  # YouTube blocks computers that ask too often: its own (slow) schedule
                yt = str(store.load()["settings"].get("youtube_live_check", "5h"))
                if yt == "off":
                    self.status = "YouTube live checks off"
                    self.stop_event.wait(300)
                    continue
                wait = {"5h": 5 * 3600, "1h": 3600}.get(yt, 0) - (time.time() - getattr(self, "yt_checked", 0))
                if wait > 0:
                    self.status = "offline"
                    self.stop_event.wait(min(wait, 300))
                    continue
                self.yt_checked = time.time()
            self.status = "checking"
            stream = get_stream(self.platform, self.name)
            if not stream:
                self.status = "offline"
                minutes = float(store.load()["settings"]["live_check_minutes"])
                if self.platform == "youtube":
                    from .fetch import youtube_resting
                    if youtube_resting():  # YouTube asked for a bot check: ask it much less for a while
                        minutes = max(minutes, 10)
                self.stop_event.wait(max(0.5, minutes) * 60)
                continue
            if fails == 0:
                self.log(f"🔴 {self.who} is LIVE - recording")
            try:
                recorded, reason = self._record(stream)
            except Exception as e:  # noqa: BLE001 - keep the watcher alive
                recorded, reason = 0, str(e)
                if self.stop_event.is_set():
                    self.log(f"❌ [{self.who}] stopping failed: {reason[:200]}")
            if self.stop_event.is_set():
                n = getattr(self, "session_clips", 0)
                if n:
                    self.log(f"✅ [{self.who}] done - {n} clip(s) from this live are in your clip list, ready to post")
                elif recorded < SEGMENT_SECONDS:
                    self.log(f"⏹ [{self.who}] stopped after {recorded}s - too short to clip (record at least 1 minute)")
                else:
                    self.log(f"⏹ [{self.who}] done - nothing clippable in the last few minutes")
                break
            if recorded < SEGMENT_SECONDS:
                fails += 1
                wait = min(600, 60 * 2 ** (fails - 1))
                if fails == 1 or fails % 5 == 0:
                    self.log(f"⚠️ {self.who}: couldn't record the live stream ({reason or 'no video received'}). "
                             + _blocked_hint(self.platform) + f" Retrying every few minutes.")
                self.status = "can't record"
                self.stop_event.wait(wait)
                continue
            fails = 0
            self.log(f"⚫ {self.who} stream ended after {recorded // 60} min - "
                     f"{self.session_clips} clip(s) made. Watching for next live.")
        self.status = "stopped"

    # -- one live session ---------------------------------------------------
    def _record(self, stream):
        session = LIVE_DIR / self.slug / datetime.now().strftime("%Y%m%d_%H%M%S")
        session.mkdir(parents=True, exist_ok=True)
        errlog = open(session / "ffmpeg.log", "w+", encoding="utf-8", errors="replace")
        part = 0

        def start(stream):
            errlog.write(f"--- part {part} at {datetime.now():%H:%M:%S}\n")
            errlog.flush()
            if ".m3u8" in stream["url"]:
                return HlsRecorder(stream["url"], stream["headers"], str(session / f"p{part:03d}_%05d.ts"), errlog)
            cmd = ["ffmpeg", "-v", "error", "-reconnect", "1", "-reconnect_streamed", "1",
                   "-reconnect_delay_max", "5"]
            if stream["headers"]:
                cmd += ["-headers", "".join(f"{k}: {v}\r\n" for k, v in stream["headers"].items())]
            cmd += ["-i", stream["url"], "-map", "0:v?", "-map", "0:a?", "-c", "copy",
                    "-f", "segment", "-segment_format", "matroska", "-segment_time", str(SEGMENT_SECONDS),
                    "-reset_timestamps", "1", str(session / f"p{part:03d}_%05d.mkv")]
            return subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=errlog)

        def last_error():
            errlog.flush()
            errlog.seek(0)
            lines = [ln.strip() for ln in errlog.read().splitlines() if ln.strip() and not ln.startswith("---")]
            errlog.seek(0, 2)
            return lines[-1][:160] if lines else ""

        def stop_ffmpeg(proc):
            if isinstance(proc, HlsRecorder):
                proc.terminate()
                proc.join(30)
                return
            try:  # ask ffmpeg to finish the file properly ("q"), so the last piece isn't broken
                proc.stdin.write(b"q")
                proc.stdin.close()
                proc.wait(15)
            except (OSError, ValueError, subprocess.TimeoutExpired):
                proc.terminate()
                try:
                    proc.wait(10)
                except subprocess.TimeoutExpired:
                    proc.kill()

        proc = start(stream)
        self.session_clips = 0
        next_update = 5 * 60
        self.t0 = time.time()
        self.last_clip = self.t0     # wall time of the last clip (or the start)
        chat_stop = threading.Event()
        self.chat = start_chat(self.platform, self.name, chat_stop, self.log)
        self.buf = deque()           # (path, start_second, loudness array)
        self.total = 0               # seconds of stream processed so far
        self.scanned_upto = 0        # stream second up to which peaks were considered
        self.peaks = []              # absolute peak seconds already clipped
        self.ranges = []             # (start, end) of clips already made, absolute seconds
        self.recent = deque()        # wall times of clips, for the per-hour cap
        self.title = stream["title"]
        self.game_log = []           # (wall time, True/False/None) - is it gameplay of the loadout's game?
        self.category = None
        self._check_category(stream.get("category"))
        self.next_cat_check = time.time() + 90
        self.status = "recording"
        seg = lambda i: session / f"p{part:03d}_{i:05d}.{'ts' if isinstance(proc, HlsRecorder) else 'mkv'}"  # noqa: E731
        k = 0
        progress = time.time()       # last time a finished piece came in
        drops = 0                    # recorder restarts in a row without any new video
        hiccups = 0                  # recorder restarts this live, for the Activity box
        stuck = False
        try:
            while True:
                if seg(k + 1).exists() or (proc.poll() is not None and seg(k).exists()):
                    self._add_segment(seg(k))
                    k += 1
                    progress, drops = time.time(), 0
                    if self.total >= next_update:
                        self.log(f"  [{self.who}] recording… {self.total // 60} min in, "
                                 f"{self.session_clips} clip(s) so far")
                        next_update += 10 * 60
                    continue
                if proc.poll() is not None:
                    if self.stop_event.is_set():
                        break
                    # the recorder quit (or was restarted): carry on in the same session if still live
                    why = "the piece never closed" if stuck else (last_error() or "connection dropped")
                    stuck = False
                    drops += 1
                    again = get_stream(self.platform, self.name) if drops <= 6 else None
                    if not again:
                        if drops > 6:
                            self.log(f"⚠️ [{self.who}] recording keeps failing ({why}) - giving up on this live")
                        break
                    hiccups += 1
                    if hiccups == 1 or hiccups % 10 == 0:
                        self.log(f"  [{self.who}] recording hiccup ({why}) - reconnecting, the clips so far are kept"
                                 + (f" ({hiccups} so far)" if hiccups > 1 else ""))
                    self.stop_event.wait(min(30, 3 * drops))
                    if self.stop_event.is_set():
                        break
                    part, k = part + 1, 0
                    proc = start(again)
                    progress = time.time()
                    continue
                if self.stop_event.is_set():
                    stop_ffmpeg(proc)
                    continue
                if time.time() - progress > SEGMENT_SECONDS * 4:
                    # running but no finished piece for 2 minutes: stuck (e.g. timestamps jumped after an
                    # ad break) - restart the recorder; what it already saved is still used
                    stuck = True
                    stop_ffmpeg(proc)
                    continue
                if time.time() >= self.next_cat_check:
                    self.next_cat_check = time.time() + 90
                    self._check_category()
                time.sleep(2)
            try:
                self._evaluate(final=True)
            except Exception as e:  # noqa: BLE001 - say so instead of failing silently
                self.log(f"❌ [{self.who}] couldn't make the last clips: {str(e)[:200]}")
            return self.total, last_error()
        finally:
            if proc.poll() is None:
                proc.kill()
                if isinstance(proc, HlsRecorder):
                    proc.join(30)
            chat_stop.set()
            try:  # keep the recorder's messages of the last live, to see what went wrong if it did
                errlog.flush()
                shutil.copy(session / "ffmpeg.log", DATA_DIR / "last_live_recorder.log")
            except OSError:
                pass
            errlog.close()
            shutil.rmtree(session, ignore_errors=True)

    def _check_category(self, category=None):
        """Note what the streamer is streaming now, so off-game parts (Just Chatting...) aren't clipped."""
        s = store.load()["settings"]
        if self.platform == "twitch":
            category = gameplay.twitch_category(self.name) or category
        elif self.platform == "kick" and category is None and self.game_log:
            stream = get_stream(self.platform, self.name)  # Kick says it in the stream info
            category = stream and stream.get("category")
        elif self.platform not in ("twitch", "kick"):
            # YouTube / TikTok only say "Gaming", "Entertainment"... - never which game, so don't judge by it
            category = None
        if not category:
            if not self.game_log:
                self.game_log.append((time.time(), None))
            return
        ok = gameplay.category_ok(category, s) if s.get("gameplay_only", True) else True
        if category != self.category:
            if ok is False:
                self.log(f"  💬 [{self.who}] is in \"{category}\" - not clipping until they play your game")
            elif self.category is not None or ok:
                self.log(f"  🎮 [{self.who}] is playing \"{category}\" - clipping")
        self.category = category
        self.game_log.append((time.time(), ok))

    def _game_mask(self, buf_start, n):
        """Per-second True/False over the buffer: was it gameplay? None when it's not known at all."""
        if not self.game_log or all(ok is None for _, ok in self.game_log):
            return None
        walls = self.t0 + buf_start + np.arange(n)
        times = np.array([t for t, _ in self.game_log])
        oks = np.array([ok is not False for _, ok in self.game_log])
        idx = np.searchsorted(times, walls, side="right") - 1
        return np.where(idx >= 0, oks[np.clip(idx, 0, None)], oks[0])

    def _add_segment(self, path):
        try:
            loud, hits = detect.audio_features(path) if path.stat().st_size > 0 else (np.zeros(0), np.zeros(0))
        except (subprocess.CalledProcessError, OSError) as e:
            loud, hits = np.zeros(0), np.zeros(0)  # unreadable piece (cut off mid-write) - skip it, keep the rest
            err = (getattr(e, "stderr", b"") or b"").decode("utf-8", "ignore").strip().splitlines()
            self.bad_pieces = getattr(self, "bad_pieces", 0) + 1
            if self.bad_pieces in (1, 10, 100):
                self.log(f"  ⚠️ [{self.who}] couldn't read a recorded piece ({(err or [str(e)])[-1][:150]})")
        if len(loud) == 0 and path.stat().st_size > 1_000_000 and getattr(self, "bad_pieces", 0) == 0:
            self.bad_pieces = 1
            self.log(f"  ⚠️ [{self.who}] the recording has no sound, so it can't find loud moments")
        if len(loud) == 0:
            path.unlink(missing_ok=True)
            return
        self.buf.append((path, self.total, loud, hits))
        # keep enough behind the newest second for the longest fight clip
        keep = max(BUFFER_SECONDS, int(store.load()["settings"].get("action_max_seconds", 180)) + 150)
        self.total += len(loud)
        while len(self.buf) > 1 and self.total - self.buf[0][1] - len(self.buf[0][2]) >= keep:
            old, *_ = self.buf.popleft()
            old.unlink(missing_ok=True)
        self.chat.prune(self.t0 + self.buf[0][1] - 60)
        self._evaluate()

    def _evaluate(self, final=False):
        if not self.buf:
            return
        s = store.load()["settings"]
        before, after = int(s["clip_before"]), int(s["clip_after"])
        now = time.time()
        while self.recent and now - self.recent[0] > 3600:
            self.recent.popleft()
        allowed = int(s["live_clips_per_hour"]) - len(self.recent)

        buf_start = self.buf[0][1]
        loud = np.concatenate([b[2] for b in self.buf])
        chat = self.chat.series(self.t0 + buf_start, len(loud))
        action = detect.action_level(loud, np.concatenate([b[3] for b in self.buf]))
        score, audio_z, chat_z = detect.score_series(loud, chat, s["chat_weight"], action)
        action_max = int(s.get("action_max_seconds", 180))
        only_game = bool(s.get("gameplay_only", True))
        mask = self._game_mask(buf_start, len(loud)) if only_game else None
        if mask is not None:
            score = np.where(mask, score, detect.NEVER)
        # only look at seconds not checked before, and leave room for the post-peak part
        lo = self.scanned_upto - buf_start
        hi = len(loud) if final else len(loud) - after
        # chill streams rarely get "loud enough": the longer it goes without a clip, the lower the bar
        sens, quiet = float(s["sensitivity"]), (now - self.last_clip) / 60
        if quiet >= 20:
            sens *= 0.4
        elif quiet >= 10:
            sens *= 0.65
        count = allowed
        if final and self.session_clips == 0:
            # the stream ended (or you pressed stop) with nothing clipped yet: take the best moment we still have
            lo, sens, count = 0, -99, min(allowed, 2)
        if hi <= lo:
            return
        self.scanned_upto = buf_start + hi
        if allowed <= 0:
            return
        taken = [p - buf_start for p in self.peaks]
        moments = detect.pick_moments(score, audio_z, chat_z, count, before, after,
                                      sens, lo=lo, hi=hi, taken=taken, loud=loud,
                                      action=action, action_max=action_max)
        files = [b[0] for b in self.buf]
        stamp = datetime.fromtimestamp(self.t0).strftime("%Y-%m-%d %H:%M")
        made = []
        for m in moments:
            if (not final and action is not None and m["end"] >= len(loud) - 2
                    and float(action[-detect.CALM_END:].max()) >= 0.8 and m["end"] - m["start"] < action_max):
                # the fight / chase is still going: wait for it to end, then clip the whole thing
                self.scanned_upto = min(self.scanned_upto, buf_start + m["start"])
                break
            abs_peak = buf_start + m["peak"]
            a, b = buf_start + m["start"], buf_start + m["end"]
            if any(s0 <= abs_peak <= e0 for s0, e0 in self.ranges):
                self.peaks.append(abs_peak)  # already in a clip: no repeats
                continue
            for s0, e0 in self.ranges:  # never repeat part of an earlier clip
                if s0 <= a < e0:
                    a = e0
                if s0 < b <= e0:
                    b = s0
            if b - a < 10:
                self.peaks.append(abs_peak)
                continue
            m = {**m, "start": a - buf_start, "end": b - buf_start}
            hhmmss = time.strftime("%H:%M:%S", time.gmtime(abs_peak))
            name = f"LIVE_{self.slug}_{datetime.now():%Y%m%d_%H%M%S}"
            plain, words, m = smartcut.cut_moment(lambda a, b, n: cut_segments(files, a, b, n), m, len(loud),
                                                  name, s, self.log)
            if only_game and mask is None and not smartcut.is_irl(s) and gameplay.looks_like_talking(plain):
                self.peaks.append(abs_peak)  # don't pick it again
                plain.unlink(missing_ok=True)
                self.log(f"  ⏭ [{self.who}] skipped a moment at {hhmmss} - looked like just talking, not gameplay")
                continue
            ok, points, why = smartcut.worth_it(m, words, s)
            if not ok:
                self.peaks.append(abs_peak)  # don't pick it again
                plain.unlink(missing_ok=True)
                self.log(f"  ⏭ [{self.who}] skipped a boring moment at {hhmmss} ({', '.join(why) or 'not much going on'})")
                continue
            m["quality"] = points
            offset = m.pop("_offset", m["start"])
            out, extra = finish(plain, m["peak"] - offset, s, log=self.log, words=words)
            self.peaks.append(abs_peak)
            self.ranges.append((buf_start + m["start"], buf_start + m["end"]))
            self.recent.append(now)
            self.clips_made += 1
            self.last_clip = now
            self.session_clips += 1
            made.append({**m, "start": buf_start + m["start"], "end": buf_start + m["end"],
                         "peak": abs_peak, "streamer": self.who, "live": True,
                         "wall_peak": int(self.t0 + abs_peak),  # clock time of the moment (spots the same moment on 2 PCs)
                         "title": f"🔴 LIVE {stamp} · {self.title}"[:150],
                         "source": live_url(self.platform, self.name),
                         **extra, "files": out, "created": int(now), "family": smartcut.channel_family(s)})
            self.log(f"  ✂ [{self.who}] live clip at {hhmmss} into stream ({m['reason']}, score {m['score']})")
        if made:
            store.add_clips(made)


# ----------------------------------------------------------------------------- manager

class LiveManager:
    """Runs one watcher per saved streamer; call sync() after adding/removing streamers."""

    def __init__(self):
        self.watchers = {}
        self.running = False
        self.log = print
        self.extra = {}  # 🚨 alarm recordings: (platform, name) -> [watcher, stop at (wall time)]
        threading.Thread(target=self._extra_timer, daemon=True).start()

    def boost(self, platform, name, minutes, log=print, limit=1):
        """Record a streamer who isn't in your list for a while (the "something big" alarm).
        At most `limit` of these at once; each stops by itself and then makes its clips."""
        key = (platform, name)
        if key in self.watchers or (key in self.extra and self.extra[key][0].is_alive()):
            return "already"
        if sum(1 for w, _ in self.extra.values() if w.is_alive()) >= max(0, int(limit)):
            return "busy"
        w = LiveWatcher(platform, name, log=log)
        w.alarm = True
        self.extra[key] = [w, time.time() + minutes * 60]
        w.start()
        return "started"

    def end_boost(self, platform, name):
        hit = self.extra.get((platform, name))
        if hit:
            hit[0].stop()

    def _extra_timer(self):
        while True:
            time.sleep(15)
            for key, (w, until) in list(self.extra.items()):
                if not w.is_alive():
                    self.extra.pop(key, None)
                elif time.time() > until and not w.stop_event.is_set():
                    w.log(f"🚨 [{w.who}] alarm recording time is up - stopping")
                    w.stop()

    def start(self, log=print):
        self.log, self.running = log, True
        self.sync()

    def sync(self):
        if not self.running:
            return
        wanted = {(s["platform"], s["name"]) for s in store.load()["streamers"]}
        for key in list(self.watchers):
            if key not in wanted:
                self.watchers.pop(key).stop()
        for key in wanted - set(self.watchers):
            w = LiveWatcher(*key, log=self.log)
            self.watchers[key] = w
            w.start()

    def stop(self, wait=False):
        self.running = False
        ws = list(self.watchers.values())
        self.watchers.clear()
        for w in ws:
            w.stop()
        if wait:
            for w in ws:
                w.join(timeout=900)  # captions on a slow PC can take a while

    def finishing(self):
        return any(w.is_alive() and w.status in ("recording", "finishing clips") for w in self.watchers.values())

    def status(self):
        out = {f"{p}/{n}": w.status for (p, n), w in self.watchers.items()}
        for (p, n), (w, _) in self.extra.items():
            if w.is_alive():
                out[f"🚨 {p}/{n}"] = w.status
        return out


manager = LiveManager()
