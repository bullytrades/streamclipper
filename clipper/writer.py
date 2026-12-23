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
    "pay to win": ["{fam} is getting more pay to win every day 💸💀", "When your wallet is the real skill 💸"],
    "dead game": ["Some games just didn't make it 🪦", "Pour one out for this game 🪦💀"],
    "award": ["And the award goes to… 🏆😂", "{who} handing out awards nobody wanted 🏆💀"],
    "glitch": ["{who} found a glitch that broke the game 🤯", "This glitch should NOT exist{game_in} 💀"],
    "secret": ["{who} found a secret most players never see 🤫", "99% of players don't know about this{game_in} 🤫"],
    "troll": ["{who} trolled EVERYONE{game_in} 😂", "The trolling was out of control today 💀"],
    "noob": ["{who} played like a noob… or did they? 😏", "Noob or pro? You decide 👀"],
    "1v1": ["The 1v1 nobody expected{game_in} 🔥", "{who} got called out for a 1v1 and this happened 😱"],
    "trade": ["Was this trade a W or an L? 🤔", "{who}'s trading skills are… something 💀"],
    "rizz": ["{who}'s rizz is on another level 💀", "{fam} rizz gone completely wrong 😭"],
    "the cops": ["{who} vs the cops — place your bets 🚔💀", "Nobody runs from the cops like {who} 🚔😂",
                 "The police were NOT ready for {who} 🚔"],
    "heist": ["{who} planned the perfect heist… almost 💰💀", "This heist went south FAST 💰😭"],
    "crashed": ["{who} drives like this every day 💥😂", "Seatbelts would not have saved {who} here 💥💀"],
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
    "🎮 Playing {game} on {fam}",
    "{game} never fails to deliver 😂",
    "{game} moments hit different 💀",
    "🎮 {game} | {fam}",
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
# {f} = the channel's game as a tag word: roblox, gta, ... (gaming for a general channel)
EXTRA_TAGS = {
    "scared": ["#{f}horror", "#scary", "#jumpscare", "#horrorgaming"],
    "rage": ["#rage", "#{f}rage", "#gamerrage", "#funnyrage"],
    "win": ["#clutch", "#{f}pro", "#epicwin", "#gg"],
    "fail": ["#fail", "#{f}fails", "#epicfail", "#funnyfails"],
    "funny": ["#funny", "#{f}funny", "#funnymoments", "#lol"],
    "chat": ["#twitchchat", "#streamer", "#funnymoments", "#viral"],
    "hype": ["#viral", "#{f}clips", "#funnymoments", "#streamer"],
}
SHARED_TAGS = ["#{f}shorts", "#{f}clips", "#{f}memes", "#gaming", "#gamingclips", "#streamerclips"]
IRL_TAGS = {
    "scared": ["#scary", "#caughtoncamera", "#crazy", "#unexpected"],
    "rage": ["#heated", "#drama", "#confrontation", "#publicfreakout"],
    "win": ["#w", "#legend", "#rizz", "#wholesome"],
    "fail": ["#fail", "#epicfail", "#awkward", "#cringe"],
    "funny": ["#funny", "#funnymoments", "#lol", "#comedy"],
    "chat": ["#streamer", "#chat", "#funnymoments", "#viral"],
    "hype": ["#viral", "#crazy", "#unexpected", "#streamer"],
}
IRL_SHARED = ["#irlstream", "#irlclips", "#streamerclips", "#kickstreaming", "#twitchclips", "#livestream", "#streamer"]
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


def context(display, game, rng, fam="Roblox"):
    """Words the templates fill in. An unknown streamer becomes 'Bro' / 'This streamer' / 'This player'.
    `fam` is the channel's game (Roblox, GTA...); `game` the more specific one when known (e.g. Doors)."""
    if fam == "IRL":  # real life: no "in the game" wording
        who = display or rng.choice(["Bro", "this streamer"])
        return {"who": who, "fam": "IRL", "game": "real life", "game_short": "IRL", "game_title": "IRL",
                "game_in": "", "game_in_short": " IRL"}
    who = display or rng.choice(["Bro", "this streamer", "this player"])  # capitalised when it starts a line
    specific = game if game and game != fam else ""
    main = specific or fam or "the game"
    return {
        "who": who,
        "fam": fam or "Gaming",
        "game": main,
        "game_short": main,
        "game_title": main[0].upper() + main[1:],
        "game_in": f" in {specific}" if specific else (f" in {fam}" if game and fam else ""),
        "game_in_short": f" {specific}" if specific else (f" {fam}" if game and fam else " the game"),
    }


def description(clip, *, display, game, mood, topic, quote, title, url, platform, channel, tags, variant=0,
                fam="Roblox"):
    rng = rng_for(clip, variant)
    ctx = context(display, game, rng, fam)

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

    lines = [g for g in GAME_LINES if "{fam}" not in g or (fam and fam.lower() not in (game or "").lower())]
    game_line = _fill(rng.choice(lines), ctx) if game and game != fam and rng.random() < 0.6 else ""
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
    kind = f"{fam} " if fam and game else ""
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


def hashtags(core, mood, user_tags, variant_clip, variant=0, limit=8, fam="Roblox"):
    """Most relevant first (YouTube shows the first 3 above the title), plus a few that change per clip."""
    rng = rng_for(variant_clip, variant + 101)
    f = re.sub(r"[^0-9a-z]", "", (fam or "gaming").lower()) or "gaming"
    tag_mood = "hype" if mood == "scared" and f != "roblox" else mood  # horror tags only fit Roblox horror games
    if f == "irl":
        extra = rng.sample(IRL_TAGS[mood] if mood in IRL_TAGS else IRL_TAGS["hype"], 2) + rng.sample(IRL_SHARED, 2)
        tags = [t.lower() for t in core + extra + list(user_tags) if t]
        return list(dict.fromkeys(tags))[:limit]
    extra = [t.replace("{f}", f) for t in rng.sample(EXTRA_TAGS[tag_mood], 2) + rng.sample(SHARED_TAGS, 2)]
    extra = [t for t in extra if t != "#gaminggaming"]
    tags = [t.lower() for t in core + extra + list(user_tags) if t]
    return list(dict.fromkeys(tags))[:limit]


# TikTok captions: a short hook, sometimes a second line, a reason to comment, tags. Mixed per clip.
TT_HOOKS = {
    "scared": ["Turn your sound ON 🔊😱", "Not the scream at the end 😭", "I would've quit right there 💀", "My heart can't take this 😨"],
    "rage": ["The way bro snapped 😭", "This is how controllers break 💀", "3… 2… 1… RAGE 😡", "Bro was so calm 5 seconds before 😭"],
    "win": ["Tell me this isn't clean 🔥", "Watch it twice, you'll see 👀🔥", "Nobody's doing it like this 😮‍💨", "This deserves a replay 🔁🔥"],
    "fail": ["It all went wrong SO fast 😭", "The confidence though 💀", "Why would you do that 😭", "Instant karma 💀"],
    "funny": ["I can't breathe 😭😭", "Watch till the end 💀", "The timing 😭", "Why is this so funny 😭"],
    "chat": ["Chat lost it 💀", "Chat was NOT ready 😭", "The chat after this 💀"],
    "hype": ["Wait for it… 👀", "Watch till the end 😭", "This happened LIVE 😳", "No way this was real 😳"],
}
TT_THING = ["Nobody does {thing} like this 💀", "{thing} never goes well 😭", "Why is it ALWAYS {thing} 💀", "{thing} got out of hand 😭"]
TT_FAM = {
    "GTA 6": ["Only in Vice City 🌴", "GTA 6 is undefeated 😭", "Just another day in Vice City 💀", "Vice City never sleeps 🌃",
              "Leonida is wild 🐊"],
    "IRL": ["Only on an IRL stream 💀", "You can't make this up 😭", "This really happened LIVE 😳",
            "Chat could NOT believe it 💀", "Real life is undefeated 😭", "Caught it all on stream 📸"],
    "Roblox": ["Only on Roblox 💀", "Roblox is undefeated 😭", "Roblox players are something else 😭"],
}
TT_BAIT = ["Send this to your friend who does this 😭", "Comment 💀 if you watched it twice", "Part 2? 👀",
           "Rate it 1-10 👇", "Who are you in this clip? 👇", "W or L? 👇", "Tag someone who needs to see this 😂",
           "Follow for part 2 🔔", "Be honest… would you survive? 👇", ""]


def tiktok_caption(clip, *, title, quote, mood, tags, display, platform, variant=0, fam="", thing=None, channel=""):
    rng = rng_for(clip, variant + 202)
    hooks = [title] * 2 + list(TT_HOOKS.get(mood, TT_HOOKS["hype"]))
    if quote and len(quote) < 80:
        hooks += [f"\"{quote}\" 💀", f"\"{quote}\" 😭"]
    if thing:
        hooks += [t.replace("{thing}", thing) for t in TT_THING]
    first = rng.choice(hooks)
    first = first[0].upper() + first[1:]
    extra = []
    if first != title and rng.random() < 0.5:
        extra.append(title)  # the title as a second line when the hook isn't the title
    fam_lines = TT_FAM.get(fam, [])
    if fam_lines and rng.random() < 0.35:
        extra.append(rng.choice(fam_lines))
    bait = rng.choice(TT_BAIT + list(QUESTIONS[mood]))
    if bait:
        extra.append(bait)
    if channel and rng.random() < 0.25:
        extra.append(rng.choice([f"Follow {channel} for daily clips 🔔", f"More on {channel} 🔔"]))
    tt = [t for t in tags if t != "#shorts"][:6]
    text = "\n".join([first] + extra[:2]) + "\n" + " ".join(tt) + " " + rng.choice(TIKTOK_FYP)
    if display:
        text += f"\n🎥 {display} on {platform}" if rng.random() < 0.6 else f"\n🎥 Credit: {display} ({platform})"
    return text
