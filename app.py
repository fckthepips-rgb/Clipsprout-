"""ClipSprout: caption, hashtag and hook help for TikTok creators.

Run locally with:  python app.py
"""
import hmac
import os
import re
import secrets
import threading
import time
from collections import deque
from datetime import datetime, timezone

from dotenv import load_dotenv
from flask import Flask, current_app, jsonify, render_template, request
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

import db
import optimizer
import tiktok

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")
SUBMISSION_ID = re.compile(r"^[A-Za-z0-9_-]{8,32}$")


class ApiError(Exception):
    def __init__(self, message, status=400, field=None, code="invalid_request"):
        super().__init__(message)
        self.message, self.status, self.field, self.code = message, status, field, code


class RateLimiter:
    """Small in-memory limiter. Counts are per server process."""

    def __init__(self, window_seconds=60):
        self.window = window_seconds
        self.hits = {}
        self.lock = threading.Lock()

    def allow(self, key, limit):
        now = time.monotonic()
        with self.lock:
            if len(self.hits) > 10_000:
                self.hits.clear()
            queue = self.hits.setdefault(key, deque())
            while queue and now - queue[0] > self.window:
                queue.popleft()
            if len(queue) >= limit:
                return False
            queue.append(now)
            return True


def create_app(test_config=None):
    load_dotenv(os.path.join(BASE_DIR, ".env"))
    app = Flask(__name__)

    database = os.environ.get("DATABASE_PATH") or os.path.join("instance", "clipsprout.db")
    app.config.update(
        DATABASE=os.path.join(BASE_DIR, database),  # absolute paths are kept as they are
        ADMIN_TOKEN=os.environ.get("ADMIN_TOKEN", ""),
        RATE_LIMIT=int(os.environ.get("RATE_LIMIT_PER_MINUTE") or 20),
        TRUST_PROXY=int(os.environ.get("TRUST_PROXY") or 0),
        MAX_CONTENT_LENGTH=32 * 1024,
    )
    app.config.update(test_config or {})
    if app.config["TRUST_PROXY"]:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=int(app.config["TRUST_PROXY"]), x_proto=1)

    db.init_db(app.config["DATABASE"])
    app.extensions["limiter"] = RateLimiter()
    register_routes(app)
    register_errors(app)
    register_commands(app)
    return app


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def rate_limit(bucket, multiplier=1):
    key = (request.remote_addr, bucket)
    if not current_app.extensions["limiter"].allow(key, current_app.config["RATE_LIMIT"] * multiplier):
        raise ApiError("Too many requests. Wait a minute, then try again.", 429, code="rate_limited")


def json_body():
    # Requiring JSON also stops other websites from posting forms to this API.
    if not request.is_json:
        raise ApiError("Send the request as JSON.", 415, code="unsupported_media_type")
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ApiError("The request body is not valid JSON.")
    return data


def text_field(data, name, label, minimum=0, maximum=200):
    value = data.get(name)
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ApiError(f"{label} must be text.", field=name)
    value = value.replace("\x00", "").strip()
    if minimum and not value:
        raise ApiError(f"{label} is required.", field=name)
    if value and len(value) < minimum:
        raise ApiError(f"{label} needs at least {minimum} characters.", field=name)
    if len(value) > maximum:
        raise ApiError(f"{label} can be at most {maximum} characters.", field=name)
    return value


def parse_link(raw):
    try:
        return tiktok.parse_url(raw)
    except tiktok.InvalidURL as error:
        raise ApiError(str(error), field="url", code="invalid_url") from None


def read_submission(data):
    """Validate everything before any network or database work."""
    service = data.get("service")
    if not isinstance(service, str) or service not in optimizer.SERVICES:
        raise ApiError("Choose a service from the list.", field="service")
    parsed = parse_link(data.get("url"))

    tone = data.get("tone") or "casual"
    if not isinstance(tone, str) or tone not in optimizer.TONES:
        raise ApiError("Choose a tone from the list.", field="tone")

    topic = " ".join(text_field(data, "topic", "Topic", maximum=60).replace("#", " ").split())
    if topic:
        if len(topic) < 2 or len(optimizer.slug(topic)) < 2:
            raise ApiError("Describe the topic in a few words, such as: chicken adobo.", field="topic")
        if "://" in topic:
            raise ApiError("The topic should be words, not a link.", field="topic")
    elif optimizer.SERVICES[service]["needs_topic"]:
        raise ApiError("Tell us what the video is about. This service needs a topic.", field="topic")

    caption = text_field(data, "caption", "Caption", maximum=4000)
    return parsed, service, topic, tone, caption


def step(name, outcome, detail):
    return {"name": name, "outcome": outcome, "detail": detail}


def process_submission(data):
    parsed, service, topic, tone, caption = read_submission(data)
    steps = [step("Link format", "done", "This is a supported TikTok link format.")]

    try:
        canonical, video_id, details, problem = tiktok.lookup(parsed)
    except tiktok.InvalidURL as error:
        raise ApiError(str(error), field="url", code="invalid_url") from None
    except tiktok.VideoNotFound:
        raise ApiError(
            "TikTok has no public video at this link. It may be private, deleted or mistyped.",
            422, field="url", code="video_not_found",
        ) from None

    if details:
        steps.append(step("TikTok public details", "done", "Received from TikTok's oEmbed service."))
    else:
        steps.append(step(
            "TikTok public details", "unavailable",
            f"{problem} The video was not checked, and results use only what you typed.",
        ))

    caption_source = "you" if caption else None
    if not caption and details and details["title"]:
        caption, caption_source = details["title"], "tiktok"

    sections = optimizer.build_sections(service, topic, tone, caption)

    if service in ("analysis", "optimization"):
        if "checks" in sections:
            origin = "you pasted" if caption_source == "you" else "TikTok returned"
            steps.append(step("Caption check", "done", f"Checked the caption {origin}."))
        else:
            steps.append(step("Caption check", "skipped", "No caption available. Paste yours and run it again."))
    if service != "analysis":
        steps.append(step("Writing ideas", "done", "Built from your topic using ClipSprout's templates."))
    steps.append(step("Saved", "done", "Stored in the database under your request ID."))

    record = {
        "id": secrets.token_urlsafe(12),
        "created_at": now_iso(),
        "status": "completed" if details else "completed_without_video_details",
        "service": service,
        "service_label": optimizer.SERVICES[service]["label"],
        "submitted_url": data["url"].strip(),
        "topic": topic,
        "tone": tone,
        "video": {"url": canonical, "video_id": video_id, "details": details},
        "caption_used": caption,
        "caption_source": caption_source,
        "steps": steps,
        "sections": sections,
    }
    db.save_submission(current_app.config["DATABASE"], record)
    return record


def register_routes(app):
    @app.get("/")
    def home():
        return render_template("index.html", services=optimizer.SERVICES, tones=optimizer.TONES)

    @app.get("/api/health")
    def health():
        db.ping(app.config["DATABASE"])
        return jsonify(status="ok", database="ok")

    @app.post("/api/validate")
    def validate():
        """Format check only. It does not contact TikTok."""
        rate_limit("validate", multiplier=4)
        parsed = parse_link(json_body().get("url"))
        return jsonify(valid=True, kind=parsed["kind"], url=parsed["url"])

    @app.post("/api/submissions")
    def create_submission():
        rate_limit("submit")
        return jsonify(process_submission(json_body())), 201

    def require_id(submission_id):
        if not SUBMISSION_ID.match(submission_id):
            raise ApiError("That request ID is not valid.", field="id")

    missing = "No saved request has that ID. It may have been deleted."

    @app.get("/api/submissions/<submission_id>")
    def get_submission(submission_id):
        require_id(submission_id)
        record = db.get_submission(app.config["DATABASE"], submission_id)
        if not record:
            raise ApiError(missing, 404, code="not_found")
        return jsonify(record)

    @app.delete("/api/submissions/<submission_id>")
    def delete_submission(submission_id):
        require_id(submission_id)
        if not db.delete_submission(app.config["DATABASE"], submission_id):
            raise ApiError(missing, 404, code="not_found")
        return "", 204

    @app.post("/api/contact")
    def contact():
        rate_limit("contact")
        data = json_body()
        if data.get("website"):  # hidden field that only bots fill in
            raise ApiError("The message was rejected as automated spam.")
        name = text_field(data, "name", "Name", 2, 80)
        email = text_field(data, "email", "Email", 5, 254)
        if not EMAIL.match(email):
            raise ApiError("Enter a valid email address.", field="email")
        message = text_field(data, "message", "Message", 10, 2000)
        message_id = db.save_message(app.config["DATABASE"], now_iso(), name, email, message)
        return jsonify(id=message_id, saved=True), 201

    @app.get("/api/admin/messages")
    def admin_messages():
        token = app.config["ADMIN_TOKEN"]
        if not token:
            raise ApiError("Not found.", 404, code="not_found")
        rate_limit("admin")
        supplied = request.headers.get("Authorization", "")
        if not hmac.compare_digest(supplied.encode(), f"Bearer {token}".encode()):
            raise ApiError("Wrong or missing admin token.", 401, code="unauthorized")
        return jsonify(messages=db.list_messages(app.config["DATABASE"]))

    @app.after_request
    def security_headers(response):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' https:; base-uri 'none'; "
            "form-action 'self'; frame-ancestors 'none'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response


def register_errors(app):
    def payload(message, status, code, field=None):
        return jsonify(error={"code": code, "message": message, "field": field}), status

    @app.errorhandler(ApiError)
    def api_error(error):
        return payload(error.message, error.status, error.code, error.field)

    @app.errorhandler(HTTPException)
    def http_error(error):
        if request.path.startswith("/api/"):
            messages = {
                404: "That address does not exist.",
                405: "That action is not allowed here.",
                413: "The request is too large.",
            }
            return payload(messages.get(error.code, error.name), error.code, "http_error")
        return error

    @app.errorhandler(Exception)
    def unexpected_error(error):
        app.logger.exception("Unhandled error")
        return payload("Something went wrong on the server. Please try again.", 500, "server_error")


def register_commands(app):
    @app.cli.command("init-db")
    def init_db_command():
        """Create the database tables."""
        db.init_db(app.config["DATABASE"])
        print("Database ready:", app.config["DATABASE"])

    @app.cli.command("messages")
    def messages_command():
        """Print contact form messages."""
        rows = db.list_messages(app.config["DATABASE"])
        if not rows:
            print("No messages yet.")
        for row in rows:
            # repr() keeps a sender from injecting terminal control codes.
            print(f"#{row['id']} {row['created_at']} {row['name']!r} <{row['email']!r}>\n  {row['message']!r}\n")


if __name__ == "__main__":
    application = create_app()
    application.run(
        host=os.environ.get("APP_HOST") or "127.0.0.1",
        port=int(os.environ.get("PORT") or 5000),
    )
