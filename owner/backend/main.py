"""Mizan owner API: the owner panel, where an owner manages their workspaces,
subscriptions and payments (Paymob)."""
from app.factory import create_app
from app.platform.auth import owner_session
from owner_api.routers import account, activity, billing, installations, layout, workspaces

app = create_app(
    title="Mizan Owner API",
    routers=[account.router, activity.catalogue, workspaces.router, activity.router, billing.router, installations.router, layout.router],
)

# Owners are signed in by this API's httpOnly cookie; the CSRF middleware checks its token on writes.
app.state.cookie_session = owner_session.SESSION
