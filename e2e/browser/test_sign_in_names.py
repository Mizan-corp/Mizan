"""The sign-in page's names («اختار اسمك»): a new device asks for the username; after that a person presses
their name and types only the password. The names are this browser's own, and another browser shows none."""
from conftest import erp_sign_in, submit_sign_in, workspace_url
from playwright.sync_api import Browser, Page, expect


def test_a_person_comes_back_by_their_name(page: Page, browser: Browser, workspace):
    address = workspace_url(workspace["slug"], "/login")
    page.goto(address)
    expect(page.get_by_label("اسم المستخدم")).to_be_focused()
    assert erp_sign_in(page, workspace).ok

    # Signed out: the session goes, the name stays.
    page.evaluate("localStorage.removeItem('mizan.session')")
    page.context.clear_cookies()
    page.goto(address)
    page.get_by_role("button", name="مالك اختبار").click()
    password = page.get_by_label("كلمة السر", exact=True)
    expect(password).to_be_focused()

    password.fill("wrong-password")
    refused = submit_sign_in(page, lambda: password.press("Enter"))
    assert refused.status == 401
    expect(page.get_by_role("alert")).to_have_text("كلمة السر غلط. جرّب تاني.")

    def again() -> None:
        password.fill(workspace["password"])
        password.press("Enter")

    assert submit_sign_in(page, again).ok
    page.wait_for_url(lambda url: "/login" not in url)

    other = browser.new_context(locale="ar-EG")
    try:
        elsewhere = other.new_page()
        elsewhere.goto(address)
        expect(elsewhere.get_by_label("اسم المستخدم")).to_be_visible()
        expect(elsewhere.get_by_text("مالك اختبار")).to_have_count(0)
    finally:
        other.close()
