"""Ready-to-post text for a clip: a catchy title, a full YouTube description and a TikTok caption.

The text is built from what we know about the moment:
  * what was said (auto captions) -> what kind of moment it was (scared, rage, win, fail, funny...)
  * the stream's title             -> which game (Roblox games are recognised by name)
  * why it was picked              -> loud reaction and/or chat going crazy
Every clip gets its own wording, and `variant` gives a fresh one ("🎲 New title" in the dashboard).
"""
import hashlib
import re

from . import store
from .profiles import profile_url

TITLE_MAX = 100       # YouTube's limit
TIKTOK_MAX = 2200     # TikTok caption limit

PLATFORM_NAMES = {"twitch": "Twitch", "youtube": "YouTube", "tiktok": "TikTok", "kick": "Kick"}

# Roblox experiences people search for (longest names first so "Blox Fruits" beats "Fruits").
GAMES = sorted([
    "99 Nights in the Forest", "Grow a Garden", "Steal a Brainrot", "Dress to Impress", "Blox Fruits",
    "Adopt Me", "Brookhaven", "Doors", "Pressure", "Murder Mystery 2", "MM2", "Arsenal", "Jailbreak",
    "Tower of Hell", "Bedwars", "Evade", "Piggy", "Rivals", "The Strongest Battlegrounds", "Natural Disaster",
    "Pet Simulator 99", "Pet Simulator", "Bee Swarm", "Da Hood", "Dead Rails", "Fisch", "Forsaken",
    "Mimic", "Rainbow Friends", "Break In", "Flee the Facility", "Royale High", "Shindo Life",
    "Anime Adventures", "Funky Friday", "Natural Disaster Survival", "Hide and Seek", "Obby",
    "Minecraft", "Fortnite", "GTA", "Valorant", "Among Us",
], key=len, reverse=True)

# kind of moment -> words that give it away in the transcript
MOODS = {
    "scared": ["scared", "jumpscare", "jump scare", "what was that", "behind me", "run", "help me", "nope",
               "creepy", "oh my god", "omg", "i'm out", "im out", "terrified", "monster", "it's coming"],
    "rage":   ["are you kidding", "you're kidding", "why", "stop", "this game", "rigged", "i hate", "no no no",
               "come on", "seriously", "what the", "are you serious", "unbelievable", "trash"],
    "win":    ["let's go", "lets go", "yes", "we did it", "won", "first place", "clutch", "gg", "we got it",
               "finally", "easy", "ez", "insane", "no way"],
    "fail":   ["died", "dead", "i fell", "fell", "oops", "lost", "bruh", "my bad", "how did i", "nooo", "noo"],
    "funny":  ["haha", "lol", "lmao", "laugh", "funny", "bro", "dude", "what is he", "what is that"],
}

TITLES = {
    "scared": ["{who} was NOT ready for this 😱", "{who} gets the WORST jumpscare 💀", "This scared {who} SO bad 😭",
               "{who} screamed so loud 😱", "Why did {who} have to see this 💀"],
    "rage":   ["{who} RAGES after this 😡", "{who} can't believe this happened 😤", "This made {who} lose it 😡",
               "{who} is done with this game 💀", "{who} almost threw the controller 😭"],
    "win":    ["{who} pulled off the IMPOSSIBLE 🔥", "{who}'s most INSANE clutch 🤯", "{who} actually did it 😱🔥",
               "Nobody expected {who} to win this 🏆", "{who} goes CRAZY after this 🔥"],
    "fail":   ["{who}'s BIGGEST fail 💀", "{who} instantly regretted this 😭", "This went SO wrong for {who} 💀",
               "{who} had one job 😂", "How did {who} mess this up 😭"],
    "funny":  ["{who} can't stop laughing 😂", "{who}'s FUNNIEST moment 😂", "{who} completely loses it 😂",
               "I can't believe {who} said this 💀", "{who} had chat CRYING 😂"],
    "chat":   ["Chat went CRAZY over this 😱", "{who}'s chat could NOT believe this 💀", "This broke {who}'s chat 🤯",
               "Chat spammed W after this 🔥"],
    "hype":   ["{who}'s most INSANE moment 🤯", "{who} goes CRAZY 😱", "{who} was NOT ready 💀",
               "This is why we watch {who} 😂"],
}

HOOKS = {
    "scared": "{who} was just minding their business{game_in}... then THIS happened 😱",
    "rage":   "{who} could NOT handle this{game_in} 😡",
    "win":    "{who} pulled off something nobody saw coming{game_in} 🔥",
    "fail":   "{who} really thought this would work{game_in} 💀",
    "funny":  "{who} had the whole stream dying of laughter{game_in} 😂",
    "chat":   "This moment{game_in} made {who}'s chat explode 🤯",
    "hype":   "One of {who}'s craziest moments{game_in} 🤯",
}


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
    return re.search(r"(?<![a-z])" + re.escape(word) + r"(?![a-z])", text) is not None


def find_game(clip, settings):
    """Name of the game being played, from the stream title (or 'Roblox' if the channel is about Roblox)."""
    title = re.sub(r"^🔴 LIVE [^·]*· ", "", clip.get("title") or "")
    for g in GAMES:
        if _has(title.lower(), g.lower()):
            return g
    if "roblox" in title.lower() or "roblox" in (settings.get("hashtags") or "").lower():
        return "Roblox"
    return None


def find_mood(clip):
    """What kind of moment this is: scared / rage / win / fail / funny / chat / hype."""
    text = " ".join([clip.get("quote") or "", clip.get("transcript") or ""]).lower()
    best, hits = None, 0
    for mood, words in MOODS.items():
        n = sum(_has(text, w) for w in words)
        if n > hits:
            best, hits = mood, n
    if best:
        return best
    reason = clip.get("reason") or ""
    if "chat" in reason and "loud" not in reason:
        return "chat"
    return "hype"


def _pick(options, clip, variant):
    """The same clip always gets the same wording, unless a new variant is asked for."""
    seed = int(hashlib.md5(((clip.get("files") or ["x"])[0]).encode()).hexdigest(), 16)
    return options[(seed + variant) % len(options)]


def _clean_quote(clip):
    q = (clip.get("quote") or "").strip("“”\" .")
    return q if 6 <= len(q) <= 70 else ""


def make_title(clip, display, vertical, settings=None, variant=0):
    settings = settings or {}
    who = display or "He"
    mood, game = find_mood(clip), find_game(clip, settings)
    options = [t.format(who=who) for t in TITLES[mood]]
    quote = _clean_quote(clip)
    if quote:  # what they said is often the best title - offer it as a choice too
        emoji = {"scared": "😱", "rage": "😡", "win": "🔥", "fail": "💀"}.get(mood, "😂")
        options += [f"“{quote}” {emoji}" + (f" | {display}" if display else ""),
                    f"{who}: “{quote}” {emoji}"]
    base = _pick(options, clip, variant)
    if game and game.lower() not in base.lower():
        base = _add_game(base, game)
    if vertical and (clip.get("end", 0) - clip.get("start", 0)) <= 180:  # Shorts can be up to 3 minutes
        base += " #shorts"
    return _trim(base, TITLE_MAX)


EMOJI_END = re.compile(r"^(.*?)(\s*[\U0001F000-\U0001FFFF\u2600-\u27BF]+)$")


def _add_game(title, game):
    """'xQc was NOT ready 😱' -> 'xQc was NOT ready in Doors 😱' (only if it stays short)."""
    extra = " (Roblox)" if game == "Roblox" else f" in {game}"
    if len(title) + len(extra) > 75:
        return title
    if "“" in title:
        return title
    m = EMOJI_END.match(title)
    return f"{m.group(1)}{extra}{m.group(2)}" if m else title + extra


def _summary(clip, who, game):
    """One or two lines saying what happens, using the captions if we have them."""
    words = (clip.get("transcript") or "").split()
    if len(words) >= 6:
        said = " ".join(words[:45]) + ("…" if len(words) > 45 else "")
        return f"💬 What {who} said: “{said}”"
    return ""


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
    game = max(set(games), key=games.count) if games else "Roblox"
    if game != "Roblox" and games.count(game) < len(parts):  # only name a game if every clip is from it
        game = "Roblox"
    by = f" ft. {', '.join(names[:2])}" if 1 <= len(names) <= 2 else ""
    title = _pick(LONG_TITLES, video, variant).format(n=len(parts), game=game, by=by)
    title = _trim(title, TITLE_MAX)
    channel = (settings.get("channel_name") or "").strip()
    tags = [t for t in (settings.get("hashtags") or "").split() if t.startswith("#") and t.lower() != "#shorts"]
    tags = list(dict.fromkeys(tags + [_tag(n) for _, n, _ in credits][:5] + ([_tag(game)] if game != "Roblox" else [])
                              + ["#compilation", "#funnymoments"]))

    lines = [f"The funniest {game} moments{' from ' + ', '.join(names[:3]) if names else ''} in one video 😂",
             "Which clip was your favourite? Tell me in the comments! 👇", "", "⏱️ Chapters"]
    for i, part in enumerate(parts, 1):
        chapter = re.sub(r"\s*#shorts", "", part.get("title") or f"Clip {i}")
        lines.append(f"{_clock(part['at'])} {chapter}")
    lines.append("")
    if credits:
        lines.append("🎥 All credit to the streamers - go follow them!")
        for plat, name, display in credits:
            lines.append(f"• {display}: {profile_url(plat, name)}")
        lines.append("")
    if channel:
        lines.append(f"🔔 Subscribe to {channel} for the funniest Roblox clips every day!")
    lines.append("👍 Like if you laughed at least once & comment who we should clip next!")
    keywords = [f"{game} funny moments", f"{game} compilation"]
    keywords += ["roblox funny moments", "roblox compilation"] if game != "Roblox" else []
    keywords += [f"{n} funny moments" for n in names[:3]]
    lines += ["", "Search: " + ", ".join(dict.fromkeys(keywords)),
              "", "All clips belong to their original creators.", "", " ".join(tags)]
    tag_words = list(dict.fromkeys(k.lower() for k in keywords + [game, "roblox", "funny moments", "compilation"]
                                   + names + ([channel] if channel else [])))
    return {"title": title, "description": "\n".join(lines).strip(),
            "caption": _trim(f"{title} {' '.join(tags)} #fyp", TIKTOK_MAX),
            "tags": ", ".join(tag_words)[:480],
            "file": video["files"][0], "vertical": False, "long": True, "posted": video.get("posted") or [],
            "mood": "long", "game": game}


def post_text(clip, settings, streamers, variant=0):
    if clip.get("long"):
        return long_text(clip, settings, streamers, variant)
    plat, name, display = _who(clip, streamers)
    who = display or "this streamer"
    files = clip.get("files") or []
    vertical_file = next((f for f in files if "vertical" in f), None)
    file = vertical_file or (files[0] if files else None)
    channel = (settings.get("channel_name") or "").strip()
    mood, game = find_mood(clip), find_game(clip, settings)

    tags = [t for t in (settings.get("hashtags") or "").split() if t.startswith("#")]
    extra = [_tag(name)] if name else []
    if game and game != "Roblox":
        extra.append(_tag(game))
    extra.append({"scared": "#scary", "rage": "#rage", "win": "#clutch", "fail": "#fail"}.get(mood, "#funnymoments"))
    tags = list(dict.fromkeys(tags + extra))  # no duplicates, keep order

    title = make_title(clip, display, bool(vertical_file), settings, variant)
    game_in = f" in {game}" if game and game != "Roblox" else (" on Roblox" if game else "")
    lines = [HOOKS[mood].format(who=who, game_in=game_in)]
    summary = _summary(clip, who, game)
    if summary:
        lines += ["", summary]
    lines += ["", "👀 Watch till the end!"]
    lines.append("")
    if name:
        lines.append(f"🎥 All credit to {display}: {profile_url(plat, name)}")
        lines.append(f"   Go follow {display} on {PLATFORM_NAMES.get(plat, plat)}!")
    if clip.get("source") and clip.get("source") != (profile_url(plat, name) if name else None):
        lines.append(f"📺 Full stream: {clip['source']}")
    lines.append("")
    if channel:
        lines.append(f"🔔 Subscribe to {channel} for the funniest "
                     f"{'Roblox ' if game else ''}clips every day!")
    lines.append("👍 Like if this made you laugh & comment who we should clip next!")
    keywords = [f"{who} funny moments", f"{who} clips", f"best of {who}"]
    if game:
        keywords += [f"{game} funny moments", f"{game} highlights"]
        if game != "Roblox":
            keywords.append("roblox funny moments")
    lines += ["", "Search: " + ", ".join(keywords),
              "", "All clips belong to their original creators.", "", " ".join(tags)]
    description = "\n".join(lines).strip()

    tiktok_tags = " ".join(t for t in tags if t.lower() != "#shorts")
    tiktok_tags += "" if "#fyp" in tiktok_tags.lower() else " #fyp #foryou"
    caption = f"{title.replace(' #shorts', '')} {tiktok_tags}".strip()
    if name:
        caption += f"\n🎥 {display} on {PLATFORM_NAMES.get(plat, plat)}"
    tag_words = keywords + [t.lstrip("#") for t in tags if t.lower() != "#shorts"] + ([channel.lower()] if channel else [])
    tag_words = list(dict.fromkeys(w.lower() for w in tag_words))
    return {"title": title, "description": description, "caption": _trim(caption, TIKTOK_MAX),
            "tags": ", ".join(tag_words)[:480], "file": file, "vertical": bool(vertical_file), "posted": clip.get("posted") or [],
            "mood": mood, "game": game}
