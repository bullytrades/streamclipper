"""Ready-to-post text for a clip: a catchy title, a full YouTube description and a TikTok caption.

The text is built from what we know about the moment:
  * what was said (auto captions) -> what kind of moment it was (scared, rage, win, fail, funny...)
  * the stream's title             -> which game (Roblox games are recognised by name)
  * why it was picked              -> loud reaction and/or chat going crazy
Every clip gets its own wording, and `variant` gives a fresh one ("🎲 New title" in the dashboard).
"""
import hashlib
import re

from . import store, titles, writer
from .profiles import profile_url

TITLE_MAX = 100       # YouTube's limit
TIKTOK_MAX = 2200     # TikTok caption limit

PLATFORM_NAMES = {"twitch": "Twitch", "youtube": "YouTube", "tiktok": "TikTok", "kick": "Kick"}

# Roblox experiences people search for (used for Roblox channels) (longest names first so "Blox Fruits" beats "Fruits").
GAMES = sorted([
    "99 Nights in the Forest", "Grow a Garden", "Steal a Brainrot", "Dress to Impress", "Blox Fruits",
    "Adopt Me", "Brookhaven", "Doors", "Pressure", "Murder Mystery 2", "MM2", "Arsenal", "Jailbreak",
    "Tower of Hell", "Bedwars", "Evade", "Piggy", "Rivals", "The Strongest Battlegrounds", "Natural Disaster",
    "Pet Simulator 99", "Pet Simulator", "Bee Swarm", "Da Hood", "Dead Rails", "Fisch", "Forsaken",
    "Mimic", "Rainbow Friends", "Break In", "Flee the Facility", "Royale High", "Shindo Life",
    "Anime Adventures", "Funky Friday", "Natural Disaster Survival", "Hide and Seek", "Obby",
    "MeepCity", "Bloxburg", "Prison Life", "Work at a Pizza Place", "Slap Battles", "Ink Game",
    "Blade Ball", "Survive the Killer", "Pls Donate", "Speed Draw", "Fashion Famous", "Grace",
    "Hunters", "Squid Game", "Find the Markers", "Natural Disasters",
    "Minecraft", "Fortnite", "GTA", "Valorant", "Among Us",
], key=len, reverse=True)

# kind of moment -> phrases that give it away in what was said (longer phrases count double)
MOODS = {
    "scared": ["scared", "jumpscare", "jump scare", "what was that", "behind me", "run run", "help me", "nope",
               "creepy", "i'm out", "im out", "terrified", "monster", "it's coming", "it's chasing", "get away",
               "ahh", "aaah"],
    "rage":   ["are you kidding", "you're kidding", "rigged", "i hate this", "no no no", "come on",
               "are you serious", "unbelievable", "this is trash", "i'm so mad", "i quit", "why does this",
               "what the heck", "bro what"],
    "win":    ["let's go", "lets go", "we did it", "i won", "we won", "first place", "clutch", "we got it",
               "finally", "no way", "victory", "i did it", "easy win", "gg"],
    "fail":   ["i died", "i'm dead", "im dead", "i fell", "oops", "i lost", "we lost", "my bad", "how did i",
               "nooo", "i messed up", "that was my", "why did i"],
    "funny":  ["haha", "lol", "lmao", "i'm crying", "im crying", "that's so funny", "i can't breathe", "bro",
               "what is he doing", "what is that"],
}

# specific things that happen in Roblox videos -> much better titles than a generic mood
# ({who} = streamer or "Bro", {in_game} = " in Doors" or "")
TOPICS = [
    (["scammed", "scam", "scammer"], ["{who} got SCAMMED{in_game} 💀", "Scamming gone WRONG{in_game} 😭"]),
    (["hacker", "hacking", "exploiter", "hacks"], ["{who} ran into a HACKER{in_game} 😱", "This HACKER ruined everything 💀"]),
    (["admin", "admin abuse", "admin commands"], ["{who} met an ADMIN{in_game} 😳", "ADMIN ABUSE gone wrong 💀"]),
    (["banned", "ban me", "get banned"], ["{who} almost got BANNED 💀", "This is how you get BANNED{in_game} 😭"]),
    (["robux"], ["{who} spent HOW much Robux?! 💸", "This cost {who} SO much Robux 😭"]),
    (["pay to win", "pay-to-win"], ["{fam} is SO pay to win 💀", "{who} found the most pay to win game 💸"]),
    (["dead game"], ["{the_game} is officially DEAD 💀", "RIP{game_name} 🪦"]),
    (["award"], ["{who} gave out the WORST award 🏆💀", "And the award goes to… 🏆😂"]),
    (["glitch", "bug", "glitched"], ["{who} found a CRAZY glitch{in_game} 🤯", "This glitch broke the game 💀"]),
    (["secret", "hidden"], ["{who} found a SECRET{in_game} 🤫", "Nobody knew about this secret{in_game} 🤯"]),
    (["troll", "trolling", "trolled"], ["{who} TROLLS everyone{in_game} 😂", "{who} got TROLLED so bad 💀"]),
    (["noob"], ["{who} pretended to be a NOOB 😂", "Noob vs Pro{in_game} 💀"]),
    (["1v1", "one v one"], ["{who} got 1v1'd{in_game} 🔥", "The CRAZIEST 1v1{in_game} 😱"]),
    (["trade", "trading", "traded"], ["{who}'s CRAZIEST trade{in_game} 🤑", "Was this trade a W or L? 🤔"]),
    (["rizz"], ["{who}'s rizz is CRAZY 💀", "{fam} rizz gone WRONG 😭"]),
    (["the cops", "police", "cops", "pd", "pursuit"], ["{who} vs the ENTIRE police force 🚔💀", "{who} tried to outrun the cops{in_game} 🚔😭"]),
    (["heist", "robbery", "rob the", "robbing"], ["{who}'s heist went HORRIBLY wrong 💰💀", "The WORST robbery ever{in_game} 💰😭"]),
    (["crashed", "car crash", "crash"], ["{who} crashed SO hard 💥😭", "That crash was NOT okay{in_game} 💥💀"]),
    (["lag", "lagging"], ["LAG ruined this for {who} 😭", "The worst lag ever{in_game} 💀"]),
    (["first time"], ["{who} plays{in_game} for the FIRST time 😂", "First time{in_game} gone WRONG 💀"]),
    (["promise not to die", "not going to die", "i won't die"], ["\"I promise not to die\" 💀", "{who} promised not to die… 💀"]),
    (["sus", "suss", "suspicious"], ["{who} shoots whoever looks SUS 💀", "Being SUS{in_game} went wrong 😂"]),
]

MOOD_TITLES = {
    "scared": ["{who} was NOT ready for this 😱", "{who} will never sleep again 😨", "{who} got the scare of a lifetime 💀",
               "{who}'s scream at the end 😭", "{who} said NOPE and left 💀", "{who} gets the WORST jumpscare 💀", "This scared {who} SO bad 😭",
               "{who} screamed so loud 😱", "Why did {who} have to see this 💀"],
    "rage":   ["{who} RAGES after this 😡", "{who} has had ENOUGH 😤", "{who} is about to uninstall 💀",
               "{who} lost it over THIS 😡", "{who} can't believe this happened 😤", "This made {who} lose it 😡",
               "{who} is DONE with this game 💀", "{who} almost threw the controller 😭"],
    "win":    ["{who} pulled off the IMPOSSIBLE 🔥", "{who} is actually CRACKED 🔥", "{who} made this look EASY 😎",
               "{who} did NOT miss 🎯", "{who}'s most INSANE clutch 🤯", "{who} actually did it 😱🔥",
               "Nobody expected {who} to win this 🏆", "{who} goes CRAZY after this 🔥"],
    "fail":   ["{who}'s BIGGEST fail 💀", "{who} will never live this down 😭", "{who} fumbled SO hard 💀",
               "{who} thought this would work 😭", "{who} instantly regretted this 😭", "This went SO wrong for {who} 💀",
               "{who} had one job 😂", "How did {who} mess this up 😭"],
    "funny":  ["{who} can't stop laughing 😂", "{who} is TOO funny for this 😭", "{who} had me DYING 😂",
               "{who} broke the whole stream 😂", "{who}'s FUNNIEST moment 😂", "{who} completely loses it 😂",
               "I can't believe {who} said this 💀", "{who} had chat CRYING 😂"],
    "chat":   ["Chat went CRAZY over this 😱", "{who}'s chat could NOT believe this 💀", "This broke {who}'s chat 🤯"],
    "hype":   ["{who} was NOT ready 💀", "{who} did NOT expect this 😱", "{who} can't believe what happened 🤯",
               "{who}'s reaction is EVERYTHING 😭", "{who} goes CRAZY 😱", "{who}'s most INSANE moment 🤯",
               "This is why we watch {who} 😂"],
}

HOOKS = {
    "scared": "{who} was just minding their business{in_game}… then THIS happened 😱",
    "rage":   "{who} could NOT handle this{in_game} 😡",
    "win":    "{who} pulled off something nobody saw coming{in_game} 🔥",
    "fail":   "{who} really thought this would work{in_game} 💀",
    "funny":  "{who} had the whole stream dying of laughter{in_game} 😂",
    "chat":   "This moment{in_game} made {who}'s chat explode 🤯",
    "hype":   "One of {who}'s craziest moments{in_game} 🤯",
}

QUESTIONS = {
    "scared": "Would you have survived this? 👇",
    "rage":   "Would you have raged too? 😤👇",
    "win":    "Could YOU pull this off? 🔥👇",
    "fail":   "Rate this fail from 1-10 💀👇",
    "funny":  "Tag a friend who would laugh at this 😂👇",
    "chat":   "What would you have typed in chat? 👇",
    "hype":   "W or L? Tell me in the comments 👇",
}

# words that point to a game even when its name isn't said
GAME_HINTS = {"Murder Mystery 2": ["murderer", "sheriff", "the murder", "innocent"],
              "Doors": ["seek", "figure", "rush", "ambush"],
              "99 Nights in the Forest": ["the deer", "lost children", "campfire"],
              "Grow a Garden": ["seeds", "my garden", "harvest"]}

# things everyone says - too generic to be a title on their own
GENERIC = {"oh my god", "oh my gosh", "what", "no way", "bro", "wait", "what the", "let's go", "lets go",
           "yes", "no", "okay", "what is that", "oh no", "come on", "what was that", "are you serious"}

FILLER = ("so ", "anyway", "um", "uh", "basically", "like ", "and ", "okay", "ok ", "i mean", "well ", "yeah ")
OUTRO_WORDS = ("subscribe", "next one", "next video", "bye", "see you", "thanks for watching", "link in")


def _who(clip, streamers):
    """(platform, login name, display name) of the clip's streamer."""
    plat, _, name = (clip.get("streamer") or "").partition("/")
    if not name:
        return None, None, None
    for s in streamers:
        if s["platform"] == plat and s["name"].lower() == name.lower():
            return plat, s["name"], s.get("display") or s["name"]
    return plat, name, name


def _tag(text):
    t = re.sub(r"[^0-9A-Za-z_]", "", text or "")
    return f"#{t.lower()}" if t else ""


def _trim(text, n):
    return text if len(text) <= n else text[: n - 1].rstrip(" ,.!?") + "…"


def _has(text, word):
    if re.search(r"(?<![a-z])" + re.escape(word) + r"(?![a-z])", text):
        return True
    squashed = word.replace(" ", "")  # "Meep City" said / typed with a space still counts as MeepCity
    return len(squashed) > 5 and squashed in text.replace(" ", "")


def _said(clip):
    return " ".join([clip.get("quote") or "", clip.get("transcript") or ""]).lower()


def channel_game(settings):
    """The game a channel is about ('Roblox', 'GTA', ...): the loadout's Game setting, else guessed from its
    hashtags and channel name. '' = a general gaming channel."""
    settings = settings or {}
    g = (settings.get("main_game") or "").strip()
    if g:
        if re.fullmatch(r"(?i)irl|in real life|just chatting|irl streams?|real life", g):
            return "IRL"
        if re.fullmatch(r"(?i)gta\s*(6|vi)?|grand theft auto( vi| 6)?", g):
            return "GTA 6"
        if re.fullmatch(r"(?i)gta\s*(5|v|online)|grand theft auto (v|5)", g):
            return "GTA V"
        if g.lower() == "roblox":
            return "Roblox"
        return g if g != g.lower() else g.title()  # "fortnite" -> "Fortnite"
    text = " ".join([settings.get("hashtags") or "", settings.get("channel_name") or ""]).lower()
    if re.search(r"(?<![a-z])irl(?![a-z])|streets?\b|in real life", text):  # e.g. "Clip The Streets"
        return "IRL"
    if re.search(r"gta|grandtheft|vice ?city|leonida|\bls\b", text):
        return "GTA 6"
    if "roblox" in text or "blox" in text:
        return "Roblox"
    return ""


def find_game(clip, settings):
    """The game being played: from the stream title, else from what was said, else the channel's game."""
    title = re.sub(r"^🔴 LIVE [^·]*· ", "", clip.get("title") or "").lower()
    fam = channel_game(settings)
    if fam and fam != "Roblox":  # GTA 6 (or any non-Roblox) channel: it's always that game
        return fam
    for text in (title, _said(clip)):
        for g in GAMES:
            if _has(text, g.lower()):
                return g
    said = _said(clip)
    for g, hints in GAME_HINTS.items():
        if sum(_has(said, h) for h in hints) >= 1 and ("roblox" in title or g == "Murder Mystery 2"):
            return g
    if fam == "Roblox" or "roblox" in title or "roblox" in _said(clip):
        return "Roblox"
    return None


def find_mood(clip):
    """What kind of moment this is: scared / rage / win / fail / funny / chat / hype."""
    text = _said(clip)
    best, hits = None, 0
    for mood, words in MOODS.items():
        n = sum((2 if " " in w else 1) for w in words if _has(text, w))
        if n > hits:
            best, hits = mood, n
    if best:
        return best
    reason = clip.get("reason") or ""
    if "chat" in reason and "loud" not in reason:
        return "chat"
    return "hype"


def find_topic_key(clip):
    """Short name of what happened ('scammed', 'hacker', 'sus'...) or None."""
    text = " ".join([_said(clip), (clip.get("title") or "").lower()])
    for words, _ in TOPICS:
        if any(_has(text, w) for w in words):
            return words[0]
    return None


def find_topic(clip):
    """Title templates for the most specific thing that happened (scam, hacker, glitch...), or []."""
    text = " ".join([_said(clip), (clip.get("title") or "").lower()])
    for words, options in TOPICS:
        if any(_has(text, w) for w in words):
            return options
    return []


def best_quote(clip, max_words=12):
    """The punchiest thing said in the clip, for a quote title - or '' if nothing is good enough."""
    text = (clip.get("transcript") or "").strip()
    peak = (clip.get("quote") or "").strip("“”\" ")
    parts = []
    for sent in re.split(r"(?<=[.!?])\s+", text):
        # captions often miss full stops: "...basically deaf So when I..." -> split before "So"
        for piece in re.split(r"(?<=[a-z,])\s+(?=(?!I\b|I')[A-Z])", sent):
            if len(piece.split()) > max_words:  # still too long: try the pieces between commas
                parts += [x.strip() for x in piece.split(",") if x.strip()]
                parts.append(re.sub(r"^.*,\s*", "", piece))  # and the last clause on its own
            parts.append(piece.strip())
    if peak:
        parts.append(peak)
    best, best_score = "", 1.5
    topic_words = next((ws for ws, _ in TOPICS if any(_has(_said(clip), w) for w in ws)), [])
    for p in parts:
        words = p.split()
        low = p.lower()
        while words:  # drop "Anyways," "So" "I mean," ... at the start
            head = " ".join(words).lower()
            f = next((f for f in FILLER if head.startswith(f.strip())), None)
            if not f:
                break
            words = words[len(f.strip().split()):]
            if words and words[0] in (",",):
                words = words[1:]
        p = " ".join(words)
        low = p.lower()
        if not 3 <= len(words) <= max_words or any(w in low for w in OUTRO_WORDS):
            continue
        if re.sub(r"[^a-z' ]", "", low).strip() in GENERIC:
            continue
        score = 3 - abs(len(words) - 6) * (0.25 if max_words <= 12 else 0.1)
        score += 2 if p.endswith("!") else 1 if p.endswith("?") else 0
        score += sum(1 for w in words if len(w) > 2 and w.isupper())
        score += 2 if any(_has(low, w) for ws in MOODS.values() for w in ws) else 0
        score += 1 if p == peak else 0
        score += 3 if any(_has(low, w) for w in topic_words) else 0  # backs up the title
        score -= 2 if low.startswith(FILLER) else 0
        if score > best_score:
            best, best_score = p, score
    best = best.strip(" .")
    return best[0].upper() + best[1:] if best else ""


def _pick(options, clip, variant):
    """The same video always gets the same wording, unless a new variant is asked for."""
    seed = int(hashlib.md5(((clip.get("files") or ["x"])[0]).encode()).hexdigest(), 16)
    return options[(seed + variant) % len(options)]


def _fill(template, who, game, fam=""):
    in_game = f" in {game}" if game and game != fam else ""
    t = template.replace("{who}'s", "{who}’s")
    if who is None:  # unknown streamer: "Bro was NOT ready" reads naturally on Shorts
        if "{who}" in t and not t.startswith("{who}"):
            return None  # "This scared Bro SO bad" doesn't - skip those
        t = t.replace("{who}’s", "Bro’s").replace("{who}", "Bro")
    specific = game if game and game != fam else ""
    return t.format(who=who or "Bro", in_game=in_game, game_name=f" {specific}" if specific else "",
                    the_game=specific or (f"This {fam} game" if fam else "This game"), fam=fam or "Gaming")


def find_thing(clip):
    """Something specific from the clip to build a title around ('the cops', 'a helicopter'), or None."""
    text = " ".join([_said(clip), re.sub(r"^🔴 LIVE [^·]*· ", "", clip.get("title") or "").lower()])
    for words, thing in titles.THINGS:
        if any(_has(text, w) for w in words):
            return thing
    return None


def title_candidates(clip, display, settings=None):
    """Every title idea for a clip as (style, text), in this clip's own order.
    Styles are mixed per clip, so one clip may lead with a quote, the next with a POV, the next with a topic."""
    settings = settings or {}
    mood, game, fam = find_mood(clip), find_game(clip, settings), channel_game(settings)
    emoji = {"scared": "😱", "rage": "😡", "win": "🔥", "fail": "💀"}.get(mood, "😂")
    rng = writer.rng_for(clip)
    quote = best_quote(clip)
    if quote and len(quote) > 60:
        quote = ""
    thing = find_thing(clip)

    def fill(t):
        if "{quote}" in t and not quote or "{thing}" in t and not thing:
            return None
        t = t.replace("{quote}", (quote or "").replace("{", "").replace("}", "")).replace("{thing}", thing or "")
        out = _fill(t, display, game, fam)
        return out[0].upper() + out[1:] if out else out

    tiers = []  # (weight, [(style, text)...])
    topic = find_topic(clip)
    if topic:
        tiers.append((3, [(t, fill(t)) for t in topic]))
    if thing:
        tiers.append((3, [(t, fill(t)) for t in rng.sample(titles.THING_TITLES, 5)]))
    if quote:
        fits = [t for t in titles.QUOTE_TITLES
                if mood in ("fail", "scared", "rage") or not any(w in t for w in ("famous last", "disaster"))]
        tiers.append((3, [(t, fill(t)) for t in rng.sample(fits, min(4, len(fits)))]
                      + [(f"q{emoji}", f"\"{quote}\" {emoji}")]))
    for f, pool in titles.FAM_TITLES.items():
        if fam == f:
            tiers.append((1.5, [(t, fill(t)) for t in rng.sample(pool, 4)]))
    pool = titles.MOOD_TITLES.get(mood, titles.MOOD_TITLES["hype"])
    tiers.append((2, [(t, fill(t)) for t in rng.sample(pool, len(pool))]))
    tiers = [(w, [x for x in items if x[1]]) for w, items in tiers]
    tiers = [(w, items) for w, items in tiers if items]

    out = []
    while tiers:  # draw styles at random (weighted) until every idea is used
        i = rng.choices(range(len(tiers)), weights=[w for w, _ in tiers])[0]
        out.append(tiers[i][1].pop(0))
        tiers = [(w, items) for w, items in tiers if items]
    if "{game_name}" in " ".join(topic) and not (game and game != fam):
        out = [o for o in out if "RIP 🪦" not in o[1]]
    # name the game when we know it and it isn't in the title yet
    named = []
    for style, o in out:
        low = o.lower()
        says_game = any(w in low for w in ("gta", "vice city", "leonida", "roblox", (game or "?").lower()))
        # name the game now and then, where it reads naturally (not after a full stop, not in POV/quotes)
        if (game and game != fam and not says_game and len(o) < 55 and '"' not in o and ". " not in o and "…" not in o and "→" not in o
                and not low.startswith(("pov", "nobody", "wait", "rate", "tag", "w or l", "watch"))
                and writer.rng_for({"files": [style + o]}).random() < 0.4):
            m = EMOJI_END.match(o)
            o = f"{m.group(1)} in {game}{m.group(2)}" if m and '"' not in o else o + f" | {game}"
        named.append((style, o))
    seen, uniq = set(), []
    for style, o in named:
        if o not in seen:
            seen.add(o)
            uniq.append((style, o))
    return uniq


def title_options(clip, display, settings=None):
    """Every title idea for a clip, best first."""
    return [t for _, t in title_candidates(clip, display, settings)]


# which idea each clip starts on, so clips next to each other never share a style or opening words
_PLAN = {"key": None, "start": {}}


def _opening(text):
    return " ".join(re.sub(r"[^a-z0-9 ]", "", text.lower().replace("{who}", "")).split()[:2])


def title_plan(clips, settings, streamers):
    """{clip file: index of its first title idea}. Clips are walked oldest first; each one takes its first
    idea whose style and opening words weren't used by the 25 clips before it."""
    clips = sorted((c for c in clips if c.get("files") and not c.get("long")), key=lambda c: c.get("created", 0))
    key = (tuple(c["files"][0] for c in clips), settings.get("channel_name"), settings.get("hashtags"),
           settings.get("main_game"))
    if _PLAN["key"] == key:
        return _PLAN["start"]
    start, recent = {}, []
    for c in clips:
        try:
            _, _, display = _who(c, streamers)
            cands = title_candidates(c, display, settings)
        except Exception:  # noqa: BLE001 - one odd clip must not break the others
            continue
        used = {s for s, _ in recent[-25:]} | {o for _, o in recent[-25:]}
        pick = next((i for i, (style, text) in enumerate(cands)
                     if style not in used and _opening(text) not in used), 0)
        start[c["files"][0]] = pick
        if cands:
            recent.append((cands[pick][0], _opening(cands[pick][1])))
    _PLAN.update(key=key, start=start)
    return start


EMOJI_END = re.compile(r"^(.*?)(\s*[\U0001F000-\U0001FFFF\u2600-\u27BF]+)$")


def make_title(clip, display, vertical, settings=None, variant=0):
    options = title_options(clip, display, settings)
    first = _PLAN["start"].get((clip.get("files") or [""])[0], 0)
    base = options[(first + variant) % len(options)]
    game, fam = find_game(clip, settings or {}), channel_game(settings)
    tags = []
    main = fam or ("Roblox" if game == "Roblox" or game in GAMES else "")
    if game and main and main.lower().replace(" ", "") not in base.lower().replace(" ", ""):
        tags.append(_tag(main))
    if vertical and (clip.get("end", 0) - clip.get("start", 0)) <= 180:  # Shorts can be up to 3 minutes
        tags.append("#shorts")
    return _trim(f"{base} {' '.join(tags)}".strip(), TITLE_MAX)


def _clock(sec):
    sec = int(sec)
    return f"{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}" if sec >= 3600 else f"{sec // 60}:{sec % 60:02d}"


LONG_TITLES = [
    "{n} FUNNIEST {game} Moments 😂{by}",
    "Best {game} Moments of the Week 🔥{by}",
    "{game} Moments That Made Me Cry Laughing 😭{by}",
    "The CRAZIEST {game} Clips You'll Ever See 🤯{by}",
    "{n} Times {game} Streamers Lost It 💀",
]


def long_text(video, settings, streamers, variant=0):
    """Title + description with chapters for a long video made from several clips."""
    parts = video.get("parts") or []
    db_clips = {c["files"][0]: c for c in store.load()["clips"] if c.get("files")}
    names, credits = [], []
    for part in parts:
        plat, name, display = _who({"streamer": part.get("streamer")}, streamers)
        if name and (plat, name) not in [(c[0], c[1]) for c in credits]:
            credits.append((plat, name, display))
    names = [c[2] for c in credits]
    games = [find_game(db_clips.get(p["file"], {}), settings) for p in parts]
    games = [g for g in games if g]
    fam = channel_game(settings)
    base = fam or "Gaming"
    game = max(set(games), key=games.count) if games else base
    if game != base and games.count(game) < len(parts):  # only name a game if every clip is from it
        game = base
    by = f" ft. {', '.join(names[:2])}" if 1 <= len(names) <= 2 else ""
    title = _pick(LONG_TITLES, video, variant).format(n=len(parts), game=game, by=by)
    title = _trim(title, TITLE_MAX)
    channel = (settings.get("channel_name") or "").strip()
    tags = [t for t in (settings.get("hashtags") or "").split() if t.startswith("#") and t.lower() != "#shorts"]
    tags = list(dict.fromkeys(tags + [_tag(n) for _, n, _ in credits][:5] + [_tag(game)]
                              + ["#compilation", "#funnymoments"]))

    lines = [f"The funniest {game} moments{' from ' + ', '.join(names[:3]) if names else ''} in one video 😂",
             "Which clip was your favourite? Tell me in the comments! 👇", "", "⏱️ Chapters"]
    for i, part in enumerate(parts, 1):
        chapter = re.sub(r"\s*#\w+", "", part.get("title") or f"Clip {i}").strip()
        lines.append(f"{_clock(part['at'])} {chapter}")
    lines.append("")
    if credits:
        lines.append("🎥 All credit to the streamers - go follow them!")
        for plat, name, display in credits:
            lines.append(f"• {display}: {profile_url(plat, name)}")
        lines.append("")
    if channel:
        lines.append(f"🔔 Subscribe to {channel} for the funniest {fam + ' ' if fam else ''}clips every day!")
    lines.append("👍 Like if you laughed at least once & comment who we should clip next!")
    keywords = [f"{game} funny moments", f"{game} compilation"]
    keywords += [f"{fam} funny moments", f"{fam} compilation"] if fam and game != fam else []
    keywords += [f"{n} funny moments" for n in names[:3]]
    lines += ["", "All clips belong to their original creators.", "", " ".join(tags[:8])]
    tag_words = list(dict.fromkeys(k.lower() for k in keywords + [game, fam, "funny moments", "compilation"]
                                   + names + ([channel] if channel else []) if k))
    return {"title": title, "description": "\n".join(lines).strip(),
            "caption": _trim(f"{title} {' '.join(tags)} #fyp", TIKTOK_MAX),
            "tags": ", ".join(tag_words)[:480],
            "file": video["files"][0], "vertical": False, "long": True, "posted": video.get("posted") or [],
            "mood": "long", "game": game}


SHORT_MAX = 180  # YouTube Shorts can be up to 3 minutes


def short_ok(clip):
    """A long video short enough to also post as a Short."""
    return (clip.get("end", 0) or 0) - (clip.get("start", 0) or 0) <= SHORT_MAX


def post_text(clip, settings, streamers, variant=0, fmt=None):
    """fmt: 'short' (9:16 video, #shorts) / 'wide' (the normal 16:9 video) / None = Short when there is one."""
    if clip.get("long"):
        has_v = any("vertical" in f for f in clip.get("files") or [])
        if not (fmt == "short" and short_ok(clip) and has_v):  # the normal long video, with chapters
            out = long_text(clip, settings, streamers, variant)
            out.update(has_vertical=has_v, fmt="wide", short_ok=short_ok(clip))
            return out
    plat, name, display = _who(clip, streamers)
    files = clip.get("files") or []
    has_vertical = next((f for f in files if "vertical" in f), None)
    vertical_file = None if fmt == "wide" else has_vertical
    file = vertical_file or (files[0] if files else None)
    channel = (settings.get("channel_name") or "").strip()
    mood, game, fam = find_mood(clip), find_game(clip, settings), channel_game(settings)
    title = make_title(clip, display, bool(vertical_file), settings, variant)
    from . import trends
    hot = trends.matching(clip, fam)  # trending right now AND really what this clip is about
    if hot and hot[0].lower() not in title.lower() and variant % 3 != 2:  # (every 3rd 🎲 leaves it out)
        m = re.match(r"^(.*?)(\s*(?:#\w+\s*)*)$", title)
        body, tail = (m.group(1), m.group(2)) if m else (title, "")
        if len(body) + len(hot[0]) + len(tail) + 3 <= 95:
            title = f"{body} | {hot[0]}{tail}"
    clean_title = re.sub(r"\s*#\w+", "", title).strip()

    core = [_tag(fam)] if fam else (["#roblox"] if game == "Roblox" else [])
    if game and game != fam:
        core.append(_tag(game))
    for h in hot[:1]:
        core.append(_tag(h))
    if vertical_file:
        core.append("#shorts")
    if name:
        core.append(_tag(display or name))
    user_tags = [t for t in (settings.get("hashtags") or "").split() if t.startswith("#")]
    tags = writer.hashtags(core, mood, user_tags, clip, variant, fam=fam)
    quote = best_quote(clip, max_words=20)  # the description has room for a longer line
    url = profile_url(plat, name) if name else None
    description = writer.description(
        clip, display=display, game=game, fam=fam, mood=mood, topic=find_topic_key(clip), quote=quote,
        title=clean_title, url=url, platform=PLATFORM_NAMES.get(plat, plat or ""), channel=channel,
        tags=tags, variant=variant)
    caption = writer.tiktok_caption(clip, title=clean_title, quote=best_quote(clip), mood=mood, tags=tags,
                                    display=display, platform=PLATFORM_NAMES.get(plat, plat or ""),
                                    variant=variant, fam=fam, thing=find_thing(clip), channel=channel)

    keywords = []
    if display:
        keywords += [f"{display} funny moments", f"{display} clips", display]
    word = (fam or "gaming").lower()
    if game:
        keywords += [f"{game} funny moments", f"{game} moments", f"{word} funny moments", game]
        keywords += [fam] if fam else []
    keywords += [{"scared": f"{word} scary moments", "rage": f"{word} rage", "win": f"{word} clutch",
                  "fail": f"{word} fails"}.get(mood, f"{word} funny"), f"{word} shorts", "funny moments"]
    if channel:
        keywords.append(channel)
    keywords[:0] = hot[:2]
    tag_words = list(dict.fromkeys(k.lower() for k in keywords))
    return {"title": title, "description": description, "caption": _trim(caption, TIKTOK_MAX),
            "tags": ", ".join(tag_words)[:480], "file": file, "vertical": bool(vertical_file),
            "posted": clip.get("posted") or [], "mood": mood, "game": game,
            "has_vertical": bool(has_vertical), "fmt": "short" if vertical_file else "wide",
            "short_ok": True, "long": bool(clip.get("long")),
            "trending": [{"phrase": p["phrase"], "match": p["phrase"] in hot} for p in trends.get(fam)[:8]],
            "options": len(title_options(clip, display, settings))}
