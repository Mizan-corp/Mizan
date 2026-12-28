"""Mizan Admin API: the platform control plane (super-admins only)."""
from admin_api.routers import (activity, activity_changes, billing, layouts, marketplace, overview, owners, payments, session, system,
                               team, website, workspaces)
from app.core import keys
from app.factory import create_app
from app.platform.auth import admin_session

app = create_app(
    title="Mizan Admin API",
    routers=[
        session.router,
        overview.router,
        workspaces.router,
        owners.router,
        payments.router,
        billing.router,
        activity.router,
        activity_changes.router,
        marketplace.router,
        layouts.router,
        team.router,
        system.router,
        website.router,
    ],
)

# Sessions signed in here are the admin API's own (the httpOnly cookie of admin_api/routers/session.py,
# signed with keys.ADMIN_SESSION): they open neither the ERP nor anything else, and an ERP session
# (even a platform staff member's) does not open the control plane.
app.state.session_key = keys.ADMIN_SESSION
app.state.cookie_session = admin_session.SESSION  # its CSRF token is checked on every write (app/middleware.py)
