"""Descriptions and TikTok captions that read differently for every clip.

Every part (opening hook, game line, question, credit, call to subscribe, hashtags, even the order of
the parts) has many versions; which ones a clip gets depends on the clip itself, on what kind of moment
it is (scared / rage / win / fail / funny...) and on what happened (scam, hacker, glitch...).
The same clip always gets the same text, and "🎲 New title" gives it a fresh one.
"""
import hashlib
import random
import re

# ---------------------------------------------------------------- opening lines
HOOKS = {
    "scared": [
        "{who} was just minding their own business{game_in}… then THIS happened 😱",
        "Nobody is ready for what {who} saw{game_in} 😨",
        "{who} has NEVER screamed this loud before 😱",
        "The way {who} reacted to this 💀😭",
        "{who} thought it was safe{game_in}. It was NOT 😱",
        "If this happened to you{game_in}, you'd scream too 😨",
        "Turn your volume up for {who}'s reaction 🔊😱",
        "{who} will never play{game_in} alone again 💀",
    ],
    "rage": [
        "{who} could NOT handle this{game_in} 😡",
        "This is the moment {who} lost it completely 😤",
        "{who}'s patience ran out{game_in} 💀",
        "Never seen {who} this mad before 😡🔥",
        "{game_title} really tested {who}'s patience today 😤",
        "One more second and {who} would've quit forever 💀",
        "{who} vs{game_in_short} — round 1, and {game_short} is winning 😡",
        "Keyboard in danger after this one 💀⌨️",
    ],
    "win": [
        "{who} pulled off something nobody saw coming{game_in} 🔥",
        "This is the clutch of the year{game_in} 🏆",
        "{who} really said 'watch this' and DELIVERED 🔥",
        "Chat thought it was over. {who} didn't 😤🔥",
        "Most people would've given up here. Not {who} 🏆",
        "This might be {who}'s best moment ever{game_in} 🤯",
        "{who} went full pro mode{game_in} 😎🔥",
        "Clip this, frame it, put it in a museum 🏆",
    ],
    "fail": [
        "{who} really thought this would work{game_in} 💀",
        "Everything went wrong for {who} in 5 seconds 😭",
        "{who} will never live this down 💀",
        "Confidence: 100. Result: 0 💀",
        "This is why you don't celebrate early{game_in} 😭",
        "{who} had ONE job{game_in} 😂",
        "The fail of the century{game_in} 💀",
        "From hero to zero in record time 😭",
    ],
    "funny": [
        "{who} had the whole stream dying of laughter{game_in} 😂",
        "I can't stop replaying this 😭😂",
        "{who} is genuinely too funny for this 💀",
        "This is peak {game_short} content 😂",
        "How is {who} this funny without even trying 😭",
        "The timing on this is PERFECT 😂",
        "Chat was crying after this one 😂💀",
        "This had me wheezing 😭",
    ],
    "chat": [
        "This moment{game_in} made {who}'s chat explode 🤯",
        "Chat went absolutely CRAZY after this 😱",
        "The chat could NOT believe what they just saw 💀",
        "Chat spammed W for 5 minutes straight after this 🔥",
        "Even chat didn't see this coming 🤯",
        "{who}'s chat was in shambles 💀",
    ],
    "hype": [
        "One of {who}'s craziest moments{game_in} 🤯",
        "Watch {who}'s reaction to this 😱",
        "{who} was NOT expecting this{game_in} 💀",
        "This is why we watch {who} 🔥",
        "Wait for it… 👀",
        "{who} goes absolutely CRAZY{game_in} 😱",
        "Peak {game_short} moment right here 🔥",
        "You have to see this to believe it 🤯",
    ],
}

# what happened (same keys as posting.TOPICS) -> extra opening lines made for it
TOPIC_HOOKS = {
    "scammed": ["{who} got SCAMMED and the reaction is priceless 💀", "Trust no one{game_in}. {who} learned that the hard way 😭"],
    "hacker": ["A HACKER showed up and {who} couldn't believe it 😱", "{who} vs a hacker{game_in} — who wins? 💀"],
    "admin": ["{who} met an admin and things got weird 😳", "Admin abuse at its finest 💀"],
    "banned": ["{who} was THIS close to getting banned 💀", "Is this bannable? Asking for {who} 😭"],
    "robux": ["{who} spent HOW much Robux on this?! 💸", "{who}'s Robux balance after this: 📉"],
    "pay to win": ["Roblox is getting more pay to win every day 💸💀", "When your wallet is the real skill 💸"],
    "dead game": ["Some Roblox games just didn't make it 🪦", "Pour one out for this game 🪦💀"],
    "award": ["And the award goes to… 🏆😂", "{who} handing out awards nobody wanted 🏆💀"],
    "glitch": ["{who} found a glitch that broke the game 🤯", "This glitch should NOT exist{game_in} 💀"],
    "secret": ["{who} found a secret most players never see 🤫", "99% of players don't know about this{game_in} 🤫"],
    "troll": ["{who} trolled EVERYONE{game_in} 😂", "The trolling was out of control today 💀"],
    "noob": ["{who} played like a noob… or did they? 😏", "Noob or pro? You decide 👀"],
    "1v1": ["The 1v1 nobody expected{game_in} 🔥", "{who} got called out for a 1v1 and this happened 😱"],
    "trade": ["Was this trade a W or an L? 🤔", "{who}'s trading skills are… something 💀"],
    "rizz": ["{who}'s rizz is on another level 💀", "Roblox rizz gone completely wrong 😭"],
    "lag": ["LAG ruined everything for {who} 😭", "When the lag hits at the WORST moment 💀"],
    "first time": ["{who} trying{game_in_short} for the first time 😂", "First time{game_in}… it shows 💀"],
    "promise not to die": ["Famous last words 💀", "{who} promised. {who} lied 💀"],
    "sus": ["{who} doesn't need proof. If you look sus, you're done 💀", "Sus behaviour gets punished{game_in} 😂"],
}

QUOTE_LINES = [
    "\"{q}\" 💀",
    "\"{q}\" - {who} 😭",
    "When {who} said \"{q}\"… 💀",
    "{who}: \"{q}\"\nChat: 💀💀💀",
    "POV: you hear \"{q}\" 😭",
    "\"{q}\" has to be the line of the year 😂",
]

GAME_LINES = [
    "🎮 Game: {game}",
    "🎮 Playing {game} on Roblox",
    "{game} never fails to deliver 😂",
    "{game} moments hit different 💀",
    "🎮 {game} | Roblox",
]

QUESTIONS = {
    "scared": ["Would you have survived this? 👇", "Would you have screamed too? Be honest 😭👇",
               "On a scale of 1-10, how scary was this? 👇", "Would you keep playing after this? 👀👇"],
    "rage": ["Would you have raged too? 😤👇", "Was this fair or rigged? 👇",
             "What would you have done here? 👇", "Whose fault was this? 👇"],
    "win": ["Could YOU pull this off? 🔥👇", "Rate this clutch from 1-10 👇",
            "Skill or luck? Tell me below 👇", "Has this ever happened to you? 👇"],
    "fail": ["Rate this fail from 1-10 💀👇", "Whose fault was this? 👇",
             "Would you have done better? Be honest 😂👇", "Worst fail you've ever seen? 👇"],
    "funny": ["Tag a friend who would laugh at this 😂👇", "What was the funniest part? 👇",
              "Did this make you laugh? Be honest 😂👇", "Who should we clip next? 👇"],
    "chat": ["What would you have typed in chat? 👇", "W or L? 👇", "Drop a 💀 if you were in chat 👇"],
    "hype": ["W or L? Tell me in the comments 👇", "What would you have done? 👇",
             "Who should we clip next? 👇", "Rate this moment from 1-10 👇"],
}

CREDITS = [
    "🎥 Credit: {who} - {url}",
    "🎥 All credit to {who} → {url}",
    "📌 Streamer: {who} ({platform})\n{url}",
    "👤 {who} on {platform}: {url}",
    "🎬 Clip from {who} - go show some love: {url}",
]
FOLLOW = [
    "Go follow {who} on {platform}, they deserve it!",
    "Show {who} some love on {platform} ❤️",
    "Go support {who} — they're live on {platform}!",
    "",
    "",
]
SOURCES = ["📺 Full video: {src}", "📺 Watch the full stream: {src}", "▶️ Original: {src}"]
SUBSCRIBE = [
    "🔔 Subscribe to {channel} for daily {kind}clips!",
    "🔔 New {kind}clips every day on {channel} — subscribe so you don't miss them!",
    "➕ Subscribe to {channel} for the funniest {kind}moments!",
    "🔔 Hit subscribe for more {kind}clips like this!",
    "📲 Follow {channel} for daily {kind}highlights!",
    "🔥 Subscribe to {channel} — we post the best {kind}clips every day!",
]
LIKES = [
    "👍 Like if you enjoyed this one!",
    "👍 Leave a like if you watched it more than once 😂",
    "❤️ Like for part 2!",
    "👍 1 like = 1 more clip tomorrow",
    "",
]
DISCLAIMERS = [
    "All clips belong to their original creators.",
    "All rights belong to the original creator.",
    "Credit to the original creator - all rights reserved to them.",
]
EXTRA_TAGS = {
    "scared": ["#robloxhorror", "#scary", "#jumpscare", "#horrorgaming"],
    "rage": ["#rage", "#robloxrage", "#gamerrage", "#funnyrage"],
    "win": ["#clutch", "#robloxpro", "#epicwin", "#gg"],
    "fail": ["#fail", "#robloxfails", "#epicfail", "#funnyfails"],
    "funny": ["#funny", "#robloxfunny", "#funnymoments", "#lol"],
    "chat": ["#twitchchat", "#streamer", "#funnymoments", "#viral"],
    "hype": ["#viral", "#robloxclips", "#funnymoments", "#streamer"],
}
SHARED_TAGS = ["#robloxshorts", "#robloxclips", "#robloxmemes", "#gaming", "#gamingclips", "#streamerclips"]
TIKTOK_FYP = ["#fyp #foryou", "#fyp #viral", "#foryoupage #fyp", "#fyp #foryou #viral"]


def rng_for(clip, variant=0):
    """A random number generator that always gives the same choices for the same clip + variant."""
    seed = int(hashlib.md5(((clip.get("files") or ["x"])[0]).encode()).hexdigest(), 16)
    return random.Random(seed + variant * 7919)


class _Fmt(dict):
    def __missing__(self, key):
        return ""


def _fill(template, ctx):
    text = template.format_map(_Fmt(ctx))
    text = re.sub(r"\s+([,.!?])", r"\1", text)
    text = re.sub(r"[ \t]{2,}", " ", text).strip()
    return text[0].upper() + text[1:] if text else text


def context(display, game, rng):
    """Words the templates fill in. An unknown streamer becomes 'Bro' / 'This streamer' / 'This player'."""
    who = display or rng.choice(["Bro", "This streamer", "This player"])
    specific = game if game and game != "Roblox" else ""
    return {
        "who": who,
        "game": specific or "Roblox",
        "game_short": specific or "Roblox",
        "game_title": specific or "Roblox",
        "game_in": f" in {specific}" if specific else (" in Roblox" if game else ""),
        "game_in_short": f" {specific}" if specific else (" Roblox" if game else " the game"),
    }


def description(clip, *, display, game, mood, topic, quote, title, url, platform, channel, tags, variant=0):
    rng = rng_for(clip, variant)
    ctx = context(display, game, rng)

    # opening: what was said, the topic, or the kind of moment - whichever fits best, mixed up
    openers = []
    if quote and quote.lower() not in title.lower():
        openers += [rng.choice(QUOTE_LINES).replace("{q}", quote.replace("{", "").replace("}", ""))] * 2
    if topic and topic in TOPIC_HOOKS:
        openers += TOPIC_HOOKS[topic]
    openers += rng.sample(HOOKS[mood], 3)
    hook = _fill(rng.choice(openers), ctx)
    second = ""
    if rng.random() < 0.45:  # sometimes a second line from the kind of moment
        second = _fill(rng.choice([h for h in HOOKS[mood] if _fill(h, ctx) != hook]), ctx)

    game_line = _fill(rng.choice(GAME_LINES), ctx) if game and game != "Roblox" and rng.random() < 0.6 else ""
    question = rng.choice(QUESTIONS[mood])

    credit = []
    if display and url:
        c = {**ctx, "url": url, "platform": platform}
        credit.append(_fill(rng.choice(CREDITS), c))
        follow = rng.choice(FOLLOW)
        if follow:
            credit.append(_fill(follow, c))
    src = clip.get("source")
    if src and src != url:
        credit.append(rng.choice(SOURCES).replace("{src}", src))

    cta = []
    kind = "Roblox " if game else ""
    if channel:
        cta.append(_fill(rng.choice(SUBSCRIBE), {**ctx, "channel": channel, "kind": kind}))
    like = rng.choice(LIKES)
    if like:
        cta.append(like)

    head = [hook] + ([second] if second else []) + ([game_line] if game_line else [])
    blocks = rng.choice([
        [head, [question], credit, cta],
        [head, credit, [question], cta],
        [head, [question], cta, credit],
    ])
    blocks += [[rng.choice(DISCLAIMERS)], [" ".join(tags)]]
    return "\n\n".join("\n".join(b) for b in blocks if b and any(b)).strip()


def hashtags(core, mood, user_tags, variant_clip, variant=0, limit=8):
    """Most relevant first (YouTube shows the first 3 above the title), plus a few that change per clip."""
    rng = rng_for(variant_clip, variant + 101)
    extra = rng.sample(EXTRA_TAGS[mood], 2) + rng.sample(SHARED_TAGS, 2)
    tags = [t.lower() for t in core + extra + list(user_tags) if t]
    return list(dict.fromkeys(tags))[:limit]


def tiktok_caption(clip, *, title, quote, mood, tags, display, platform, variant=0):
    rng = rng_for(clip, variant + 202)
    first = rng.choice([title] * 2 + ([f"\"{quote}\" 💀"] if quote and len(quote) < 80 else []))
    parts = [first]
    if rng.random() < 0.5:
        parts.append(rng.choice(QUESTIONS[mood]))
    tt = [t for t in tags if t != "#shorts"][:6]
    text = " ".join(parts) + "\n" + " ".join(tt) + " " + rng.choice(TIKTOK_FYP)
    if display:
        text += f"\n🎥 {display} on {platform}"
    return text
