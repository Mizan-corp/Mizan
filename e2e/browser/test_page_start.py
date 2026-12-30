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


def test_a_page_whose_stylesheet_is_lost_is_covered(page, workspace):
    """A build names its stylesheet in the page; the development server doesn't, so one is put in."""
    asked = []

    def with_stylesheet(route):
        if route.request.resource_type != "document":
            return route.fallback()
        answer = route.fetch()
        return route.fulfill(response=answer, body=answer.text().replace("</head>", '<link rel="stylesheet" href="/assets/lost.css"></head>'))

    def drop(route):
        asked.append(route.request.url)
        return route.abort()

    page.route("**/login", with_stylesheet)
    page.route("**/assets/lost.css", drop)
    page.goto(login_page(workspace))
    page.get_by_text(WORDS).wait_for()
    page.locator("input[type=password]").wait_for(state="attached")  # the app runs behind it
    page.wait_for_timeout(1000)
    assert len(asked) == 2
    top = page.evaluate("document.elementFromPoint(innerWidth / 2, innerHeight / 2).closest('[role=alert]')?.textContent ?? ''")
    assert WORDS in top, "the words cover the unstyled app"


def test_a_page_that_started_never_says_it(page, workspace):
    page.goto(login_page(workspace))
    page.locator("input[type=password]").wait_for()
    page.evaluate("""() => { const s = document.createElement('script'); s.type = 'module'; s.src = '/assets/index-gone.js'; document.head.append(s); }""")
    page.wait_for_timeout(2500)
    expect(page.get_by_text(WORDS)).to_have_count(0)
    page.locator("input[type=password]").wait_for()
