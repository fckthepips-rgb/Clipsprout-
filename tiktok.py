"""TikTok link validation and public video lookup.

Only TikTok's public oEmbed endpoint and TikTok's own short-link redirects are
used. No scraping, no login and no API key. Outgoing requests are limited to
the TikTok hosts listed below, so a submitted link can never make the server
call any other site.
"""
import http.client
import json
import re
import urllib.error
import urllib.parse
import urllib.request

OEMBED_URL = "https://www.tiktok.com/oembed"
MAIN_HOSTS = {"tiktok.com", "www.tiktok.com", "m.tiktok.com"}
SHORT_HOSTS = {"vm.tiktok.com", "vt.tiktok.com"}
ALLOWED_HOSTS = MAIN_HOSTS | SHORT_HOSTS

MAX_URL_LENGTH = 500
MAX_RESPONSE_BYTES = 200_000
TIMEOUT_SECONDS = 6
MAX_REDIRECTS = 3

VIDEO_PATH = re.compile(r"^/@([A-Za-z0-9._]{1,24})/video/([0-9]{8,25})/?$")
PHOTO_PATH = re.compile(r"^/@[A-Za-z0-9._]{1,24}/photo/[0-9]+/?$")
PROFILE_PATH = re.compile(r"^/@[A-Za-z0-9._]{1,24}/?$")
LIVE_PATH = re.compile(r"^/@[A-Za-z0-9._]{1,24}/live/?$")
SHORT_PATH = re.compile(r"^/([A-Za-z0-9]{5,24})/?$")
T_PATH = re.compile(r"^/t/([A-Za-z0-9]{5,24})/?$")
V_PATH = re.compile(r"^/v/([0-9]{8,25})(?:\.html)?/?$")

EXAMPLE = "https://www.tiktok.com/@name/video/1234567890123456789"


class InvalidURL(ValueError):
    """The text is not a supported TikTok video link."""


class VideoNotFound(Exception):
    """TikTok says there is no public video at this link."""


class LookupUnavailable(Exception):
    """TikTok could not be asked, so nothing is known about the video."""


def parse_url(raw):
    """Validate a link without using the network.

    Returns a dict: kind ("video" or "short"), url (rebuilt from trusted
    parts), video_id and username (both None for short links).
    """
    if not isinstance(raw, str) or not raw.strip():
        raise InvalidURL("Paste a TikTok video link.")
    text = raw.strip()
    if len(text) > MAX_URL_LENGTH:
        raise InvalidURL("That link is too long.")
    if any(ch.isspace() or ord(ch) < 32 for ch in text) or "\\" in text:
        raise InvalidURL("Paste only the link, with no spaces or other text.")
    if "://" not in text:
        text = "https://" + text

    try:
        parts = urllib.parse.urlsplit(text)
        port = parts.port
    except ValueError:
        raise InvalidURL("That is not a valid web address.") from None

    if parts.scheme.lower() not in ("http", "https"):
        raise InvalidURL("The link must start with https://.")
    host = (parts.hostname or "").lower()
    if host not in ALLOWED_HOSTS or parts.username or parts.password or port not in (None, 80, 443):
        raise InvalidURL("Only tiktok.com video links are supported. Example: " + EXAMPLE)

    path = parts.path

    if host in SHORT_HOSTS:
        match = SHORT_PATH.match(path)
        if match:
            return _short(f"https://{host}/{match.group(1)}/")
    else:
        match = VIDEO_PATH.match(path)
        if match:
            username, video_id = match.groups()
            return {
                "kind": "video",
                "url": f"https://www.tiktok.com/@{username}/video/{video_id}",
                "video_id": video_id,
                "username": username,
            }
        match = T_PATH.match(path)
        if match:
            return _short(f"https://www.tiktok.com/t/{match.group(1)}/")
        match = V_PATH.match(path)
        if match:
            return _short(f"https://m.tiktok.com/v/{match.group(1)}.html")
        if PHOTO_PATH.match(path):
            raise InvalidURL("That is a photo post. Only video links are supported.")
        if LIVE_PATH.match(path):
            raise InvalidURL("That is a LIVE link. Paste a link to a posted video.")
        if PROFILE_PATH.match(path):
            raise InvalidURL("That is a profile link. Open one video, tap Share, then Copy link.")

    raise InvalidURL("That TikTok link is not a video link. Open the video, tap Share, then Copy link.")


def _short(url):
    return {"kind": "short", "url": url, "video_id": None, "username": None}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Redirects are followed by hand so every hop can be checked."""

    def redirect_request(self, *args, **kwargs):
        return None


_opener = urllib.request.build_opener(_NoRedirect)


def _open(url):
    """GET a URL. Returns (status, lower-cased headers, body bytes)."""
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "ClipSprout/1.0", "Accept": "application/json, text/html"},
    )
    try:
        with _opener.open(request, timeout=TIMEOUT_SECONDS) as response:
            headers = {k.lower(): v for k, v in response.headers.items()}
            return response.status, headers, response.read(MAX_RESPONSE_BYTES)
    except urllib.error.HTTPError as error:
        headers = {k.lower(): v for k, v in (error.headers or {}).items()}
        return error.code, headers, b""
    except (urllib.error.URLError, http.client.HTTPException, OSError) as error:
        raise LookupUnavailable("TikTok could not be reached.") from error


def resolve_short(url):
    """Follow a TikTok short link until it points at a video."""
    current = url
    for _ in range(MAX_REDIRECTS):
        status, headers, _body = _open(current)
        if status in (404, 410):
            raise VideoNotFound()
        if status not in (301, 302, 303, 307, 308) or not headers.get("location"):
            raise LookupUnavailable("TikTok did not expand the short link.")

        target = urllib.parse.urljoin(current, headers["location"])
        parts = urllib.parse.urlsplit(target)
        host = (parts.hostname or "").lower()
        if parts.scheme != "https" or host not in ALLOWED_HOSTS:
            raise LookupUnavailable("The short link redirected somewhere unexpected.")

        if host in MAIN_HOSTS:
            if VIDEO_PATH.match(parts.path):
                return parse_url(f"https://www.tiktok.com{parts.path}")
            if PHOTO_PATH.match(parts.path):
                raise InvalidURL("That short link opens a photo post. Only video links are supported.")
            if parts.path in ("", "/"):
                # TikTok sends expired or mistyped short links to its home page.
                raise VideoNotFound()
        current = urllib.parse.urlunsplit((parts.scheme, host, parts.path, parts.query, ""))
    raise LookupUnavailable("The short link redirected too many times.")


def _tiktok_link(value):
    if isinstance(value, str) and value.startswith("https://www.tiktok.com/"):
        return value
    return None


def fetch_oembed(video_url):
    """Return public details for a video from TikTok's oEmbed endpoint."""
    query = urllib.parse.urlencode({"url": video_url})
    status, _headers, body = _open(f"{OEMBED_URL}?{query}")
    if status in (400, 404):
        raise VideoNotFound()
    if status != 200:
        raise LookupUnavailable(f"TikTok answered with status {status}.")
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise LookupUnavailable("TikTok sent an unreadable answer.") from None
    if not isinstance(data, dict) or not (data.get("title") or data.get("author_name")):
        raise LookupUnavailable("TikTok sent no video details.")

    thumbnail = data.get("thumbnail_url")
    return {
        "title": str(data.get("title") or "")[:4000],
        "author_name": str(data.get("author_name") or "")[:100],
        "author_url": _tiktok_link(data.get("author_url")),
        "thumbnail_url": thumbnail if isinstance(thumbnail, str) and thumbnail.startswith("https://") else None,
    }


def lookup(parsed):
    """Look up a parsed link.

    Returns (canonical_url, video_id, details, problem). When TikTok cannot be
    asked, details is None and problem explains why. Raises VideoNotFound or
    InvalidURL when TikTok shows the link is no good.
    """
    canonical, video_id = parsed["url"], parsed["video_id"]
    try:
        if parsed["kind"] == "short":
            resolved = resolve_short(parsed["url"])
            canonical, video_id = resolved["url"], resolved["video_id"]
        return canonical, video_id, fetch_oembed(canonical), None
    except LookupUnavailable as error:
        return canonical, video_id, None, str(error)
