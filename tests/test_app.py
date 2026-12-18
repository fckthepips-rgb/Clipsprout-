import random
import urllib.error

import pytest

import db
import optimizer
import tiktok
from app import create_app
from fake_tiktok import DOWN_ID, GOOD_ID, HOSTILE_ID, MISSING_ID, fake_open

VIDEO = f"https://www.tiktok.com/@scout2015/video/{GOOD_ID}"


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(tiktok, "_open", fake_open)
    return create_app({
        "TESTING": True,
        "DATABASE": str(tmp_path / "test.db"),
        "ADMIN_TOKEN": "secret-token",
        "RATE_LIMIT": 1000,
    })


@pytest.fixture
def client(app):
    return app.test_client()


def submit(client, **overrides):
    body = {"url": VIDEO, "service": "optimization", "topic": "chicken adobo", "tone": "casual"}
    body.update(overrides)
    return client.post("/api/submissions", json=body)


# ---------- link validation ----------

@pytest.mark.parametrize("url,kind", [
    (VIDEO, "video"),
    (VIDEO + "?is_from_webapp=1&sender_device=pc", "video"),
    (f"tiktok.com/@a.b_c/video/{GOOD_ID}/", "video"),
    (f"  https://m.tiktok.com/@scout2015/video/{GOOD_ID}  ", "video"),
    ("https://vm.tiktok.com/TMYUVDcHs", "short"),
    ("https://vt.tiktok.com/ZSabc1234/", "short"),
    ("https://www.tiktok.com/t/ZTabc1234/", "short"),
    (f"https://m.tiktok.com/v/{GOOD_ID}.html", "short"),
])
def test_valid_links(url, kind):
    assert tiktok.parse_url(url)["kind"] == kind


@pytest.mark.parametrize("url", [
    "", "   ", None, 123, "hello", "https://youtube.com/watch?v=abc",
    f"https://tiktok.com.evil.com/@a/video/{GOOD_ID}",
    f"https://evil.com/https://www.tiktok.com/@a/video/{GOOD_ID}",
    f"https://user@www.tiktok.com/@a/video/{GOOD_ID}",
    f"https://www.tiktok.com:8080/@a/video/{GOOD_ID}",
    f"ftp://www.tiktok.com/@a/video/{GOOD_ID}",
    f"javascript://www.tiktok.com/@a/video/{GOOD_ID}",
    "https://www.tiktok.com/@scout2015",
    "https://www.tiktok.com/@scout2015/photo/123456789012",
    "https://www.tiktok.com/@scout2015/live",
    "https://www.tiktok.com/@scout2015/video/abc",
    "https://www.tiktok.com/",
    f"look at this {VIDEO}",
    "https://www.tiktok.com\\@evil.com/x",
    "https://www.tiktok.com:abc/@a/video/123456789",
    "https://[bad",
    "https://vm.tiktok.com/",
    "https://www.tiktok.com/t/" + "a" * 600,
])
def test_invalid_links(url):
    with pytest.raises(tiktok.InvalidURL):
        tiktok.parse_url(url)


def test_validate_endpoint(client):
    good = client.post("/api/validate", json={"url": VIDEO})
    assert good.status_code == 200 and good.json["valid"] is True
    bad = client.post("/api/validate", json={"url": "https://example.com"})
    assert bad.status_code == 400 and bad.json["error"]["field"] == "url"


# ---------- TikTok lookup ----------

def test_short_link_is_resolved():
    canonical, video_id, details, problem = None, None, None, None
    original = tiktok._open
    tiktok._open = fake_open
    try:
        canonical, video_id, details, problem = tiktok.lookup(tiktok.parse_url("https://vm.tiktok.com/GoodShort1/"))
    finally:
        tiktok._open = original
    assert canonical == VIDEO and video_id == GOOD_ID and details["author_name"] == "Test Creator"
    assert problem is None


@pytest.mark.parametrize("code,expected", [
    ("HomePage12", tiktok.VideoNotFound),
    ("Unknown123", tiktok.VideoNotFound),
    ("PhotoLink1", tiktok.InvalidURL),
])
def test_bad_short_links(monkeypatch, code, expected):
    monkeypatch.setattr(tiktok, "_open", fake_open)
    with pytest.raises(expected):
        tiktok.lookup(tiktok.parse_url(f"https://vm.tiktok.com/{code}/"))


def test_redirect_off_tiktok_is_not_followed(monkeypatch):
    seen = []

    def recording(url):
        seen.append(url)
        return fake_open(url)

    monkeypatch.setattr(tiktok, "_open", recording)
    *_, details, problem = tiktok.lookup(tiktok.parse_url("https://vm.tiktok.com/Elsewhere1/"))
    assert details is None and "unexpected" in problem
    assert seen == ["https://vm.tiktok.com/Elsewhere1/"]


@pytest.mark.parametrize("status,body", [(500, b""), (429, b""), (200, b"not json"), (200, b"[]"), (200, b"{}")])
def test_oembed_trouble_is_reported_as_unavailable(monkeypatch, status, body):
    monkeypatch.setattr(tiktok, "_open", lambda url: (status, {}, body))
    with pytest.raises(tiktok.LookupUnavailable):
        tiktok.fetch_oembed(VIDEO)


def test_network_failure_becomes_unavailable(monkeypatch):
    def fail(*args, **kwargs):
        raise urllib.error.URLError("offline")

    monkeypatch.setattr(tiktok._opener, "open", fail)
    with pytest.raises(tiktok.LookupUnavailable):
        tiktok.fetch_oembed(VIDEO)


# ---------- submissions and database ----------

def test_full_submission_is_saved_and_can_be_deleted(client, app):
    created = submit(client)
    assert created.status_code == 201
    record = created.json
    assert record["status"] == "completed"
    assert record["video"]["details"]["author_name"] == "Test Creator"
    assert record["caption_source"] == "tiktok"
    assert set(record["sections"]) == {"checks", "rewrite", "hooks", "captions", "descriptions",
                                       "hashtags", "video_tips"}
    assert db.get_submission(app.config["DATABASE"], record["id"]) == record
    assert client.get(f"/api/submissions/{record['id']}").json == record
    assert client.delete(f"/api/submissions/{record['id']}").status_code == 204
    assert client.get(f"/api/submissions/{record['id']}").status_code == 404
    assert client.delete(f"/api/submissions/{record['id']}").status_code == 404


@pytest.mark.parametrize("service,keys", [
    ("analysis", {"checks", "video_tips"}),
    ("captions", {"captions", "descriptions"}),
    ("hashtags", {"hashtags"}),
])
def test_each_service(client, service, keys):
    response = submit(client, service=service)
    assert response.status_code == 201
    assert set(response.json["sections"]) == keys


def test_unavailable_lookup_is_labelled_not_faked(client):
    record = submit(client, url=f"https://www.tiktok.com/@a/video/{DOWN_ID}", service="analysis", topic="").json
    assert record["status"] == "completed_without_video_details"
    assert record["video"]["details"] is None
    assert "checks" not in record["sections"]
    outcomes = {s["name"]: s["outcome"] for s in record["steps"]}
    assert outcomes["TikTok public details"] == "unavailable"
    assert outcomes["Caption check"] == "skipped"


def test_pasted_caption_is_checked_when_lookup_fails(client):
    record = submit(client, url=f"https://www.tiktok.com/@a/video/{DOWN_ID}",
                    caption="How do you cook adobo? #adobo #food #cooking").json
    assert record["caption_source"] == "you"
    assert record["sections"]["checks"]["passed"] == 8


def test_missing_video_is_rejected_and_not_saved(client, app):
    response = submit(client, url=f"https://www.tiktok.com/@a/video/{MISSING_ID}")
    assert response.status_code == 422 and response.json["error"]["code"] == "video_not_found"
    with db.connect(app.config["DATABASE"]) as connection:
        assert connection.execute("SELECT COUNT(*) FROM submissions").fetchone()[0] == 0


@pytest.mark.parametrize("change,field", [
    ({"url": "nope"}, "url"),
    ({"service": "free_views"}, "service"),
    ({"service": ["captions"]}, "service"),
    ({"tone": "angry"}, "tone"),
    ({"tone": {"a": 1}}, "tone"),
    ({"topic": ""}, "topic"),
    ({"topic": "!"}, "topic"),
    ({"topic": "x" * 61}, "topic"),
    ({"topic": "https://spam.example"}, "topic"),
    ({"topic": 5}, "topic"),
    ({"caption": "x" * 4001}, "caption"),
])
def test_input_validation(client, change, field):
    response = submit(client, **change)
    assert response.status_code == 400
    assert response.json["error"]["field"] == field


def test_bad_requests(client):
    assert client.post("/api/submissions", data="url=x").status_code == 415
    assert client.post("/api/submissions", data="{", content_type="application/json").status_code == 400
    assert client.post("/api/submissions", json=[1]).status_code == 400
    assert client.post("/api/submissions", data="x" * 40000, content_type="application/json").status_code == 413
    assert client.get("/api/submissions/bad!id").status_code == 400
    assert client.get("/api/nothing").json["error"]["code"] == "http_error"
    assert client.get("/api/contact").status_code == 405


def test_hostile_ids_and_text_are_harmless(client, app):
    assert client.get("/api/submissions/' OR 1=1 --").status_code == 400
    response = submit(client, topic="adobo'); DROP TABLE submissions; --")
    assert response.status_code == 201
    db.ping(app.config["DATABASE"])


def test_unexpected_error_hides_details(client, monkeypatch):
    def boom(*args):
        raise RuntimeError("private detail")

    monkeypatch.setattr(db, "save_submission", boom)
    response = submit(client)
    assert response.status_code == 500
    assert "private detail" not in response.get_data(as_text=True)


# ---------- contact and admin ----------

def test_contact_saves_and_admin_reads(client):
    message = {"name": "Ana", "email": "ana@example.com", "message": "Hello, this is a test message."}
    assert client.post("/api/contact", json=message).status_code == 201
    assert client.get("/api/admin/messages").status_code == 401
    wrong = client.get("/api/admin/messages", headers={"Authorization": "Bearer nope"})
    assert wrong.status_code == 401
    right = client.get("/api/admin/messages", headers={"Authorization": "Bearer secret-token"})
    assert right.json["messages"][0]["email"] == "ana@example.com"


def test_admin_is_off_without_token(tmp_path):
    off = create_app({"DATABASE": str(tmp_path / "x.db"), "ADMIN_TOKEN": ""}).test_client()
    assert off.get("/api/admin/messages").status_code == 404


@pytest.mark.parametrize("change,field", [
    ({"name": "A"}, "name"),
    ({"email": "not-an-email"}, "email"),
    ({"message": "short"}, "message"),
    ({"message": "x" * 2001}, "message"),
])
def test_contact_validation(client, change, field):
    body = {"name": "Ana", "email": "ana@example.com", "message": "A long enough message."}
    body.update(change)
    response = client.post("/api/contact", json=body)
    assert response.status_code == 400 and response.json["error"]["field"] == field


def test_contact_bot_trap(client):
    body = {"name": "Bot", "email": "b@example.com", "message": "Buy cheap things now", "website": "x"}
    assert client.post("/api/contact", json=body).status_code == 400


def test_rate_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(tiktok, "_open", fake_open)
    limited = create_app({"DATABASE": str(tmp_path / "r.db"), "RATE_LIMIT": 2}).test_client()
    codes = [submit(limited).status_code for _ in range(3)]
    assert codes == [201, 201, 429]


# ---------- pages, headers, commands ----------

def test_page_assets_and_headers(client):
    page = client.get("/")
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    for anchor in ("home", "services", "submit", "status", "results", "faq", "contact"):
        assert f'id="{anchor}"' in html
    for asset in ("/static/css/style.css", "/static/js/main.js", "/static/favicon.svg"):
        assert client.get(asset).status_code == 200
    assert "frame-ancestors 'none'" in page.headers["Content-Security-Policy"]
    assert client.get("/api/health").json == {"status": "ok", "database": "ok"}


def test_cli_commands(app, client):
    runner = app.test_cli_runner()
    assert "Database ready" in runner.invoke(args=["init-db"]).output
    assert "No messages yet" in runner.invoke(args=["messages"]).output


# ---------- writing rules ----------

def test_hashtags_never_exceed_five_and_skip_filler():
    for topic in ("chicken adobo", "pet dog travel food makeup game", "tech", "x" * 60):
        ideas = optimizer.hashtag_ideas(topic, "funny", "#fyp #viral #mytag")
        assert 1 <= len(ideas["recommended"]) <= 5
        assert "#fyp" not in ideas["recommended"] + ideas["alternates"]


def test_caption_check_flags_weak_caption():
    result = optimizer.check_caption("#fyp #viral")
    failed = {item["label"] for item in result["items"] if not item["passed"]}
    assert "Says what the video is about" in failed and "Avoids filler hashtags" in failed
    assert all(item["fix"] for item in result["items"] if not item["passed"])


def test_every_template_fills_cleanly():
    for tone, templates in optimizer.CAPTIONS.items():
        for template in templates + optimizer.HOOKS + optimizer.DESCRIPTIONS:
            text = optimizer._fill(template, "latte art")
            assert "{" not in text and "latte art" in text.lower(), (tone, template)
    sections = optimizer.build_sections("optimization", "latte art", "funny", "", random.Random(1))
    assert len(sections["rewrite"]) < 2200


@pytest.mark.parametrize("caption,invites", [
    ("I will try to guess your name", False),
    ("Try this at home", True),
    ("Tell me your favorite", True),
    ("Which one wins?", True),
])
def test_invites_a_response_rule(caption, invites):
    items = {i["label"]: i["passed"] for i in optimizer.check_caption(caption)["items"]}
    assert items["Invites a response"] is invites


def test_proxy_setting_uses_forwarded_address(tmp_path, monkeypatch):
    monkeypatch.setattr(tiktok, "_open", fake_open)
    proxied = create_app({"DATABASE": str(tmp_path / "p.db"), "RATE_LIMIT": 1, "TRUST_PROXY": 1}).test_client()
    body = {"url": VIDEO, "service": "analysis"}
    first = proxied.post("/api/submissions", json=body, headers={"X-Forwarded-For": "203.0.113.1"})
    other = proxied.post("/api/submissions", json=body, headers={"X-Forwarded-For": "203.0.113.2"})
    again = proxied.post("/api/submissions", json=body, headers={"X-Forwarded-For": "203.0.113.1"})
    assert (first.status_code, other.status_code, again.status_code) == (201, 201, 429)
