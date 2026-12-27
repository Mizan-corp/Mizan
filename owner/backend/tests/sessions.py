"""The owner panel's session for the tests (E1-12): its cookie, and the CSRF token its writes carry."""
from httpx import AsyncClient, Response

from app.platform.auth import owner_session

COOKIE = owner_session.SESSION.cookie


def cookie_pair(r: Response) -> str:
    """The session cookie a response sets, as the browser sends it back. httpx keeps Secure cookies
    off plain http, so the tests send it by hand."""
    found = [v for k, v in r.headers.multi_items() if k == "set-cookie" and v.startswith(f"{COOKIE}=")]
    assert len(found) == 1, r.headers
    return found[0].split(";")[0]


async def open_session(c: AsyncClient, code: str) -> dict:
    """Trade a sign-in's exchange code for the session, as the panel does; the headers it then sends."""
    r = await c.post("/account/session", json={"code": code})
    assert r.status_code == 200, r.text
    return {"Cookie": cookie_pair(r), "X-CSRF-Token": r.json()["csrf_token"]}
