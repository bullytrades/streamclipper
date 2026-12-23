"""IRL channels: cut a moment so it reads like a story: start at the setup, end when the reaction is over, never mid-sentence.

Used by both past videos and live recordings. With captions available, a slightly wider piece is cut and
listened to, then the start and end are moved to pauses in the talking. Without captions it's a plain cut.
"""
from . import captions, quality
from .cut import CLIPS_DIR, trim_file


def is_irl(settings):
    from .posting import channel_game  # here to avoid an import loop
    return channel_game(settings) == "IRL"


def cut_moment(cut_fn, m, limit, name, settings, log=print):
    """cut_fn(start, end, name) -> path. `m` = the moment (start/end/peak in the same timeline as cut_fn),
    `limit` = how many seconds the source has. Returns (plain clip, words, moment with the final edges)."""
    use_captions = bool(settings.get("captions")) and captions.available()
    if not use_captions:
        return cut_fn(m["start"], m["end"], name), None, m
    if not is_irl(settings):  # games: cut exactly as detected (unchanged)
        plain = cut_fn(m["start"], m["end"], name)
        return plain, captions.transcribe(plain, settings.get("caption_model", "base"), log=log), m
    lead, tail = 10.0, 6.0  # IRL moments need the setup before and the reaction after
    a = max(0.0, m["start"] - lead - 1)
    b = min(float(limit), m["end"] + tail + 1) if limit else m["end"] + tail + 1
    wide = cut_fn(a, b, f".{name}_wide")
    try:
        words = captions.transcribe(wide, settings.get("caption_model", "base"), log=log)
        s, e = quality.snap_edges(words, m["start"] - a, m["end"] - a, m["peak"] - a, lead, tail)
        e = min(e, b - a)
        if words and (abs(s - (m["start"] - a)) > 0.3 or abs(e - (m["end"] - a)) > 0.3):
            plain = trim_file(wide, s, e, CLIPS_DIR / f"{name}.mp4")
        else:  # nothing to move: keep the plain cut
            s, e = m["start"] - a, m["end"] - a
            plain = trim_file(wide, s, e, CLIPS_DIR / f"{name}.mp4")
    finally:
        wide.unlink(missing_ok=True)
    words = [{**w, "start": max(0.0, w["start"] - s), "end": w["end"] - s} for w in words
             if w["end"] > s and w["start"] < e]
    return plain, words, {**m, "start": int(round(a + s)), "end": int(round(a + e)), "_offset": a + s}


def worth_it(m, words, settings):
    return quality.worth_it(words or [], m["end"] - m["start"], m.get("action", 0), m["score"],
                            float(settings["sensitivity"]), float(settings.get("quality_bar", 0)), is_irl(settings))
