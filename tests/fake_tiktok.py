"""Stand-in for TikTok used ONLY by the tests. The website never imports this.

The response shape follows TikTok's documented oEmbed example. The video ID
chooses the behaviour, so every branch can be exercised without the internet.
"""
import json
import urllib.parse

import tiktok

GOOD_ID = "6718335390845095173"
MISSING_ID = "1111111111111111111"
DOWN_ID = "2222222222222222222"
HOSTILE_ID = "3333333333333333333"


def fake_open(url):
    parts = urllib.parse.urlsplit(url)
    if parts.path == "/oembed":
        video = urllib.parse.parse_qs(parts.query)["url"][0]
        if video.endswith(MISSING_ID):
            return 400, {}, b""
        if video.endswith(DOWN_ID):
            raise tiktok.LookupUnavailable("TikTok could not be reached.")
        title = "Scramble up your name and I will try to guess it #foryoupage #petsoftiktok #aesthetic"
        if video.endswith(HOSTILE_ID):
            title = '<img src=x onerror="window.hacked=1"> <script>window.hacked=1</script>'
        body = {
            "title": title,
            "author_name": "Test Creator",
            "author_url": "https://www.tiktok.com/@scout2015",
            "thumbnail_url": "",
        }
        return 200, {}, json.dumps(body).encode()

    redirects = {
        "/GoodShort1/": f"https://www.tiktok.com/@scout2015/video/{GOOD_ID}?_r=1",
        "/HomePage12/": "https://www.tiktok.com/",
        "/PhotoLink1/": "https://www.tiktok.com/@scout2015/photo/6718335390845095173",
        "/Elsewhere1/": "https://example.com/steal",
    }
    if parts.path in redirects:
        return 301, {"location": redirects[parts.path]}, b""
    return 404, {}, b""
