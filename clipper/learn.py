"""Learning from your 👍/👎 ratings.

Two things get tuned, and both show up in Settings so you can see what changed:
  * sensitivity - if the moments you dislike score lower than the ones you like,
                  the bar moves up between them, so weak clips stop being made
  * chat_weight - if you like clips where chat went crazy more than clips that were
                  just loud (or the other way round), chat counts more (or less)
"""
from statistics import mean, median

MIN_RATINGS = 3  # of each kind before sensitivity moves


def retune(db):
    clips = [c for c in db["clips"] if not c.get("long")]  # long videos are made of clips, not detected
    liked = [c for c in clips if c.get("rating") == 1]
    disliked = [c for c in clips if c.get("rating") == -1]
    s = db["settings"]
    changes = []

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
