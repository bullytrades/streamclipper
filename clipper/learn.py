"""Learning from your 👍/👎 ratings.

Two things get tuned, and both show up in Settings so you can see what changed:
  * sensitivity - if the moments you dislike score lower than the ones you like,
                  the bar moves up between them, so weak clips stop being made
  * chat_weight - if you like clips where chat went crazy more than clips that were
                  just loud (or the other way round), chat counts more (or less)
"""
from statistics import mean, median

MIN_RATINGS = 3  # of each kind before sensitivity moves


STOP = set("""a an and the to of in on at it its it's is are was were be been i i'm im you your we they he she him her
me my our us this that there then so but or if just like oh yeah okay ok um uh what no yes do don't did not can
go got get gonna wanna have has had with for from up down out all one now see look right here know think
""".split())


def _words(text):
    import re
    return [w.strip("'") for w in re.sub(r"[^a-z' ]", " ", (text or "").lower()).split() if len(w.strip("'")) > 2]


def learn_words(liked, disliked, top=25):
    """Words (and two-word phrases) that keep coming up in the clips you 👍 but not the ones you 👎, and the
    other way round. Each must be in at least 3 clips of its side, so a single clip never teaches anything."""
    from collections import Counter

    def bag(clips):
        c = Counter()
        for clip in clips:
            ws = [w for w in _words(clip.get("transcript")) if w not in STOP]
            c.update(set(ws) | {f"{x} {y}" for x, y in zip(ws, ws[1:])})
        return c
    good, bad = bag(liked), bag(disliked)
    nl, nd = max(len(liked), 1), max(len(disliked), 1)

    def pick(mine, other, n_mine, n_other):
        out = [(w, k / n_mine - other.get(w, 0) / n_other) for w, k in mine.items() if k >= 3]
        return [w for w, d in sorted(out, key=lambda x: -x[1]) if d >= 0.25][:top]
    return {"good": pick(good, bad, nl, nd), "bad": pick(bad, good, nd, nl)}


def family_of(clip):
    """The kind of channel a clip was made for (older clips: a guess from what's in it)."""
    if clip.get("family") is not None:
        return clip["family"]
    text = " ".join([clip.get("title") or "", clip.get("transcript") or "", clip.get("post_title") or ""]).lower()
    if "roblox" in text:
        return "Roblox"
    if "gta" in text or "grand theft" in text:
        return "GTA"
    return None


def retune(db):
    clips = [c for c in db["clips"] if not c.get("long")]  # long videos are made of clips, not detected
    liked = [c for c in clips if c.get("rating") == 1]
    disliked = [c for c in clips if c.get("rating") == -1]
    s = db["settings"]
    changes = []
    all_liked, all_disliked = liked, disliked  # (words are learned from every rated clip)
    # scores only mean something for clips StreamClipper found itself (not viewer clips / uploads from a teammate)
    liked = [c for c in liked if c.get("score") is not None and not c.get("viewer_clip")]
    disliked = [c for c in disliked if c.get("score") is not None and not c.get("viewer_clip")]

    if len(liked) >= MIN_RATINGS and len(disliked) >= MIN_RATINGS:
        good, bad = median(c["score"] for c in liked), median(c["score"] for c in disliked)
        if good > bad:
            new = round(min(5.0, max(1.2, (good + bad) / 2)), 1)
            if new != s["sensitivity"]:
                changes.append(f"sensitivity {s['sensitivity']} → {new}")
                s["sensitivity"] = new

    # the "is this boring?" check: if 👎 clips scored lower on it than 👍 ones, be pickier
    lq = [c["quality"] for c in liked if c.get("quality") is not None]
    dq = [c["quality"] for c in disliked if c.get("quality") is not None]
    if len(lq) >= MIN_RATINGS and len(dq) >= MIN_RATINGS and median(lq) > median(dq):
        new = round(min(2.5, max(-1.5, (median(lq) + median(dq)) / 2)), 1)
        if new > float(s.get("quality_bar", 0)):
            changes.append(f"pickiness {s.get('quality_bar', 0)} → {new}")
            s["quality_bar"] = new

    # words: learned separately for each kind of channel (what works on Roblox isn't what works on IRL)
    old = s.get("learned_words") if isinstance(s.get("learned_words"), dict) and "good" not in s["learned_words"] else {}
    new_all = {}
    for fam in sorted({family_of(c) for c in all_liked + all_disliked} - {None}):
        learned = learn_words([c for c in all_liked if family_of(c) == fam],
                              [c for c in all_disliked if family_of(c) == fam])
        if learned["good"] or learned["bad"]:
            new_all[fam] = learned
            if learned != old.get(fam):
                changes.append(f"{fam or 'your'} clips people like say: " + ", ".join(learned["good"][:6] or ["-"]))
    if new_all != old:
        s["learned_words"] = new_all

    def chat_share(c):
        a, ch = max(c.get("audio") or 0, 0), max(c.get("chat") or 0, 0)
        return ch / (a + ch) if a + ch > 0 else 0.5

    lc = [chat_share(c) for c in liked if c.get("chat") is not None]
    dc = [chat_share(c) for c in disliked if c.get("chat") is not None]
    if len(lc) >= 2 and len(dc) >= 2:
        new = round(min(0.85, max(0.2, 0.55 + 0.6 * (mean(lc) - mean(dc)))), 2)
        if abs(new - s["chat_weight"]) >= 0.01:
            changes.append(f"chat weight {s['chat_weight']} → {new}")
            s["chat_weight"] = new
    return changes
