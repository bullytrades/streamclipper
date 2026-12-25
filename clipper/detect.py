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
HYPE = re.compile(r"(pog|poggers|\bw+\b|clip (it|that)|clipped|no way|holy|insane|omg|letsgo|lets go|🔥|😱|😳)", re.I)


def audio_features(video_path):
    """Per second: RMS loudness (dB), and 'hits' - sharp bangs like gunshots, explosions and crashes
    (sudden bursts of high-pitched energy; talking rises much more gently)."""
    cmd = ["ffmpeg", "-v", "error", "-i", str(video_path), "-vn", "-ac", "1",
           "-ar", str(SAMPLE_RATE), "-f", "s16le", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if len(samples) < SAMPLE_RATE // 2:
        return np.zeros(0), np.zeros(0)
    n = int(round(len(samples) / SAMPLE_RATE))
    samples = np.pad(samples, (0, max(0, n * SAMPLE_RATE - len(samples))), mode="edge")
    samples = samples[: n * SAMPLE_RATE]
    frames = samples.reshape(n, SAMPLE_RATE)
    rms = np.sqrt(np.mean(frames ** 2, axis=1)) + 1e-9
    return 20 * np.log10(rms), _hits(samples, n)


FRAME = 320  # 20 ms


def _hits(samples, n):
    """Sharp bangs per second (gunshots, explosions, crashes, impacts)."""
    per_sec = SAMPLE_RATE // FRAME
    energy = np.empty(n * per_sec, dtype=np.float32)
    window = np.hanning(FRAME).astype(np.float32)
    lo_bin = 2000 * FRAME // SAMPLE_RATE  # only 2 kHz and up: bangs are bright, voices mostly aren't
    step = per_sec * 600                  # 10 minutes at a time, so long streams don't fill the memory
    for a in range(0, len(energy), step):
        b = min(len(energy), a + step)
        fr = samples[a * FRAME:b * FRAME].reshape(b - a, FRAME) * window
        spec = np.abs(np.fft.rfft(fr, axis=1)[:, lo_bin:]) ** 2
        energy[a:b] = 10 * np.log10(spec.sum(axis=1) + 1e-10)
    floor = np.median(energy)
    prev = np.maximum(np.roll(energy, 1), np.roll(energy, 2))
    prev[:2] = energy[:2]
    onset = (energy - prev > 12) & (energy > floor + 15)
    onset &= ~np.roll(onset, 1)  # one bang counts once
    return onset.reshape(n, per_sec).sum(axis=1).astype(np.float32)


def audio_loudness(video_path):
    """Per-second RMS loudness (dB) of the video's audio track (last partial second included)."""
    return audio_features(video_path)[0]


def action_level(loud, hits):
    """Per second, how much action is going on compared to the rest of the stream:
    0 = normal, 1+ = fight / chase / explosions (a lot of bangs, or much louder than usual)."""
    n = len(loud)
    if n == 0 or hits is None or len(hits) != n:
        return None
    bangs = np.convolve(hits, np.ones(6) / 6, mode="same")          # bangs per second, over 6 s
    usual = float(np.percentile(bangs, 60)) if n > 30 else 0.0
    from_bangs = np.clip((bangs - usual - 0.1) / 0.5, 0, 3)
    base = np.median(loud)  # the stream's usual loudness
    louder = np.convolve(loud - base, np.ones(5) / 5, mode="same")
    from_loud = np.clip((louder - 6) / 6, 0, 2)
    return np.maximum(from_bangs, from_loud) + 0.5 * np.minimum(from_bangs, from_loud)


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


def score_series(loud, chat=None, chat_weight=0.55, action=None):
    """Combine per-second loudness, action (fights, explosions) and chat activity into one excitement
    score. Returns (score, audio_z, chat_z or None)."""
    audio_z = _rolling_zscore(loud)
    # smooth over 3s so a single pop doesn't count; reward sustained excitement
    audio_z = np.convolve(audio_z, np.ones(3) / 3, mode="same")
    if action is not None and len(action) == len(audio_z):
        audio_z = audio_z + 1.2 * action  # gameplay action counts extra (better than someone just yelling)
    if chat is None or chat.sum() <= 0:
        return audio_z, audio_z, None
    # chat reacts a few seconds *after* the moment, so shift it back ~5s
    chat = np.roll(np.convolve(chat, np.ones(8), mode="same"), -5)
    chat_z = _rolling_zscore(chat, window=300)
    w = min(0.9, max(0.1, float(chat_weight)))
    return (1 - w) * audio_z + w * chat_z, audio_z, chat_z


NEVER = -1e9  # score of seconds that must not be clipped (not gameplay)
MAX_CLIP = 60  # seconds - longest a clip may grow when the excitement keeps going (without action)
CALM_END = 7   # seconds of calm that end a fight / chase


def _quietest(loud, a, b):
    """Second with the lowest loudness in [a, b] - a natural pause to cut on."""
    a, b = max(0, a), min(len(loud) - 1, b)
    return a if b <= a else a + int(np.argmin(loud[a:b + 1]))


def _smart_edges(p, start, end, score, loud, sensitivity, max_len=MAX_CLIP, action=None, action_max=MAX_CLIP):
    """Grow the clip while the moment is still going (a fight / chase can go on for minutes, with short
    pauses), start it earlier if the action began before, then cut on pauses (not mid-word)."""
    n = len(score)
    keep_going = sensitivity * 0.6
    fight = action is not None and float(np.max(action[max(0, p - 5):min(n, p + 6)], initial=0)) >= 1
    if fight:
        s = start  # the action started earlier: begin a little before it did
        while s > 0 and p - s < 45 and float(action[max(0, s - 6):s].max()) >= 0.4:  # first shots are sparse
            s -= 1
        start = max(0, s - 3) if s < start else start
        max_len = max(max_len, action_max)
    t, last_busy = end, end
    limit = min(n, start + max_len)
    while t < limit:
        busy = score[t] >= keep_going or (fight and action[t] >= 0.8)
        if busy:
            last_busy = t
        elif t - last_busy >= (CALM_END if fight else 1):
            break
        t += 1
    end = min(n, last_busy + 4) if last_busy > end else end
    if loud is not None and len(loud) == n:
        start = _quietest(loud, start - 3, start + 2)
        end = min(n, _quietest(loud, end - 2, end + 3) + 1)
    return start, max(end, min(n, p + 3))


def pick_moments(score, audio_z, chat_z, count, before, after, sensitivity,
                 lo=0, hi=None, taken=(), loud=None, end_limit=None, action=None, action_max=180):
    """Top non-overlapping peaks whose position is in [lo, hi), away from already `taken` peaks."""
    n = len(score)
    hi = n if hi is None else min(hi, n)
    clip_len = before + after
    max_len = max(MAX_CLIP, 2 * clip_len)  # longer clip settings may also grow longer
    picked = []
    for i in np.argsort(score)[::-1]:  # a few spare peaks: some merge into a longer fight clip below
        if score[i] < sensitivity or score[i] <= NEVER or len(picked) >= count * 3:
            break
        if not (lo <= i < hi) or any(abs(i - p) < clip_len for p in [*picked, *taken]):
            continue
        picked.append(int(i))
    out = []
    for p in sorted(picked, key=lambda i: -score[i]):  # best first: it decides how far its clip reaches
        if len(out) >= count:
            break
        if any(o["start"] <= p < o["end"] for o in out):
            continue  # part of a clip already made (the same fight / chase)
        reasons = []
        if audio_z[p] >= sensitivity * 0.7:
            reasons.append("loud reaction")
        if chat_z is not None and chat_z[p] >= sensitivity * 0.7:
            reasons.append("chat went crazy")
        start, end = _smart_edges(p, max(0, p - before), min(n, p + after), score, loud, sensitivity, max_len,
                                  action, action_max)
        if action is not None and float(np.max(action[max(0, p - 5):min(n, p + 6)], initial=0)) >= 1:
            reasons.insert(0, "action")
        if end_limit is not None:  # never run into the outro / end credits
            end = max(min(end, end_limit), min(n, p + 2))
        for o in out:  # never overlap a better clip: stop at its edge
            if o["start"] <= start < o["end"]:
                start = o["end"]
            if o["start"] < end <= o["end"] or (start < o["start"] and end > o["end"]):
                end = o["start"]
        if end - start < min(10, clip_len):
            continue
        act = 0.0 if action is None else float(np.max(action[max(0, p - 5):min(n, p + 6)], initial=0))
        out.append({"start": int(start), "end": int(end), "peak": p, "action": round(act, 2),
                    "audio": round(float(audio_z[p]), 2),
                    "chat": None if chat_z is None else round(float(chat_z[p]), 2),
                    "score": round(float(score[p]), 2), "reason": " + ".join(reasons) or "spike"})
    return sorted(out, key=lambda m: m["start"])


def intro_outro(n):
    """Seconds to leave out at the start (intro, "starting soon") and end (outro, end credits, "bye!")."""
    if n <= 60:
        return 0, 0
    if n <= 300:  # short video / screen recording: just a little at each end
        return int(n * 0.04), int(n * 0.08)
    return min(90, max(15, int(n * 0.04))), min(90, max(25, int(n * 0.06)))


def find_highlights(video_path, chat_path=None, count=5, before=12, after=18, sensitivity=2.0,
                    chat_weight=0.55, skip_ends=True, allowed=None, action_max=180):
    """Return a list of {'start','end','peak','score','reason'} sorted by time.
    `allowed(n)` may return a per-second True/False array: seconds marked False are never clipped."""
    loud, hits = audio_features(video_path)
    if len(loud) == 0:
        return []
    action = action_level(loud, hits)
    score, audio_z, chat_z = score_series(loud, chat_activity(chat_path, len(loud)), chat_weight, action)
    mask = allowed(len(loud)) if allowed else None
    if mask is not None:
        score = np.where(mask, score, NEVER)
    n = len(loud)
    intro, outro = intro_outro(n) if skip_ends else (0, 0)
    best = []
    # Edited videos (YouTube uploads) have even sound and music all the way through, so nothing
    # stands out much: lower the bar step by step until we have enough moments, best ones first.
    # (no more "lower it until there are enough": a dull video gives fewer clips, not boring ones)
    for bar in (sensitivity, sensitivity * 0.65, sensitivity * 0.45):
        moments = pick_moments(score, audio_z, chat_z, count, before, after, bar, loud=loud,
                               lo=intro, hi=n - outro, end_limit=n - outro if outro else None,
                               action=action, action_max=action_max)
        if len(moments) > len(best):
            best = moments
        if len(best) >= count:
            break
    return best
