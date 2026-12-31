"""The page before the app starts: its fonts come from Mizan, and when the app's own file doesn't arrive the page tries once
more by itself and then says so, in Arabic and English. A page that did start never shows those words."""
import re

import pytest
from playwright.sync_api import Browser, expect

from conftest import workspace_url

ENTRY = re.compile(r"/src/main\.tsx|/assets/index-[^/]*\.js")
PART = re.compile(r"/src/App\.tsx|/assets/vendor-[^/]*\.js")  # a file the entry needs
WORDS = "ميزان ما فتحش"


@pytest.fixture()
def page(browser: Browser):
    context = browser.new_context(viewport={"width": 390, "height": 844})
    yield context.new_page()
    context.close()


def login_page(workspace) -> str:
    return workspace_url(workspace["slug"], "/login")


def test_nothing_is_asked_of_another_host(page, workspace):
    hosts = set()
    page.on("request", lambda r: hosts.add(re.sub(r"^(\w+)://([^/:]+).*", r"\2", r.url)))
    page.goto(login_page(workspace))
    page.locator("input[type=password]").wait_for()
    page.wait_for_load_state("networkidle")
    assert {h for h in hosts if h not in ("localhost", "127.0.0.1") and not h.startswith(("data:", "blob:"))} == set()


def test_a_file_dropped_once_opens_by_itself(page, workspace):
    dropped = []

    def once(route):
        if dropped:
            return route.continue_()
        dropped.append(route.request.url)
        return route.abort()

    page.route(ENTRY, once)
    page.goto(login_page(workspace))
    page.locator("input[type=password]").wait_for()
    assert len(dropped) == 1
    expect(page.get_by_text(WORDS)).to_have_count(0)


@pytest.mark.parametrize("file", [ENTRY, PART], ids=["entry", "part"])
def test_a_file_that_never_comes_is_said_and_can_be_tried_again(page, workspace, file):
    asked = []

    def drop(route):
        asked.append(route.request.url)
        return route.abort()

    page.route(file, drop)
    page.goto(login_page(workspace))
    page.get_by_text(WORDS).wait_for()
    page.get_by_text("Mizan didn’t open").wait_for()
    assert len(asked) == 2, "one quiet retry"
    page.wait_for_timeout(3000)
    assert len(asked) == 2, "and no more by itself"
    page.unroute(file)
    page.get_by_role("button", name="جرّب تاني").click()
    page.locator("input[type=password]").wait_for()


def _with(page, tag: str) -> None:
    """The page as somebody on the way hands it out: with `tag` at its end."""
    def put(route):
        if route.request.resource_type != "document":
            return route.fallback()
        answer = route.fetch()
        return route.fulfill(response=answer, body=answer.text().replace("</body>", f"{tag}</body>"))

    page.route("**/login", put)


def _nothing_over_it(page) -> None:
    box = page.locator("input[type=password]")
    box.wait_for()
    page.wait_for_timeout(2500)
    expect(page.get_by_text(WORDS)).to_have_count(0)
    box.click(timeout=3000)  # refused when something lies over it


def test_a_stylesheet_lost_for_good_never_covers_the_app(page, workspace):
    """A build names its stylesheet in the page; the development server doesn't, so one is put in."""
    asked = []

    def drop(route):
        asked.append(route.request.url)
        return route.abort()

    _with(page, '<link rel="stylesheet" href="/assets/lost.css">')
    page.route("**/assets/lost.css", drop)
    page.goto(login_page(workspace))
    page.wait_for_timeout(2500)
    _nothing_over_it(page)
    assert len(asked) == 2, "one quiet retry"


@pytest.mark.parametrize("arrives", [False, True], ids=["blocked", "arrives"])
def test_a_script_cloudflare_adds_changes_nothing(page, workspace, arrives):
    """r705: Cloudflare's counter comes after the app's file, as a module too, and the content policy blocks it."""
    opened = []
    page.on("request", lambda r: opened.append(1) if r.resource_type == "document" else None)
    _with(page, '<script type="module" src="https://static.cloudflareinsights.com/beacon.min.js/v1"></script>')
    page.route("https://static.cloudflareinsights.com/**", lambda r: r.fulfill(content_type="text/javascript", headers={"Access-Control-Allow-Origin": "*"}, body="") if arrives else r.abort())
    page.goto(login_page(workspace))
    _nothing_over_it(page)
    assert len(opened) == 1, "and the page isn't loaded a second time for it"


def test_a_page_that_started_never_says_it(page, workspace):
    page.goto(login_page(workspace))
    page.locator("input[type=password]").wait_for()
    page.evaluate("""() => { const s = document.createElement('script'); s.type = 'module'; s.src = '/assets/index-gone.js'; document.head.append(s); }""")
    page.wait_for_timeout(2500)
    expect(page.get_by_text(WORDS)).to_have_count(0)
    page.locator("input[type=password]").wait_for()
