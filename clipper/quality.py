"""Is a moment worth watching? A second opinion on each clip before it's kept.

Loud is not the same as entertaining: reading out donations, thanking subs, explaining settings or
a calm chat can all be loud. This looks at what is said in the clip (the auto captions) and at how
the sound behaves, and turns down moments that are clearly boring.
"""
import re

# reactions people watch for
GOOD = [
    "haha", "hahaha", "lmao", "lmfao", "lol", "i'm crying", "im crying", "i can't breathe", "dying",
    "no way", "oh my god", "oh my gosh", "omg", "what the", "wtf", "bro what", "are you serious",
    "are you kidding", "let's go", "lets go", "yooo", "yo yo", "holy", "insane", "crazy", "clip that", "clip it",
    "run", "go go", "help", "nooo", "no no no", "what was that", "behind me", "he's shooting", "they're shooting",
    "i'm dead", "im dead", "i died", "get out", "get down", "shoot", "watch out", "oh no", "why would you",
    "how did", "did you see", "look at this", "bruh", "dude", "what is that", "jumpscare",
]
SWEARS = ["fuck", "shit", "damn", "hell", "ass", "bitch", "crap"]
# streamer chores - nobody watches a clip for these
BORING = [
    "subscribe", "subscribed", "subscribing", "follow", "followed", "followers", "donation", "donated", "donating",
    "thank you for the", "thanks for the", "thank you so much for", "appreciate the", "the sub", "gifted", "gift sub",
    "prime", "bits", "raid", "discord", "link in", "sponsor", "sponsored", "giveaway", "merch", "promo code",
    "be right back", "brb", "ad break", "ads", "commercial", "bathroom", "loading", "settings", "keybind",
    "sensitivity", "graphics", "update", "patch notes", "let me explain", "basically", "tutorial", "schedule",
    "tomorrow", "stream today", "start the stream", "end the stream", "ending the stream", "going to bed",
    "can you guys hear", "is my mic", "chat is", "chat what", "mods",
]


def _count(text, words):
    n = 0
    for w in words:
        n += len(re.findall(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", text))
    return n


def judge(words, length, action=0.0, score=0.0, sensitivity=2.0):
    """(points, reasons). Above 0 = worth keeping. `words` = [{'word','start','end'}] from the captions
    (may be empty), `action` = how much fighting / chasing there was, `score` = the loudness/chat score."""
    text = " ".join(w["word"] for w in words).lower()
    text = re.sub(r"[^a-z' ]", " ", text)
    n = len(text.split())
    good = _count(text, GOOD) + 0.7 * _count(text, SWEARS)
    boring = _count(text, BORING)
    points, why = 0.0, []

    # the moment itself: how much it stood out, and whether there was action
    points += min(3.0, max(0.0, score / max(sensitivity, 0.5)))  # 1 = just made the bar
    if action >= 1:
        points += 1.5
        why.append("action")
    if words:
        points += min(3.0, good * 0.8)
        if good:
            why.append(f"{int(good)} reaction(s)")
        if boring:
            points -= min(1.2 if action >= 1 else 4.0, boring * 1.3)  # a quick "thanks for the sub" mid-fight is fine
            why.append(f"streamer chores ({int(boring)})")
        wps = n / max(length, 1)
        if n >= 25 and good == 0 and action < 1:  # lots of calm talking: someone explaining
            points -= 1.5
            why.append("just talking")
        if wps < 0.15 and action < 1 and score < sensitivity * 1.3:  # almost nothing said, nothing going on
            points -= 1.0
            why.append("nothing happening")
    # with captions a moment needs a reaction or a strong score; without them only the score can tell
    return round(points - (1.6 if words else 1.0), 2), why


def worth_it(words, length, action=0.0, score=0.0, sensitivity=2.0, strict=0.0):
    points, why = judge(words, length, action, score, sensitivity)
    return points >= strict, points, why
