"""Ready-to-post text for a clip: title, description (with credit to the streamer) and hashtags."""
import re

from .profiles import profile_url

TITLE_MAX = 100       # YouTube's limit
TIKTOK_MAX = 2200     # TikTok caption limit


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


def make_title(clip, display, vertical):
    quote = (clip.get("quote") or "").strip("“”\" ")
    reason = clip.get("reason") or ""
    who = display or "Streamer"
    if quote:
        base = f"“{_trim(quote, 60)}” 😂"
    elif "loud" in reason and "chat" in reason:
        base = f"{who}'s most INSANE moment 🤯"
    elif "chat" in reason:
        base = "Chat went CRAZY over this 😱"
    else:
        base = f"{who} completely loses it 😂"
    if display and who not in base:
        base += f" | {who}"
    if vertical:
        base += " #shorts"
    return _trim(base, TITLE_MAX)


def post_text(clip, settings, streamers):
    plat, name, display = _who(clip, streamers)
    files = clip.get("files") or []
    vertical_file = next((f for f in files if "vertical" in f), None)
    file = vertical_file or (files[0] if files else None)
    channel = (settings.get("channel_name") or "").strip()
    tags = " ".join(t for t in (settings.get("hashtags") or "").split() if t.startswith("#"))
    tags = " ".join(dict.fromkeys(tags.split() + ([_tag(name)] if name else [])))  # add the streamer, no dupes

    title = make_title(clip, display, bool(vertical_file))
    lines = []
    if clip.get("quote"):
        lines += [clip["quote"], ""]
    if name:
        lines.append(f"🎥 Credit: {display} - {profile_url(plat, name)}")
    if clip.get("source") and clip.get("source") != (profile_url(plat, name) if name else None):
        lines.append(f"📺 Full stream: {clip['source']}")
    if channel:
        lines += ["", f"🔔 Subscribe to {channel} for new clips every day!"]
    lines += ["", "All clips belong to their original creators.", "", tags]
    description = "\n".join(lines).strip()

    tiktok_tags = " ".join(t for t in tags.split() if t.lower() != "#shorts")
    caption = f"{title.replace(' #shorts', '')} {tiktok_tags}".strip()
    if name:
        caption = f"{caption}\n🎥 {display} ({plat})"
    return {"title": title, "description": description, "caption": _trim(caption, TIKTOK_MAX),
            "file": file, "vertical": bool(vertical_file), "posted": clip.get("posted") or []}
