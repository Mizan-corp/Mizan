"""A message (toast) that comes while a window is open: its words read at 4.5 to 1 on a solid background, a screen reader is
given it, and pressing it closed leaves the window open. Over both kinds of window, light and dark."""
import pytest
from playwright.sync_api import Browser, expect

from conftest import erp_sign_in, workspace_url

KINDS = ("success", "error", "warning", "info")

# The app's own toast(), taken from React, so the message is drawn as the screens draw it.
SHOW = """([kind, text]) => {
  const root = document.getElementById('root'), at = root[Object.keys(root).find((k) => k.startsWith('__reactContainer$'))];
  for (const todo = [at.stateNode.current]; todo.length;) {
    const f = todo.pop(), show = f.memoizedProps?.value?.toast;
    if (typeof show === 'function') return show(kind, text);
    if (f.sibling) todo.push(f.sibling);
    if (f.child) todo.push(f.child);
  }
  throw new Error('no toast()');
}"""

DRAWN = """(e) => {
  const x = document.createElement('canvas').getContext('2d', { willReadFrequently: true });
  const rgba = (c) => { x.clearRect(0, 0, 1, 1); x.fillStyle = c; x.fillRect(0, 0, 1, 1); return [...x.getImageData(0, 0, 1, 1).data]; };
  const s = getComputedStyle(e), back = rgba(s.backgroundColor), words = rgba(s.color);
  const light = (c) => c.slice(0, 3).map((v) => v / 255).map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)).reduce((a, v, i) => a + v * [0.2126, 0.7152, 0.0722][i], 0);
  const [a, b] = [light(back), light(words)].sort((p, q) => q - p);
  return { solid: back[3] === 255 && words[3] === 255, contrast: (a + 0.05) / (b + 0.05) };
}"""


def heard(page, text: str) -> bool:
    """The message is in what the browser gives a screen reader."""
    nodes = page.context.new_cdp_session(page).send("Accessibility.getFullAXTree")["nodes"]
    return any(not n["ignored"] and text in str(n.get("name", {}).get("value", "")) for n in nodes)


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("width", [390, 1440])
def test_a_message_over_a_window(browser: Browser, workspace, theme, width):
    context = browser.new_context(viewport={"width": width, "height": 844}, reduced_motion="reduce")
    try:
        context.add_init_script(f"localStorage.setItem('mizan.locale', 'en'); localStorage.setItem('mizan.theme', '{theme}')")
        page = context.new_page()
        assert erp_sign_in(page, workspace).ok
        for window in ("customer", "appearance"):
            page.goto(workspace_url(workspace["slug"], "/customers"))
            page.locator("main h1").wait_for(timeout=60_000)
            if window == "customer":
                page.get_by_role("button", name="New customer").first.click()
            else:
                page.get_by_role("button", name="User menu").click()
                page.get_by_role("menuitem", name="Appearance and themes").click()
            dialog = page.get_by_role("dialog")
            expect(dialog).to_be_visible()
            for kind in KINDS:
                text = f"A message of kind {kind}"
                page.evaluate(SHOW, [kind, text])
                message = page.locator("[role=status]", has_text=text)
                expect(message).to_be_visible()
                page.wait_for_timeout(300)
                drawn = message.evaluate(DRAWN)
                assert drawn["solid"] and drawn["contrast"] >= 4.5, (window, kind, drawn)
                assert heard(page, text), (window, kind)
                message.get_by_role("button", include_hidden=True).click()
                expect(message).to_have_count(0)
                expect(dialog).to_be_visible()
    finally:
        context.close()


# How far the window and the message were from their size and place, over the frames of opening and closing.
MOVED = """() => {
  window.moved = { dialog: 0, status: 0 };
  const look = () => {
    for (const role of ['dialog', 'status']) for (const e of document.querySelectorAll(`[role=${role}]`)) {
      const m = new DOMMatrix(getComputedStyle(e).transform);
      window.moved[role] = Math.max(window.moved[role], Math.abs(m.a - 1) * 100, Math.abs(m.f));
    }
    requestAnimationFrame(look);
  };
  look();
}"""


@pytest.mark.parametrize("asks", ["reduce", "no-preference"])
def test_nothing_moves_when_the_device_asks(browser: Browser, workspace, asks):
    context = browser.new_context(viewport={"width": 1440, "height": 844}, reduced_motion=asks)
    try:
        context.add_init_script("localStorage.setItem('mizan.locale', 'en')")
        page = context.new_page()
        assert erp_sign_in(page, workspace).ok
        page.goto(workspace_url(workspace["slug"], "/customers"))
        page.locator("main h1").wait_for(timeout=60_000)
        page.evaluate(MOVED)
        page.get_by_role("button", name="New customer").first.click()
        expect(page.get_by_role("dialog")).to_be_visible()
        page.evaluate(SHOW, ["info", "A message"])
        expect(page.locator("[role=status]", has_text="A message")).to_be_visible()
        page.wait_for_timeout(600)
        page.keyboard.press("Escape")
        expect(page.get_by_role("dialog")).to_have_count(0)
        moved = page.evaluate("window.moved")
        if asks == "reduce":
            assert moved == {"dialog": 0, "status": 0}
        else:
            assert moved["dialog"] > 0.5 and moved["status"] > 0.5, moved
    finally:
        context.close()
