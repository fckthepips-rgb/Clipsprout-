"""Browser test: drives every link, button and form in a real Chrome.

    python tests/e2e.py

Needs Playwright (see requirements-dev.txt). TikTok is replaced by the test
stand-in; everything else is the real app and a real temporary database.
Set CHROME_PATH to use an installed Chrome, and SHOTS to save screenshots.
"""
import os
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]

from playwright.sync_api import expect, sync_playwright  # noqa: E402
from werkzeug.serving import WSGIRequestHandler, make_server  # noqa: E402

import db  # noqa: E402
import tiktok  # noqa: E402
from app import create_app  # noqa: E402
from fake_tiktok import DOWN_ID, GOOD_ID, HOSTILE_ID, MISSING_ID, fake_open  # noqa: E402

SHOTS = os.environ.get("SHOTS")
SECTIONS = ["home", "services", "submit", "status", "results", "faq", "contact"]
checked = []


def ok(name):
    checked.append(name)
    print("PASS", name)


def video(video_id):
    return f"https://www.tiktok.com/@scout2015/video/{video_id}"


class Quiet(WSGIRequestHandler):
    def log(self, *args):
        pass


def shot(page, name, **kwargs):
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
        page.screenshot(path=os.path.join(SHOTS, name), **kwargs)


def no_overflow(page, label):
    extra = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    assert extra <= 0, f"{label}: page is {extra}px wider than the screen"


def submit(page, url, service="optimization", topic="chicken adobo", caption=""):
    page.fill("#url", url)
    page.select_option("#service", service)
    page.fill("#topic", topic)
    if caption:
        page.evaluate("document.querySelector('#caption-details').open = true")
    page.fill("#caption", caption) if caption else page.evaluate("document.querySelector('#caption').value = ''")
    page.click("#submit-button")


def run(base, database):
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("CHROME_PATH") or None)
        context = browser.new_context(viewport={"width": 412, "height": 915}, is_mobile=True, has_touch=True)
        context.grant_permissions(["clipboard-read", "clipboard-write"], origin=base)
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        # Chrome logs every 4xx response; those are triggered on purpose here.
        page.on("console", lambda m: errors.append(m.text)
                if m.type in ("error", "warning") and "Failed to load resource" not in m.text else None)
        page.goto(base)
        expect(page.locator("h1")).to_have_text("Free TikTok Views Trial")
        no_overflow(page, "home 412px")
        shot(page, "mobile-home.png")
        ok("page loads")

        # Navigation
        for section in SECTIONS:
            page.click("#menu-button")
            expect(page.locator("#menu-button")).to_have_attribute("aria-expanded", "true")
            page.click(f"#nav-links a[href='#{section}']")
            expect(page.locator("#nav-links")).to_be_hidden()
            expect(page.locator(f"#{section}")).to_be_in_viewport()
            assert page.url.endswith("#" + section)
        page.click("#menu-button")
        page.keyboard.press("Escape")
        expect(page.locator("#nav-links")).to_be_hidden()
        page.click(".brand")
        assert page.url.endswith("#home")
        page.click(".site-footer a")
        expect(page.locator("h1")).to_be_in_viewport()
        ok("all navigation links, menu, brand and back-to-top")

        for key in ["analysis", "captions", "hashtags", "optimization"]:
            page.click(f"button[data-service='{key}']")
            expect(page.locator("#service")).to_have_value(key)
            expect(page.locator("#url")).to_be_focused()
        ok("four 'Use this service' buttons")

        # Validation
        page.fill("#url", "")
        page.select_option("#service", "captions")
        page.fill("#topic", "")
        page.click("#submit-button")
        expect(page.locator("#url-message")).to_contain_text("Paste a TikTok")
        expect(page.locator("#topic-message")).to_contain_text("needs a topic")
        ok("empty fields are rejected")

        page.fill("#url", "https://youtube.com/watch?v=1")
        expect(page.locator("#url-message")).to_contain_text("Only tiktok.com")
        page.fill("#url", video(GOOD_ID))
        expect(page.locator("#url-message")).to_contain_text("Link format looks good")
        ok("live link check for bad and good links")

        page.fill("#url", "not a link")
        page.fill("#topic", "adobo")
        page.click("#submit-button")
        expect(page.locator("#status-current")).to_contain_text("Not processed")
        expect(page.locator("#url")).to_have_attribute("aria-invalid", "true")
        ok("server rejects an invalid link")

        submit(page, video(MISSING_ID))
        expect(page.locator("#url-message")).to_contain_text("no public video")
        ok("missing video shows an error")

        # Each service
        expected = {
            "analysis": ["Caption check", "Filming and posting tips"],
            "captions": ["Caption ideas", "Description ideas"],
            "hashtags": ["Recommended hashtags"],
            "optimization": ["Suggested full caption", "Opening hooks", "Caption ideas", "Recommended hashtags"],
        }
        ids = []
        for service, headings in expected.items():
            submit(page, video(GOOD_ID), service=service)
            expect(page.locator("#results-body h3").first).to_have_text("Your video")
            expect(page.locator("#results-body")).to_contain_text("Test Creator")
            for heading in headings:
                expect(page.locator("#results-body h3", has_text=heading)).to_be_visible()
            expect(page.locator("#status-current")).to_contain_text("Completed")
            expect(page.locator("#submit-button")).to_be_enabled()
            ids.append(page.get_attribute("#results-body", "data-id"))
            no_overflow(page, f"results {service}")
        assert len(set(ids)) == 4
        ok("all four services return and display results")
        page.locator("#results").scroll_into_view_if_needed()
        page.wait_for_timeout(5000)  # let toasts and smooth scrolling finish
        shot(page, "mobile-results.png")
        shot(page, "mobile-full.png", full_page=True)

        hook = page.locator("#results-body .card", has_text="Opening hooks").locator(".copy-item").first
        hook.locator("button").click()
        expect(page.locator(".toast", has_text="Copied").first).to_be_visible()
        assert page.evaluate("navigator.clipboard.readText()") == hook.locator("p").inner_text()
        page.locator("#status-current button", has_text="Copy ID").click()
        assert page.evaluate("navigator.clipboard.readText()") == ids[-1]
        ok("copy buttons put text on the clipboard")

        submit(page, video(DOWN_ID), service="analysis", topic="")
        expect(page.locator("#status-current")).to_contain_text("Completed without video details")
        expect(page.locator("#results-body")).to_contain_text("this video was not checked")
        expect(page.locator("#results-body")).to_contain_text("No caption was available")
        ok("unavailable lookup is clearly labelled")

        submit(page, video(HOSTILE_ID))
        expect(page.locator("#results-body .quote")).to_contain_text("<script>")
        assert page.evaluate("window.hacked") is None
        ok("hostile caption is shown as plain text")

        submit(page, "https://vm.tiktok.com/GoodShort1/", service="hashtags")
        expect(page.locator("#results-body")).to_contain_text("Test Creator")
        ok("short link works end to end")

        # Saved requests
        page.reload()
        assert page.locator("#recent-list li").count() == 7
        page.locator("#recent-list li").last.get_by_role("button", name="View").click()
        expect(page.locator("#results-body")).to_have_attribute("data-id", ids[0])
        ok("recent list survives reload and View works")

        page.fill("#lookup-id", "x")
        page.click("#lookup-form button")
        expect(page.locator("#lookup-message")).to_contain_text("Enter the request ID")
        page.fill("#lookup-id", "doesnotexist123")
        page.click("#lookup-form button")
        expect(page.locator("#lookup-message")).to_contain_text("No saved request")
        page.fill("#lookup-id", ids[1])
        page.click("#lookup-form button")
        expect(page.locator("#results-body")).to_have_attribute("data-id", ids[1])
        ok("open by ID: bad, unknown and real IDs")

        page.once("dialog", lambda d: d.dismiss())
        page.get_by_role("button", name="Delete this request").click()
        assert db.get_submission(database, ids[1])
        page.once("dialog", lambda d: d.accept())
        page.get_by_role("button", name="Delete this request").click()
        expect(page.locator("#results-body")).to_contain_text("Your results will appear here")
        assert db.get_submission(database, ids[1]) is None
        ok("Delete this request: cancel keeps it, confirm removes it from the database")

        page.once("dialog", lambda d: d.accept())
        page.locator("#recent-list li").last.get_by_role("button", name="Delete").click()
        expect(page.locator("#recent-list li")).to_have_count(5)
        assert db.get_submission(database, ids[0]) is None
        ok("Delete in the recent list")

        submit(page, video(GOOD_ID))
        page.get_by_role("button", name="Start another video").click()
        expect(page.locator("#url")).to_have_value("")
        expect(page.locator("#results-body")).to_contain_text("Your results will appear here")
        ok("Start another video")

        # Server unreachable
        page.route("**/api/submissions", lambda route: route.abort())
        submit(page, video(GOOD_ID))
        expect(page.locator("#status-current")).to_contain_text("Could not reach the server")
        expect(page.locator("#submit-button")).to_be_enabled()
        page.unroute("**/api/submissions")
        ok("network failure gives a clear message")

        for summary in page.locator("#faq summary").all():
            summary.click()
            expect(summary.locator("xpath=..")).to_have_attribute("open", "")
        ok("every FAQ item opens")

        page.click("#contact-form button")
        for field in ["name", "email", "message"]:
            expect(page.locator(f"#{field}-message")).not_to_be_empty()
        page.fill("#contact-name", "Ana")
        page.fill("#contact-email", "ana@example.com")
        page.fill("#contact-message", "This is a browser test message.")
        page.click("#contact-form button")
        expect(page.locator(".toast", has_text="saved for the site owner")).to_be_visible()
        expect(page.locator("#contact-message")).to_have_value("")
        assert db.list_messages(database)[0]["email"] == "ana@example.com"
        ok("contact form validates and saves to the database")

        for width in (320, 360, 768, 919, 920, 1280):
            page.set_viewport_size({"width": width, "height": 800})
            no_overflow(page, f"{width}px")
        ok("no sideways scrolling from 320px to 1280px")

        page.goto(base)
        expect(page.locator("#menu-button")).to_be_hidden()
        for section in SECTIONS:
            page.click(f"#nav-links a[href='#{section}']")
            expect(page.locator(f"#{section}")).to_be_in_viewport()
        page.click(".brand")
        page.wait_for_timeout(1000)
        shot(page, "desktop-home.png")
        ok("desktop navigation")

        assert not errors, "Browser errors: " + "; ".join(errors)
        ok("no JavaScript errors, console warnings or policy violations")
        browser.close()


def main():
    tiktok._open = fake_open
    with tempfile.TemporaryDirectory() as folder:
        database = os.path.join(folder, "e2e.db")
        app = create_app({"DATABASE": database, "RATE_LIMIT": 500})
        server = make_server("127.0.0.1", 0, app, threaded=True, request_handler=Quiet)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            run(f"http://127.0.0.1:{server.server_port}", database)
        finally:
            server.shutdown()
    print(f"\nAll {len(checked)} browser checks passed.")


if __name__ == "__main__":
    main()
