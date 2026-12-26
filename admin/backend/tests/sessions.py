"""The admin panel's session for the tests (E1-12): its cookie, and the CSRF token its writes carry."""
from app.platform.auth import admin_session


def admin_session_headers(user) -> dict:
    token = admin_session.issue(user)
    return {"Cookie": f"{admin_session.COOKIE}={token}",
            "X-CSRF-Token": admin_session.csrf_token(admin_session.payload_of(token))}
