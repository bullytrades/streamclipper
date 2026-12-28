"""Find popular streamers for a loadout: who is live right now in its category, most viewers first,
on Kick, Twitch and YouTube - plus a short hand-picked list of well-known names.

TikTok doesn't share its live lists without logging in, so TikTok only gets the hand-picked names.
"""
import json
import re
import threading
import time
import urllib.parse
import urllib.request

from .gameplay import TWITCH_CLIENT_ID

# where each kind of channel lives on each platform
CATEGORIES = {
    "IRL": {"twitch": ["IRL", "Just Chatting"], "kick": ["irl", "just-chatting"], "youtube": ["irl live", "irl stream"]},
    "Roblox": {"twitch": ["Roblox"], "kick": ["roblox"], "youtube": ["roblox"]},
    "GTA 6": {"twitch": ["Grand Theft Auto VI"], "kick": ["grand-theft-auto-vi", "gta-vi"], "youtube": ["gta 6"]},
    "GTA V": {"twitch": ["Grand Theft Auto V"], "kick": ["grand-theft-auto-v"], "youtube": ["gta 5"]},
}
# well-known names (hand-picked - check them, they can go out of date)
FAMOUS = {
    "IRL": {"kick": ["adinross", "iceposeidon", "n3on", "xqc"],
            "twitch": ["kaicenat", "jynxzi", "extraemily", "jinnytty", "jakenbakelive", "fanum"],
            "youtube": ["IShowSpeed"], "tiktok": []},
    "Roblox": {"kick": [], "twitch": ["kreekcraft"], "youtube": ["KreekCraft", "Linkmon99"], "tiktok": []},
}

# words that give away a non-English stream title
_FOREIGN = re.compile(
    r"\b(en vivo|directo|hoy|con|para|los|las|del|una|que|jugando|vamos|ao vivo|jogando|com|pra|você|não|está"
    r"|avec|pour|les|des|est|mit|und|der|die|das|ich|nicht|heute|och|med|il|della|di|oggi|per|na żywo|jest"
    r"|canlı|bugün|ile|için|bir|ve|ya|sa|ng|mga|dan|dengan|yang|ini|aku|kita|trực tiếp|của|và)\b", re.I)
_SCRIPTS = re.compile(r"[\u0400-\u04FF\u0600-\u06FF\u0590-\u05FF\u0E00-\u0E7F\u3040-\u30FF\u4E00-\u9FFF\uAC00-\uD7AF\u0900-\u097F]")
_ENGLISH = {"en", "english", "en-us", "en-gb", "en_us", "en_gb"}


def looks_english(row):
    """True for English streams: the language the platform reports, else a check of the title."""
    lang = (row.get("language") or "").strip().lower()
    if lang:
        return lang in _ENGLISH or lang.startswith("en")
    title = row.get("title") or ""
    if len(_SCRIPTS.findall(title)) >= 2:  # Russian, Arabic, Thai, Japanese, Chinese, Korean, Hindi...
        return False
    return len(_FOREIGN.findall(title)) < 2 if len(title.split()) > 3 else not _FOREIGN.search(title)


_cache, _lock = {}, threading.Lock()
CACHE_SECONDS = 600


def categories(fam):
    if fam in CATEGORIES:
        return CATEGORIES[fam]
    g = fam or "Just Chatting"
    return {"twitch": [g], "kick": [re.sub(r"[^a-z0-9]+", "-", g.lower()).strip("-")], "youtube": [g]}


def _post_json(url, body, headers):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={**headers, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=12) as r:
        return json.load(r)


def twitch_top(category, n=60):
    q = ('{ game(name: %s) { streams(first: %d) { edges { node { title viewersCount '
         'broadcaster { login displayName profileImageURL(width: 70) %s } } } } } }')
    lang = "broadcastSettings { language }"
    data = _post_json("https://gql.twitch.tv/gql", {"query": q % (json.dumps(category), n, lang)}, {"Client-ID": TWITCH_CLIENT_ID})
    if data.get("errors") and not (data.get("data") or {}).get("game"):
        data = _post_json("https://gql.twitch.tv/gql", {"query": q % (json.dumps(category), n, "")}, {"Client-ID": TWITCH_CLIENT_ID})
    edges = ((((data.get("data") or {}).get("game") or {}).get("streams") or {}).get("edges")) or []
    out = []
    for e in edges:
        node = e.get("node") or {}
        b = node.get("broadcaster") or {}
        if b.get("login"):
            out.append({"platform": "twitch", "name": b["login"], "display": b.get("displayName") or b["login"],
                        "viewers": int(node.get("viewersCount") or 0), "title": node.get("title") or "",
                        "avatar": b.get("profileImageURL") or "", "category": category,
                        "language": ((b.get("broadcastSettings") or {}).get("language") or "")})
    return out


def _find_streams(obj, out):
    """Kick's lists change shape now and then: collect anything that looks like a live stream."""
    if isinstance(obj, dict):
        viewers = obj.get("viewer_count", obj.get("viewers"))
        chan = obj.get("channel") if isinstance(obj.get("channel"), dict) else {}
        slug = chan.get("slug") or obj.get("slug") or (obj.get("channel") if isinstance(obj.get("channel"), str) else None)
        if viewers is not None and slug and isinstance(slug, str):
            user = chan.get("user") if isinstance(chan.get("user"), dict) else {}
            out.append({"platform": "kick", "name": slug, "display": user.get("username") or chan.get("username") or slug,
                        "viewers": int(viewers or 0), "title": obj.get("session_title") or obj.get("title") or "",
                        "avatar": user.get("profile_pic") or chan.get("profile_picture") or "",
                        "language": obj.get("language") or ""})
            return
        for v in obj.values():
            _find_streams(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _find_streams(v, out)


def kick_top(slug, n=60):
    from .live import kick_json
    urls = [f"https://kick.com/stream/livestreams/en?page=1&limit={n}&subcategory={slug}&sort=desc",
            f"https://kick.com/api/v2/categories/{slug}/livestreams?limit={n}&sort=viewers_high_to_low",
            f"https://web.kick.com/api/v1/livestreams?limit={n}&sort=viewer_count_desc&category_slug={slug}"]
    last = None
    for url in urls:
        try:
            out = []
            _find_streams(kick_json(url), out)
            if out:
                for o in out:
                    o["category"] = slug
                return out
        except Exception as e:  # noqa: BLE001 - try the next address
            last = e
    if last:
        raise last
    return []


_yt_cache = {}  # query -> (time, rows): YouTube is asked at most every 30 minutes (it blocks busy computers)


def youtube_top(query, n=40):
    import yt_dlp
    from .fetch import base_opts, check_youtube_background, note_youtube_error
    hit = _yt_cache.get(query)
    if hit and time.time() - hit[0] < 1800:
        return hit[1]
    check_youtube_background()
    try:
        out = _youtube_top(yt_dlp, base_opts, query, n)
    except Exception as e:  # noqa: BLE001
        note_youtube_error(e)
        raise
    _yt_cache[query] = (time.time(), out)
    return out


def _youtube_top(yt_dlp, base_opts, query, n):
    url = "https://www.youtube.com/results?search_query=" + urllib.parse.quote(query) + "&sp=EgJAAQ%253D%253D&hl=en&gl=US"  # live only, US results
    with yt_dlp.YoutubeDL(base_opts(extract_flat=True, playlistend=n, quiet=True)) as ydl:
        info = ydl.extract_info(url, download=False)
    out = []
    for e in info.get("entries") or []:
        handle = (e.get("uploader_id") or "").lstrip("@") or (e.get("channel_url") or "").rstrip("/").split("/")[-1]
        if handle:
            out.append({"platform": "youtube", "name": handle, "display": e.get("channel") or e.get("uploader") or handle,
                        "viewers": int(e.get("concurrent_view_count") or e.get("view_count") or 0),
                        "title": e.get("title") or "", "avatar": "", "category": query})
    return out


def _merge(rows):
    best = {}
    for r in rows:
        k = (r["platform"], r["name"].lower())
        if k not in best or r["viewers"] > best[k]["viewers"]:
            best[k] = r
    return sorted(best.values(), key=lambda r: -r["viewers"])


def popular(fam, refresh=False, english=True):
    """{'kick': {...}, 'twitch': {...}, 'youtube': {...}, 'tiktok': {...}} with 'live' rows, 'famous' names, 'error'."""
    key = f"{fam or ''}|{english}"
    with _lock:
        hit = _cache.get(key)
        if hit and not refresh and time.time() - hit[0] < CACHE_SECONDS:
            return hit[1]
    cats, famous = categories(fam), FAMOUS.get(fam, {})
    out = {}
    for platform, getter in (("kick", kick_top), ("twitch", twitch_top), ("youtube", youtube_top)):
        rows, errors = [], []
        for c in cats.get(platform, []):
            try:
                rows += getter(c)
            except Exception as e:  # noqa: BLE001 - show the rest
                errors.append(str(e)[:120])
        if english:
            rows = [r for r in rows if looks_english(r)]
        out[platform] = {"live": _merge(rows)[:30], "famous": famous.get(platform, []),
                         "error": "" if rows else "; ".join(errors)}
    out["tiktok"] = {"live": [], "famous": famous.get("tiktok", []),
                     "error": "TikTok doesn't share who's live without logging in - add TikTok names by hand."}
    with _lock:
        _cache[key] = (time.time(), out)
    return out
