"""Highlight detection.

Scores every second of a video using:
  * audio excitement - sudden loudness jumps (yelling, screaming, laughing, hype)
  * chat reactions  - bursts of chat messages, weighted up for funny/hype words
                       (KEKW, LUL, LMAO, 😂, OMEGALUL, W, Pog ...)
The top-scoring, non-overlapping moments become clips.
"""
import json
import re
import subprocess

import numpy as np

SAMPLE_RATE = 16000

FUNNY = re.compile(
    r"(kekw|lul|lmf?ao|lol+|omegalul|icant|💀|😂|🤣|haha+|xd|dead|crying|pepelaugh|kappa|bruh"
    r"|tears_of_joy|rolling_on_the_floor|skull|joy:)", re.I)
HYPE = re.compile(r"(pog|poggers|w+\b|clip (it|that)|clipped|no way|holy|insane|omg|letsgo|lets go|🔥)", re.I)


def audio_loudness(video_path):
    """Per-second RMS loudness (dB) of the video's audio track (last partial second included)."""
    cmd = ["ffmpeg", "-v", "error", "-i", str(video_path), "-vn", "-ac", "1",
           "-ar", str(SAMPLE_RATE), "-f", "s16le", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if len(samples) < SAMPLE_RATE // 2:
        return np.zeros(0)
    n = int(round(len(samples) / SAMPLE_RATE))
    samples = np.pad(samples, (0, max(0, n * SAMPLE_RATE - len(samples))), mode="edge")
    frames = samples[: n * SAMPLE_RATE].reshape(n, SAMPLE_RATE)
    rms = np.sqrt(np.mean(frames ** 2, axis=1)) + 1e-9
    return 20 * np.log10(rms)


def chat_weight(msg):
    """How much one chat message says 'this is funny/hype'."""
    return 1.0 + 2.0 * bool(FUNNY.search(msg)) + 1.5 * bool(HYPE.search(msg))


def _rolling_zscore(x, window=60):
    """How unusual each second is compared to the surrounding minute (robust z-score)."""
    if len(x) == 0:
        return x
    pad = window // 2
    padded = np.pad(x, pad, mode="edge")
    windows = np.lib.stride_tricks.sliding_window_view(padded, window + 1)[: len(x)]
    med = np.median(windows, axis=1)
    mad = np.median(np.abs(windows - med[:, None]), axis=1) * 1.4826 + 1e-6
    return (x - med) / np.maximum(mad, 1.0)


def chat_activity(chat_path, length):
    """Per-second chat reaction score from a Twitch rechat / live_chat JSON file."""
    score = np.zeros(length)
    if not chat_path:
        return score
    try:
        text = open(chat_path, encoding="utf-8").read()
        try:
            data = json.loads(text)
            items = data.get("comments", data) if isinstance(data, dict) else data
        except json.JSONDecodeError:  # JSON-lines format
            items = [json.loads(l) for l in text.splitlines() if l.strip()]
    except Exception:
        return score
    for c in items if isinstance(items, list) else []:
        t, msg = _chat_fields(c)
        if t is None or not (0 <= t < length):
            continue
        score[int(t)] += chat_weight(msg)
    return score


def _chat_fields(c):
    if not isinstance(c, dict):
        return None, ""
    t = c.get("content_offset_seconds")
    msg = (c.get("message") or {}).get("body", "") if isinstance(c.get("message"), dict) else str(c.get("message", ""))
    if t is None and "replayChatItemAction" in c:  # YouTube live chat replay
        r = c["replayChatItemAction"]
        t = int(r.get("videoOffsetTimeMsec", 0)) / 1000
        msg = " ".join(_yt_text(a) for a in r.get("actions", []))
    return t, msg


def _yt_text(action):
    """Plain text (emoji as :shortcut:) of one YouTube chat action."""
    item = (action.get("addChatItemAction") or {}).get("item") or {}
    r = item.get("liveChatTextMessageRenderer") or item.get("liveChatPaidMessageRenderer") or {}
    parts = []
    for run in (r.get("message") or {}).get("runs", []):
        if "text" in run:
            parts.append(run["text"])
        elif "emoji" in run:
            e = run["emoji"]
            parts.append(" ".join(e.get("shortcuts", [])[:1]) or e.get("emojiId", ""))
    return " ".join(parts)


def score_series(loud, chat=None, chat_weight=0.55):
    """Combine per-second loudness and chat activity into one excitement score.
    Returns (score, audio_z, chat_z or None)."""
    audio_z = _rolling_zscore(loud)
    # smooth over 3s so a single pop doesn't count; reward sustained excitement
    audio_z = np.convolve(audio_z, np.ones(3) / 3, mode="same")
    if chat is None or chat.sum() <= 0:
        return audio_z, audio_z, None
    # chat reacts a few seconds *after* the moment, so shift it back ~5s
    chat = np.roll(np.convolve(chat, np.ones(8), mode="same"), -5)
    chat_z = _rolling_zscore(chat, window=300)
    w = min(0.9, max(0.1, float(chat_weight)))
    return (1 - w) * audio_z + w * chat_z, audio_z, chat_z


NEVER = -1e9  # score of seconds that must not be clipped (not gameplay)
MAX_CLIP = 60  # seconds - longest a clip may grow when the excitement keeps going


def _quietest(loud, a, b):
    """Second with the lowest loudness in [a, b] - a natural pause to cut on."""
    a, b = max(0, a), min(len(loud) - 1, b)
    return a if b <= a else a + int(np.argmin(loud[a:b + 1]))


def _smart_edges(p, start, end, score, loud, sensitivity, max_len=MAX_CLIP):
    """Grow the clip while the moment is still going, then cut on pauses (not mid-word)."""
    n = len(score)
    keep_going = sensitivity * 0.6
    t = end
    while t < min(n, p + max_len - (p - start)) and score[min(t, n - 1)] >= keep_going:
        t += 1
    end = min(n, t + 3) if t > end else end
    if loud is not None and len(loud) == n:
        start = _quietest(loud, start - 3, start + 2)
        end = min(n, _quietest(loud, end - 2, end + 3) + 1)
    return start, max(end, min(n, p + 3))


def pick_moments(score, audio_z, chat_z, count, before, after, sensitivity,
                 lo=0, hi=None, taken=(), loud=None, end_limit=None):
    """Top non-overlapping peaks whose position is in [lo, hi), away from already `taken` peaks."""
    n = len(score)
    hi = n if hi is None else min(hi, n)
    clip_len = before + after
    max_len = max(MAX_CLIP, 2 * clip_len)  # longer clip settings may also grow longer
    picked = []
    for i in np.argsort(score)[::-1]:
        if score[i] < sensitivity or score[i] <= NEVER or len(picked) >= count:
            break
        if not (lo <= i < hi) or any(abs(i - p) < clip_len for p in [*picked, *taken]):
            continue
        picked.append(int(i))
    out = []
    for p in sorted(picked):
        reasons = []
        if audio_z[p] >= sensitivity * 0.7:
            reasons.append("loud reaction")
        if chat_z is not None and chat_z[p] >= sensitivity * 0.7:
            reasons.append("chat went crazy")
        start, end = _smart_edges(p, max(0, p - before), min(n, p + after), score, loud, sensitivity, max_len)
        if end_limit is not None:  # never run into the outro / end credits
            end = max(min(end, end_limit), min(n, p + 2))
        if out and start < out[-1]["end"]:  # never overlap the previous clip: split the gap
            mid = (out[-1]["peak"] + p) // 2
            out[-1]["end"] = min(out[-1]["end"], mid)
            start = max(start, mid)
        out.append({"start": int(start), "end": int(end), "peak": p,
                    "audio": round(float(audio_z[p]), 2),
                    "chat": None if chat_z is None else round(float(chat_z[p]), 2),
                    "score": round(float(score[p]), 2), "reason": " + ".join(reasons) or "spike"})
    return out


def intro_outro(n):
    """Seconds to leave out at the start (intro, "starting soon") and end (outro, end credits, "bye!")."""
    if n <= 60:
        return 0, 0
    if n <= 300:  # short video / screen recording: just a little at each end
        return int(n * 0.04), int(n * 0.08)
    return min(90, max(15, int(n * 0.04))), min(90, max(25, int(n * 0.06)))


def find_highlights(video_path, chat_path=None, count=5, before=12, after=18, sensitivity=2.0,
                    chat_weight=0.55, skip_ends=True, allowed=None):
    """Return a list of {'start','end','peak','score','reason'} sorted by time.
    `allowed(n)` may return a per-second True/False array: seconds marked False are never clipped."""
    loud = audio_loudness(video_path)
    if len(loud) == 0:
        return []
    score, audio_z, chat_z = score_series(loud, chat_activity(chat_path, len(loud)), chat_weight)
    mask = allowed(len(loud)) if allowed else None
    if mask is not None:
        score = np.where(mask, score, NEVER)
    n = len(loud)
    intro, outro = intro_outro(n) if skip_ends else (0, 0)
    best = []
    # Edited videos (YouTube uploads) have even sound and music all the way through, so nothing
    # stands out much: lower the bar step by step until we have enough moments, best ones first.
    for bar in (sensitivity, sensitivity * 0.65, sensitivity * 0.4, sensitivity * 0.2, -99):
        moments = pick_moments(score, audio_z, chat_z, count, before, after, bar, loud=loud,
                               lo=intro, hi=n - outro, end_limit=n - outro if outro else None)
        if len(moments) > len(best):
            best = moments
        if len(best) >= count:
            break
    return best
