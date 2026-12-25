"""Bleep slurs (and, if wanted, strong swears) out of clips - keeps YouTube/TikTok from limiting or
removing them. Uses the word timings from the auto captions: the sound gets a beep over the word and
the caption shows it masked (n****)."""
import re
import subprocess

# hateful slurs - always bleeped when bleeping is on (spelling variants the captions may write)
SLURS = re.compile(
    r"^(n+[i1!]+[gq]+(a|ah|as|az|er|ers|uh|uhs|ga|gas|gers)?|ni[gq]{2,}|nigg\w*|f+[a@]+g+(s|got|gots|gy|gotry)?"
    r"|retard(s|ed)?|tranny|trannies|chinks?|spics?|kikes?|wetbacks?|gooks?|beaners?|coons?|dykes?|towelheads?"
    r"|sand ?n\w+|raghead\w*|golliwog\w*|paki(s)?|shemales?)$", re.I)
# strong swears - only with "Slurs + strong swears"
SWEARS = re.compile(r"^(f+u+c+k+\w*|motherf\w+|mf|sh[i1]+t\w*|bullshit|b[i1]+tch\w*|c+u+n+t+s?|d[i1]+ck\w*|"
                    r"p[u]+ss(y|ies)|cock\w*|whore\w*|slut\w*|ass(hole)?s?|dumbass|bastard\w*)$", re.I)


def _plain(word):
    return re.sub(r"[^\w@!]", "", word or "")


def bad(word, mode):
    w = _plain(word)
    if not w or mode not in ("slurs", "all"):
        return False
    return bool(SLURS.match(w) or (mode == "all" and SWEARS.match(w)))


def mask(word):
    m = re.match(r"^(\W*)(\w)(\w*)(\W*)$", word or "")
    return f"{m.group(1)}{m.group(2)}{'*' * len(m.group(3))}{m.group(4)}" if m else "****"


def clean_words(words, mode):
    """(words with bad ones masked, [(start, end)] to beep)."""
    spans, out = [], []
    for w in words or []:
        if bad(w["word"], mode):
            spans.append((max(0.0, w["start"] - 0.05), w["end"] + 0.05))
            out.append({**w, "word": mask(w["word"])})
        else:
            out.append(w)
    return out, spans


def clean_text(text, mode):
    return " ".join(mask(t) if bad(t, mode) else t for t in (text or "").split(" "))


def bleep(path, spans):
    """Replace path's sound over `spans` with a beep (the picture is copied, not re-encoded)."""
    if not spans:
        return path
    on = "+".join(f"between(t,{a:.2f},{b:.2f})" for a, b in spans)
    tmp = path.with_name(f".{path.stem}_bleep.mp4")
    graph = (f"[0:a]volume=0:enable='{on}',aformat=sample_rates=48000:channel_layouts=stereo[quiet];"
             f"aevalsrc='0.22*sin(2*PI*1000*t)*gt({on},0)':s=48000,aformat=channel_layouts=stereo[beep];"
             "[quiet][beep]amix=inputs=2:duration=first:normalize=0[a]")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(path), "-filter_complex", graph, "-map", "0:v:0",
                    "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart",
                    str(tmp)], check=True)
    tmp.replace(path)
    return path
