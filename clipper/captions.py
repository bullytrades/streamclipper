"""Auto captions + auto titles (optional: needs `pip install faster-whisper`).

Each clip is transcribed with Whisper (runs on your computer, free). That gives
  * TikTok-style burned-in captions: 1-3 big words at a time, current word in yellow
  * a "quote" title: what was being said right at the peak of the moment
"""
import json
import re
import subprocess
import threading

_model = None
_model_lock = threading.Lock()
_warned = False


def available():
    try:
        import faster_whisper  # noqa: F401
        return True
    except ImportError:
        return False


def _get_model(size):
    global _model
    with _model_lock:
        if _model is None or _model[0] != size:
            from faster_whisper import WhisperModel
            # int8 on CPU: small and fast enough for 30-60s clips on any normal PC.
            # The first time, the model (~75-500 MB depending on size) downloads automatically.
            _model = (size, WhisperModel(size, device="cpu", compute_type="int8"))
        return _model[1]


def transcribe(media_path, model_size="base", log=print):
    """Return [{'word','start','end'}] for the clip, or [] if captions aren't available."""
    global _warned
    if not available():
        if not _warned:
            log("  captions off - to turn on captions & titles, double-click \"Install StreamClipper.bat\" in the StreamClipper folder again")
            _warned = True
        return []
    model = _get_model(model_size)
    with _model_lock:  # one transcription at a time keeps memory use low
        segments, _ = model.transcribe(_audio(media_path), word_timestamps=True, vad_filter=True,
                                       condition_on_previous_text=False)
        words = []
        for seg in segments:
            for w in seg.words or []:
                text = w.word.strip()
                if text:
                    words.append({"word": text, "start": float(w.start), "end": float(w.end)})
    return words


def _audio(media_path):
    """16 kHz mono float audio decoded by ffmpeg (avoids PyAV version problems)."""
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(media_path), "-vn", "-ac", "1", "-ar", "16000",
                          "-f", "f32le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32).copy()


def quote(words, peak, max_words=14):
    """The sentence being said around `peak` seconds into the clip, as a short title."""
    if not words:
        return ""
    # sentence boundaries: punctuation or a pause > 0.7s
    sentences, cur = [], []
    for i, w in enumerate(words):
        if cur and (w["start"] - words[i - 1]["end"] > 0.7):
            sentences.append(cur)
            cur = []
        cur.append(w)
        if w["word"][-1:] in ".!?":
            sentences.append(cur)
            cur = []
    if cur:
        sentences.append(cur)
    best = min(sentences, key=lambda s: 0 if s[0]["start"] - 1 <= peak <= s[-1]["end"] + 1
               else min(abs(peak - s[0]["start"]), abs(peak - s[-1]["end"])))
    text = " ".join(w["word"] for w in best[:max_words]).strip(" ,")
    if len(best) > max_words:
        text += "…"
    return f"“{text}”" if text else ""


def _chunks(words, max_words=3, max_gap=0.6):
    out, cur = [], []
    for w in words:
        if cur and (len(cur) >= max_words or w["start"] - cur[-1]["end"] > max_gap
                    or cur[-1]["word"][-1:] in ".!?,"):
            out.append(cur)
            cur = []
        cur.append(w)
    if cur:
        out.append(cur)
    return out


def _ts(t):
    t = max(0.0, t)
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def _clean(text):
    return text.replace("\\", "").replace("{", "(").replace("}", ")").upper()


def write_ass(words, path, width, height, vertical=False):
    """Write an .ass subtitle file sized for a width x height video."""
    size = round(height * (0.06 if vertical else 0.085))
    margin = round(height * (0.2 if vertical else 0.08))  # vertical: in the space under the video
    outline = max(3, round(size * 0.09))
    lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {width}", f"PlayResY: {height}",
        "WrapStyle: 0", "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Cap,Arial Black,{size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,"
        f"-1,0,0,0,100,100,1,0,1,{outline},{max(1, outline // 2)},2,60,60,{margin},1",
        "", "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for chunk in _chunks(words):
        for i, w in enumerate(chunk):
            start = w["start"]
            end = chunk[i + 1]["start"] if i + 1 < len(chunk) else w["end"] + 0.25
            text = " ".join(
                ("{\\c&H00E5FF&}" + _clean(x["word"]) + "{\\c&HFFFFFF&}") if j == i else _clean(x["word"])
                for j, x in enumerate(chunk))
            lines.append(f"Dialogue: 0,{_ts(start)},{_ts(end)},Cap,,0,0,0,,{text}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_watermark(text, path, width, height, vertical=False):
    """An .ass file that shows `text` (e.g. @YourChannel) for the whole clip.
    Vertical: centered just above the video; wide: top-right corner. Slightly see-through."""
    text = re.sub(r"[{}\\]", "", text or "").strip()[:40]
    if vertical:
        size, align, ml, mr, mv = round(height * 0.03), 8, 40, 40, round(height * 0.27)
    else:
        size, align, ml, mr, mv = round(height * 0.045), 9, 40, round(width * 0.025), round(height * 0.035)
    outline = max(2, round(size * 0.08))
    lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {width}", f"PlayResY: {height}",
        "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: WM,Arial Black,{size},&H50FFFFFF,&H50FFFFFF,&H80000000,&H00000000,"
        f"-1,0,0,0,100,100,1,0,1,{outline},0,{align},{ml},{mr},{mv},1",
        "", "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        f"Dialogue: 1,0:00:00.00,9:59:59.00,WM,,0,0,0,,{text}",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def video_size(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height", "-of", "json", str(path)], capture_output=True, text=True)
    try:
        s = json.loads(out.stdout)["streams"][0]
        return int(s["width"]), int(s["height"])
    except (KeyError, IndexError, ValueError):
        return 1920, 1080
