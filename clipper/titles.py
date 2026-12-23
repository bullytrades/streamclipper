"""Title ideas: many styles, built from what happened in the clip, so no two videos read the same.

Placeholders: {who} streamer (or "Bro"), {in_game} " in Doors" / "", {fam} the channel's game,
{thing} something from the clip ("the cops", "a helicopter"), {quote} a line that was said.
Every template has its own style; posting.py makes sure recent clips don't share one.
"""

# words said in the clip -> the thing the title is about
THINGS = [
    # GTA / driving / crime
    (["cops", "police", "pd", "officer", "sheriff deputy"], "the cops"),
    (["helicopter", "heli", "chopper"], "a helicopter"),
    (["plane", "jet", "airplane"], "a plane"),
    (["tank"], "a tank"),
    (["motorcycle", "motorbike", "bike"], "a bike"),
    (["boat", "jetski", "jet ski"], "a boat"),
    (["tow truck"], "a tow truck"),
    (["ambulance", "ems", "hospital"], "the hospital"),
    (["bank", "vault"], "the bank"),
    (["heist", "robbery", "rob"], "a heist"),
    (["jail", "prison", "cell"], "jail"),
    (["judge", "court", "lawyer"], "court"),
    (["gang", "opps"], "the gang"),
    (["race", "racing"], "a race"),
    (["ramp", "stunt", "flip"], "a stunt"),
    (["drift", "drifting"], "drifting"),
    (["chase", "pursuit"], "a chase"),
    (["explode", "exploded", "explosion", "blew up", "boom"], "an explosion"),
    (["parachute", "skydive"], "a parachute"),
    (["taxi", "uber"], "a taxi ride"),
    (["mechanic", "repair"], "the mechanic"),
    (["money", "cash", "bands", "racks"], "money"),
    (["car", "whip", "vehicle"], "a car"),
    # Roblox / general
    (["killer", "monster", "chasing"], "the killer"),
    (["obby", "parkour"], "the obby"),
    (["boss"], "the boss"),
    (["pet", "pets"], "a pet"),
    (["girlfriend", "boyfriend", "date", "dating"], "dating"),
    (["teammate", "teammates", "my team"], "the team"),
    (["chat"], "chat"),
]

# a thing from the clip -> titles about it
THING_TITLES = [
    "{who} vs {thing} 💀",
    "{who} and {thing}… what could go wrong 😭",
    "Never let {who} near {thing} again 💀",
    "{who} was NOT ready for {thing} 😱",
    "POV: {who} meets {thing} 💀",
    "{thing} ruined {who}'s whole day 😭",
    "How {who} deals with {thing} 😂",
    "{who} + {thing} = disaster 💥",
    "The {thing} moment had me crying 😭",
    "Why does {thing} always go wrong for {who} 💀",
    "{who} had ONE plan for {thing}… 😭",
    "Nobody expected {thing} to end like this 😳",
]

QUOTE_TITLES = [
    "\"{quote}\" 💀",
    "{who}: \"{quote}\" 😭",
    "\"{quote}\"… famous last words 💀",
    "The way {who} said \"{quote}\" 😭",
    "\"{quote}\" (wait for it) 😂",
    "Bro really said \"{quote}\" 💀",
    "\"{quote}\" — seconds before disaster 😭",
    "POV: you hear \"{quote}\" 💀",
]

# style per kind of moment; mixed formats so a list of them never looks the same
MOOD_TITLES = {
    "scared": [
        "{who} was NOT ready for this 😱", "{who} will never sleep again 😨", "Turn your volume UP for this 🔊😱",
        "POV: you're {who} and you hear THIS 😨", "Wait for {who}'s scream 😭", "{who} screamed SO loud 😱",
        "Nobody: … {who} at 3AM: 😱", "Rate {who}'s scream 1-10 💀", "This is why {who} plays with the lights on 💡😨",
        "{who} said NOPE and left 💀", "That jumpscare got {who} BAD 😭", "Would YOU have survived this? 😨",
    ],
    "rage": [
        "{who} RAGES after this 😡", "{who} has had ENOUGH 😤", "Keyboard in danger 💀⌨️",
        "Rate {who}'s rage 1-10 😡", "POV: everything goes wrong at once 😤", "{who} is about to uninstall 💀",
        "This is how you lose a controller 🎮💥", "{who} vs their own patience 😤", "Was this rigged?! 😡",
        "The exact moment {who} snapped 💀", "{who} did NOT take that well 😭", "Calm {who} → angry {who} in 3 seconds 😡",
    ],
    "win": [
        "{who} pulled off the IMPOSSIBLE 🔥", "{who} is actually CRACKED 🔥", "Skill or luck? You decide 🤔🔥",
        "Nobody believed {who} could do this 🏆", "POV: you're the best player in the lobby 😎", "{who} did NOT miss 🎯",
        "This should be illegal 🔥", "Rate this play 1-10 🔥", "{who} went full pro mode 😎",
        "Clip of the year?! 🏆", "Chat thought it was over. It wasn't 😤🔥", "{who} made it look EASY 😎",
    ],
    "fail": [
        "{who}'s BIGGEST fail 💀", "{who} will never live this down 😭", "{who} had ONE job 😂",
        "Confidence 100, result 0 💀", "Rate this fail 1-10 💀", "POV: your plan fails instantly 😭",
        "From hero to zero in 5 seconds 😭", "This is why you don't celebrate early 💀", "How did {who} mess THIS up 😭",
        "{who} thought this would work 😭", "Instant regret 💀", "Nobody: … {who}: 🤡",
    ],
    "funny": [
        "{who} can't stop laughing 😂", "{who} is TOO funny for this 😭", "I can't stop replaying this 😭",
        "The timing on this is PERFECT 😂", "POV: your friend is {who} 😂", "{who} broke the whole stream 😂",
        "This had me wheezing 😭", "Tag someone who does this 😂", "{who} said WHAT?! 😭",
        "Chat was crying after this 😂", "Peak comedy right here 😂", "{who} is a menace 😭",
    ],
    "chat": [
        "Chat went CRAZY over this 😱", "{who}'s chat could NOT believe it 💀", "This broke {who}'s chat 🤯",
        "Chat spammed W for 5 minutes 🔥", "Even chat didn't see this coming 🤯", "Chat was in SHAMBLES 💀",
    ],
    "hype": [
        "{who} was NOT expecting this 💀", "Wait for it… 👀", "{who}'s reaction is EVERYTHING 😭",
        "You have to see this to believe it 🤯", "This is why we watch {who} 🔥", "{who} goes CRAZY 😱",
        "POV: the craziest 10 seconds of the stream 🤯", "I can't believe this happened 😳", "Watch till the end 😭",
        "{who}'s most INSANE moment 🤯", "Nobody saw this coming 😳", "W or L? 🤔",
    ],
}

# lines that only fit one game (added to the pool for that channel)
FAM_TITLES = {
    "GTA 6": [
        "Only in GTA 6 😭", "Just a normal day in Vice City 🌴💀", "Vice City is NOT safe 💀",
        "GTA 6 physics are something else 💀", "The most GTA thing that's ever happened 😭",
        "{who} is the worst driver in Vice City 🚗💀", "POV: you live in Vice City 🌴😭",
        "This is why {who} can't have a license 🚔😂", "GTA 6 never disappoints 😂", "Vice City traffic be like 💀",
        "Leonida Florida Man moment 🐊💀", "GTA 6 was worth the wait 😭🔥", "Rockstar did NOT expect this 💀",
    ],
    "IRL": [
        "You can't make this up 😭", "This really happened on stream 😳", "Only on an IRL stream 💀",
        "{who} was NOT ready for this 😭", "Nobody expected this to happen LIVE 😳", "Real life is undefeated 💀",
        "Chat couldn't believe what happened 😭", "{who} picked the WRONG person 💀", "This got out of hand FAST 😳",
        "The way this escalated 😭", "{who} found the craziest person 💀", "Caught it all on camera 📸😭",
        "Wait for the ending 😭", "Bro really said that LIVE 💀", "Security was NOT having it 🚨😭",
    ],
    "Roblox": [
        "Only in Roblox 💀", "Roblox players are built different 😭", "This Roblox game is CURSED 💀",
        "POV: your first day on Roblox 😭", "Roblox moment 💀", "{who} found the WEIRDEST Roblox game 😳",
    ],
}
