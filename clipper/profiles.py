"""Streamer profile lookups (picture, name, followers, bio, live status) for every platform.

Each site exposes this differently, so each has its own small lookup. Every lookup falls back
to the page's preview tags (the ones used for link previews), and never raises: on failure
you still get a basic card with a link to the profile.
"""
import html
import json
import re
import threading
import time
import urllib.error
import urllib.request

from .store import parse_streamer

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/131.0 Safari/537.36")
TWITCH_CLIENT_ID = "kimne78kx3ncx6brgo4mv6wki5h1ko"  # Twitch's public web client id
CACHE_SECONDS = 15 * 60
_cache = {}
_lock = threading.Lock()


class NotFound(Exception):
    pass


def _get(url, data=None, headers=None, timeout=8):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9",
                                                          **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise NotFound() from e
        raise


def _meta(page, prop):
    m = re.search(rf'<meta[^>]+(?:property|name)=["\']{re.escape(prop)}["\'][^>]+content=["\']([^"\']*)', page) \
        or re.search(rf'<meta[^>]+content=["\']([^"\']*)["\'][^>]+(?:property|name)=["\']{re.escape(prop)}["\']', page)
    return html.unescape(m.group(1)).strip() if m else ""


def _from_meta(page, base):
    title = _meta(page, "og:title")
    image = _meta(page, "og:image")
    if not (title or image):
        return base
    return {**base, "display": base.get("display") or re.sub(r"\s*[-|(].*$", "", title) or base["name"],
            "avatar": base.get("avatar") or image, "bio": base.get("bio") or _meta(page, "og:description")}


def _num(text):
    """'1.2M subscribers' / '12,345' -> 1200000 / 12345 (None if unknown)."""
    if text is None:
        return None
    if isinstance(text, (int, float)):
        return int(text)
    m = re.search(r"([\d.,]+)\s*([KMB])?", str(text).replace("\u00a0", " "), re.I)
    if not m:
        return None
    n = float(m.group(1).replace(",", ""))
    return int(n * {"K": 1e3, "M": 1e6, "B": 1e9}.get((m.group(2) or "").upper(), 1))


# --------------------------------------------------------------------------- platforms

def _twitch(name, base):
    q = ("query($l:String!){user(login:$l){login displayName description profileImageURL(width:300) "
         "roles{isPartner} followers{totalCount} stream{title viewersCount game{name}}}}")
    try:
        body = json.dumps({"query": q, "variables": {"l": name.lower()}}).encode()
        data = json.loads(_get("https://gql.twitch.tv/gql", body,
                               {"Client-ID": TWITCH_CLIENT_ID, "Content-Type": "application/json"}))
        u = (data.get("data") or {}).get("user")
        if u is None and "data" in data:
            raise NotFound()
        if u:
            st = u.get("stream")
            return {**base, "found": True, "name": u.get("login") or name, "display": u.get("displayName"),
                    "avatar": u.get("profileImageURL"), "bio": u.get("description"),
                    "followers": (u.get("followers") or {}).get("totalCount"),
                    "verified": bool((u.get("roles") or {}).get("isPartner")),
                    "live": bool(st), "live_title": (st or {}).get("title"),
                    "viewers": (st or {}).get("viewersCount"),
                    "game": ((st or {}).get("game") or {}).get("name")}
    except NotFound:
        raise
    except Exception:  # noqa: BLE001 - fall back to the page tags
        pass
    return {**_from_meta(_get(base["url"]), base), "found": True}


def _youtube(name, base):
    page = _get(base["url"], headers={"Cookie": "CONSENT=YES+1; SOCS=CAI"})
    p = _from_meta(page, base)
    subs = re.search(r'"subscriberCountText":\{[^{}]*?"simpleText":"([^"]+)"', page) \
        or re.search(r'"content":"([\d.,]+[KMB]?) subscribers"', page)
    handle = re.search(r'"canonicalBaseUrl":"/@([^"]+)"', page)
    return {**p, "found": True, "followers": _num(subs.group(1)) if subs else None,
            "followers_label": "subscribers",
            "display": p.get("display") or (handle.group(1) if handle else name),
            "verified": '"BADGE_STYLE_TYPE_VERIFIED' in page,
            "live": True if re.search(r'"(?:style|iconType)":"LIVE"', page) else None}


def _tiktok(name, base):
    page = _get(base["url"])
    m = re.search(r'<script[^>]+id="__UNIVERSAL_DATA_FOR_REHYDRATION__"[^>]*>(.*?)</script>', page, re.S)
    if m:
        try:
            scope = json.loads(m.group(1)).get("__DEFAULT_SCOPE__", {})
            detail = scope.get("webapp.user-detail", {})
            if detail.get("statusCode") in (10202, 10221):  # user doesn't exist / banned
                raise NotFound()
            info = detail.get("userInfo") or {}
            u, st = info.get("user") or {}, info.get("stats") or {}
            if u:
                return {**base, "found": True, "name": u.get("uniqueId") or name, "display": u.get("nickname"),
                        "avatar": u.get("avatarLarger") or u.get("avatarMedium"), "bio": u.get("signature"),
                        "followers": st.get("followerCount"), "verified": bool(u.get("verified")),
                        "live": True if str(u.get("roomId") or "") not in ("", "0") else None,
                        "likes": st.get("heartCount") or st.get("heart")}
        except NotFound:
            raise
        except (ValueError, AttributeError):
            pass
    return {**_from_meta(page, base), "found": True}


def _kick(name, base):
    try:
        d = json.loads(_get(f"https://kick.com/api/v2/channels/{name}", headers={"Accept": "application/json"}))
        u, ls = d.get("user") or {}, d.get("livestream")
        return {**base, "found": True, "name": d.get("slug") or name, "display": u.get("username"),
                "avatar": u.get("profile_pic"), "bio": u.get("bio"),
                "followers": d.get("followers_count") or d.get("followersCount"),
                "verified": bool(d.get("verified")), "live": bool(ls),
                "live_title": (ls or {}).get("session_title"), "viewers": (ls or {}).get("viewer_count"),
                "game": (((ls or {}).get("categories") or [{}])[0] or {}).get("name")}
    except NotFound:
        raise
    except Exception:  # noqa: BLE001 - Kick often blocks automated requests; try the page instead
        return {**_from_meta(_get(base["url"]), base), "found": True}


def profile_url(platform, name):
    if platform == "youtube":
        from .fetch import youtube_channel
        return youtube_channel(name)
    return {"twitch": f"https://www.twitch.tv/{name}", "tiktok": f"https://www.tiktok.com/@{name}",
            "kick": f"https://kick.com/{name}"}[platform]


def lookup(text, platform=None):
    """Profile card data for a name or channel URL. Always returns a dict (see 'found'/'error')."""
    platform, name = parse_streamer(text, platform)
    key = (platform, name.lower())
    with _lock:
        hit = _cache.get(key)
        if hit and time.time() - hit[0] < CACHE_SECONDS:
            return hit[1]
    base = {"platform": platform, "name": name, "display": None, "avatar": None, "bio": None,
            "followers": None, "live": None, "url": profile_url(platform, name), "found": False}
    try:
        result = {"twitch": _twitch, "youtube": _youtube, "tiktok": _tiktok, "kick": _kick}[platform](name, base)
    except NotFound:
        result = {**base, "error": "not_found"}
    except Exception as e:  # noqa: BLE001 - network blocked, site changed, timeout...
        result = {**base, "error": "unavailable", "detail": str(e)[:200]}
    result["followers"] = _num(result.get("followers"))
    if result.get("avatar") and not str(result["avatar"]).startswith("https://"):
        result["avatar"] = None
    for k in ("bio", "live_title", "display"):
        if result.get(k):
            result[k] = str(result[k])[:300]
    with _lock:
        _cache[key] = (time.time(), result)
    return result
