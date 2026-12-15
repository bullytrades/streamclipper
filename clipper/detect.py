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
    r"(kekw|lul|lmf?ao|lol+|omegalul|icant|💀|😂|🤣|haha+|xd|dead|crying|pepelaugh|kappa|bruh)", re.I)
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
    if t is None and "replayChatItemAction" in c:  # YouTube-style live_chat
        t = int(c["replayChatItemAction"].get("videoOffsetTimeMsec", 0)) / 1000
        msg = json.dumps(c)
    return t, msg


def score_series(loud, chat=None):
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
    return 0.45 * audio_z + 0.55 * chat_z, audio_z, chat_z


def pick_moments(score, audio_z, chat_z, count, before, after, sensitivity,
                 lo=0, hi=None, taken=()):
    """Top non-overlapping peaks whose position is in [lo, hi), away from already `taken` peaks."""
    n = len(score)
    hi = n if hi is None else min(hi, n)
    clip_len = before + after
    picked = []
    for i in np.argsort(score)[::-1]:
        if score[i] < sensitivity or len(picked) >= count:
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
        out.append({"start": max(0, p - before), "end": min(n, p + after), "peak": p,
                    "score": round(float(score[p]), 2), "reason": " + ".join(reasons) or "spike"})
    return out


def find_highlights(video_path, chat_path=None, count=5, before=12, after=18, sensitivity=2.0):
    """Return a list of {'start','end','peak','score','reason'} sorted by time."""
    loud = audio_loudness(video_path)
    if len(loud) == 0:
        return []
    score, audio_z, chat_z = score_series(loud, chat_activity(chat_path, len(loud)))
    return pick_moments(score, audio_z, chat_z, count, before, after, sensitivity)
