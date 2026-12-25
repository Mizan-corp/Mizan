"""Mizan Admin API: the platform control plane (super-admins only)."""
from admin_api.routers import activity, activity_changes, billing, marketplace, overview, owners, system, team, website, workspaces
from app.core import keys
from app.platform.auth.routes import auth as auth
from app.factory import create_app

app = create_app(
    title="Mizan Admin API",
    routers=[
        auth.router,
        overview.router,
        workspaces.router,
        owners.router,
        billing.router,
        activity.router,
        activity_changes.router,
        marketplace.router,
        team.router,
        system.router,
        website.router,
    ],
)

# Sessions signed in here are the admin API's own: they open neither the ERP nor anything else, and
# an ERP session (even a platform staff member's) does not open the control plane.
app.state.session_key = keys.ADMIN_SESSION
