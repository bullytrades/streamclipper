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
# IRL: the moments people share are people - confrontations, security, strangers, crowds, wild stories
IRL_GOOD = [
    "security", "police", "cops", "officer", "kicked out", "get out", "leave", "leave me alone", "back up", "don't touch",
    "don't touch me", "what are you doing", "who are you", "are you recording", "stop recording", "put the phone down",
    "fight", "he hit", "she hit", "he punched", "call the cops", "call the police", "arrest", "banned", "trespassing",
    "chat look", "chat did you see", "look at him", "look at her", "she said", "he said", "no shot", "no cap", "on god",
    "oh hell no", "hell nah", "bro", "yo", "sir", "ma'am", "excuse me", "what did you say", "say that again",
    "i'm leaving", "we gotta go", "let's get out", "run", "go go go", "stolen", "stole", "robbed", "rizz", "her number",
    "date", "kiss", "proposed", "crowd", "fans", "screaming", "the car", "crash", "fell", "he fell", "she fell",
    "this is crazy", "only in", "w ", "huge w", "massive l", "big l", "jumpscare", "scared", "spider", "rat",
]
# GTA: what people watch GTA clips for - chases, cops, heists, crashes, chaos
GTA_GOOD = [
    "wanted", "five stars", "5 stars", "four stars", "cops", "police", "chase", "chasing", "helicopter", "heli",
    "tank", "swat", "army", "wasted", "busted", "jail", "heist", "rob", "robbing", "robbery", "the bank", "the store",
    "shootout", "he's got a gun", "she's got a gun", "gun", "crash", "crashed", "flipped", "ramp", "explode", "exploded",
    "blew up", "boom", "ran me over", "ran him over", "hit me", "pit", "spike strip", "roadblock", "lose them",
    "lost them", "we lost", "getaway", "drive", "floor it", "go go go", "jump", "parachute", "plane", "boat", "alligator",
    "gator", "florida", "naked", "ragdoll", "fell", "stole", "carjack", "lucia", "jason", "vice city", "leonida",
]
# Roblox: rage, scares, scams, glitches, voice chat drama, rare finds
ROBLOX_GOOD = [
    "jumpscare", "jump scare", "scared", "scary", "it's behind", "the monster", "it's coming", "hide", "run", "seek",
    "admin", "banned", "kicked", "glitch", "bug", "hacker", "hacking", "exploiter", "scam", "scammed", "scammer",
    "trade", "rare", "legendary", "mythic", "secret", "op", "free robux", "robux", "brainrot", "steal", "stole",
    "stealing", "murderer", "sheriff", "he's the murderer", "i'm the murderer", "obby", "lava", "noob", "oof",
    "rage", "i'm so mad", "i'm mad", "why", "camping", "teaming", "voice chat", "vc", "bacon", "rizz", "slap",
    "fling", "flung", "fell", "i fell", "my pet", "the boss", "one hp", "clutch", "won", "i won", "last one",
]
GAME_GOOD = {"GTA 6": GTA_GOOD, "GTA V": GTA_GOOD, "Roblox": ROBLOX_GOOD}
GAME_BORING = ["queue", "lobby", "waiting for", "afk", "loading screen", "main menu", "server hop", "let me rejoin",
               "rejoining", "lagging", "my wifi", "my ping", "customize", "character creator"]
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


def judge(words, length, action=0.0, score=0.0, sensitivity=2.0, irl=False, game="", learned=None):
    """(points, reasons). Above 0 = worth keeping. `words` = [{'word','start','end'}] from the captions
    (may be empty), `action` = how much fighting / chasing there was, `score` = the loudness/chat score.
    `game` = the loadout's game (its own reaction words count too), `learned` = {'good': [...], 'bad': [...]}
    words learned from your 👍 / 👎."""
    text = " ".join(w["word"] for w in words).lower()
    text = re.sub(r"[^a-z' ]", " ", text)
    n = len(text.split())
    good = _count(text, GOOD) + 0.7 * _count(text, SWEARS) + (0.8 * _count(text, IRL_GOOD) if irl else 0)
    good += 0.6 * _count(text, GAME_GOOD.get(game, []))
    learned = learned or {}
    liked_words = _count(text, learned.get("good") or [])
    disliked_words = _count(text, learned.get("bad") or [])
    good += 0.5 * min(liked_words, 4)
    laughs = len(re.findall(r"\b(?:ha){2,}h?\b|\blmf?ao\b|\bhehe+\b", text))
    if irl and laughs:  # people laughing is the best sign an IRL moment is funny
        good += laughs * 0.7
    boring = _count(text, BORING) + (_count(text, GAME_BORING) if not irl else 0) + 0.7 * min(disliked_words, 4)
    points, why = 0.0, []
    if liked_words:
        why.append("like your 👍 clips")
    if disliked_words:
        why.append("like your 👎 clips")

    if irl and words:  # IRL: talking never stops, so loudness says little - what happens and how people react does
        points = min(1.5, max(0.0, score / max(sensitivity, 0.5)) * 0.75) + min(4.0, good * 0.8)
        if good:
            why.append(f"{int(good)} reaction(s)")
        if boring:
            points -= min(4.0, boring * 1.3)
            why.append(f"streamer chores ({int(boring)})")
        if good < 1 and n >= 12:
            points -= 1.5
            why.append("just talking, nothing happening")
        return round(points - 1.6, 2), why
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
        if n >= (45 if irl else 25) and good == 0 and action < 1:  # lots of calm talking: someone explaining
            points -= 1.5
            why.append("just talking")
        if wps < 0.15 and action < 1 and score < sensitivity * 1.3:  # almost nothing said, nothing going on
            points -= 1.0
            why.append("nothing happening")
    # with captions a moment needs a reaction or a strong score; without them only the score can tell
    return round(points - (1.6 if words else 1.0), 2), why


def worth_it(words, length, action=0.0, score=0.0, sensitivity=2.0, strict=0.0, irl=False, game="", learned=None):
    points, why = judge(words, length, action, score, sensitivity, irl, game, learned)
    return points >= strict, points, why


def snap_edges(words, start, end, peak, lead=6.0, tail=5.0):
    """Move the clip's start/end (seconds, in the same timeline as `words`) to pauses in the talking,
    so a clip never starts or ends mid-sentence. The start may move up to `lead` seconds earlier to
    catch the setup ("chat look at this guy…"), the end up to `tail` seconds later to let a reaction finish."""
    if not words:
        return start, end
    gaps = []  # (time, size) of each pause between words, plus before the first / after the last word
    gaps.append((max(0.0, words[0]["start"] - 0.25), words[0]["start"]))
    for a, b in zip(words, words[1:]):
        if b["start"] - a["end"] >= 0.35:
            gaps.append(((a["end"] + b["start"]) / 2, b["start"] - a["end"]))
    gaps.append((words[-1]["end"] + 0.3, 9.0))
    sentence_end = {round(w["end"], 2) for w in words if w["word"].rstrip()[-1:] in ".!?"}

    def best(lo, hi, aim):
        options = [(t, g) for t, g in gaps if lo <= t <= hi]
        if not options:
            return None
        # big pauses (a new sentence) win; then closest to where we aimed
        return min(options, key=lambda o: abs(o[0] - aim) - min(o[1], 1.5) * 2)[0]

    s = best(start - lead, min(start + 2.0, peak - 3), start - 1.0)
    if s is None:  # starts in the middle of a word: back up to that word's start
        s = next((w["start"] - 0.1 for w in words if w["start"] <= start < w["end"]), start)
    e = best(max(end - 2.0, peak + 2), end + tail, end + 0.5)
    if e is None:
        e = next((w["end"] + 0.25 for w in words if w["start"] < end <= w["end"]), end)
    for t in sentence_end:  # a sentence that ends just after the cut: let it finish
        if end < t <= e + 2 and t - e < 2:
            e = max(e, t + 0.25)
    s, e = max(0.0, s), max(e, s + 5)
    return s, e
