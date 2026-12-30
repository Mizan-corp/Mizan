"""First install: build the database and create the licensed workspace.

    python -m app.onprem.setup --licence KEY --admin-password PASS [--admin-username NAME]
                               [--admin-name "Full name"] [--demo]

The installer runs this once, and every update runs it again (it only fills in what's
missing). The schema is built the same way as a fresh cloud database: the baseline
schema, the models' tables, the foundation SQL, then every migration, through the one
strict executor (app.db.migrate): a failing migration is rolled back and stops the run,
so an update fails and is rolled back instead of recording a step that did not apply. The
workspace is created with the id, name and modules the licence carries, so the
install and its cloud registration refer to the same workspace.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
import uuid

from sqlalchemy import func, select, text

from app.platform.licensing import keys as licensing
from app.catalog import canonical_activity, canonical_modules
from app.framework.activation import SECTOR_TO_PRESET, set_active_modules
from app.platform.auth.security import hash_password
from app.platform.tenancy.context import bind_tenant, install_tenancy_events
from app.db.base import AsyncSessionLocal, Base, engine
from app.core.config import settings
from app.db.migrate import MigrationError, UnknownState, apply_migrations, bootstrap, refuse_unknown_state, run_foundation
from app.models.registry import load_all_models
from app.onprem import state

logger = logging.getLogger("mizan.onprem.setup")


def step(what: str) -> None:
    """Where the setup is, for whoever ran it: an update follows it (mizan_server/update.py, _watch)."""
    print(f"step: {what}", flush=True)


class DataOfAnotherVersion(MigrationError):
    """UnknownState as the shop reads it. The updater shows the first 300 characters, and puts the old version back."""

    def __init__(self, found: UnknownState) -> None:
        self.migration = found.migration
        RuntimeError.__init__(self, "This shop's data was last changed by a version of Mizan that this one doesn't know. Nothing was "
                                    f"changed. Contact Mizan support, {settings.EMAIL_REPLY_TO}, and send them this: "
                                    f"{found.strange[-1][:60]} ({len(found.strange)})")


async def build_schema(workspace_id: uuid.UUID, workspace_name: str) -> list[str]:
    """Create or bring up to date the schema. Returns the migrations applied now."""
    load_all_models()
    async with engine.connect() as conn:  # first: nothing below may touch a database it doesn't know
        try:
            await refuse_unknown_state(conn)
        except UnknownState as e:
            raise DataOfAnotherVersion(e) from e
    step("tables")
    await bootstrap(engine)  # a new install: the baseline schema and the models' tables
    async with engine.begin() as conn:
        # An update: tables of models added since. Unlike production (app.factory.prepare_tables),
        # on-site databases were built from the models and about 170 model tables are created by no
        # migration, so an older install gets them here. Their row-level security comes from the
        # migrations below (v164, then each new table's own migration, which CI checks).
        await conn.run_sync(Base.metadata.create_all)
        await conn.execute(text("ALTER TYPE doc_type_enum ADD VALUE IF NOT EXISTS 'safe_deposit'"))
        # Our workspace first, so the foundation step doesn't add a default one.
        await conn.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        await conn.execute(
            text("INSERT INTO tenants (id, name) SELECT :id, :name WHERE NOT EXISTS (SELECT 1 FROM tenants)"),
            {"id": workspace_id, "name": workspace_name},
        )

    step("foundation")
    await run_foundation(engine)
    applied = await apply_migrations(engine, say=logger.info, starting=step)
    step("workspace")
    return applied


async def create_workspace(payload: dict, *, admin_username: str, admin_password: str, admin_name: str, demo: bool) -> dict:
    from app.platform.settings.models import StoreSetting
    from app.platform.tenancy.models import Tenant
    from app.platform.auth.models.user import User
    from app.framework.demo import seed_workspace

    ws = payload["workspace"]
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        tenant = await db.get(Tenant, uuid.UUID(ws["id"]))
        if tenant is None:
            raise SystemExit("The database already holds another workspace. Use an empty database.")
        await bind_tenant(db, tenant.id)
        admin = await db.scalar(select(User).where(User.tenant_id == tenant.id, User.role == "admin").limit(1))
        activity = canonical_activity(ws.get("sector") or "") or tenant.sector
        tenant.name = ws["name"]
        tenant.slug = ws.get("slug") or tenant.slug
        tenant.scale = ws.get("scale") or tenant.scale
        # Every update and every restored backup comes through here. What the shop has chosen since it was set up
        # stays, unless its activity was changed, which reaches it through the key.
        if admin is None or activity != tenant.sector:
            tenant.sector = tenant.business_type = activity
            tenant.size = None  # the new activity's own, below, if this is the first setup
            tenant.palette = ws.get("palette") or tenant.palette
            tenant.active_modules = canonical_modules(ws.get("modules") or []) or tenant.active_modules
        tenant.plan = payload.get("plan") or tenant.plan
        tenant.limits = payload.get("limits") or tenant.limits
        tenant.deployment_mode = payload["mode"]
        tenant.status = "active"
        tenant.trial_ends_at = None  # the licence decides, not a trial date
        await db.flush()

        created = False
        if admin is None:
            admin = User(id=uuid.uuid4(), tenant_id=tenant.id, username=admin_username, full_name=admin_name,
                         role="admin", is_manager=True, all_branches=True, password_hash=hash_password(admin_password))
            db.add(admin)
            await db.flush()
            from app.platform.permissions.access import set_access

            await set_access(db, admin, "admin")
            created = True
            from app.platform.site.simple_flag import OPT_IN_KEY, opt_in_new_workspace

            if not await db.scalar(select(StoreSetting.id).where(StoreSetting.tenant_id == tenant.id,
                                                                StoreSetting.key == OPT_IN_KEY)):
                opt_in_new_workspace(db, tenant.id)
            from app.activities.general.modules.inventory.services.warehouses import ensure_main_branch

            await ensure_main_branch(db)
            from app.framework import sizes

            await sizes.start(db, tenant, ws.get("size"))
            if demo:
                await seed_workspace(db, tenant.id, admin.id, tenant.sector, tenant.scale, tenant.active_modules,
                                     max_branches=(tenant.limits or {}).get("max_branches"))
        from app.activities.general.modules.finance.services.safes import ensure_default_safe

        await ensure_default_safe(db, tenant.id)  # expenses and receipts need a safe from the first day
        await set_active_modules(db, tenant.active_modules, preset_id=SECTOR_TO_PRESET.get(tenant.sector))
        existing = {s.key: s for s in (await db.scalars(select(StoreSetting).where(StoreSetting.tenant_id == tenant.id))).all()}
        for key, value in (("store_name", tenant.name), ("currency", "EGP")):
            if key not in existing:
                db.add(StoreSetting(tenant_id=tenant.id, key=key, value=value))
            elif existing[key].value == json.dumps(value, ensure_ascii=False):
                existing[key].value = value  # earlier versions saved it in quotes, which every screen and invoice showed
        users = await db.scalar(select(func.count()).select_from(User).where(User.tenant_id == tenant.id))
        await db.commit()
        return {"workspace_id": str(tenant.id), "slug": tenant.slug, "admin": admin.username,
                "admin_created": created, "users": users}


async def run(key: str, *, admin_username: str | None, admin_password: str, admin_name: str | None, demo: bool) -> dict:
    payload = licensing.verify(key)
    install_tenancy_events()  # stamps tenant_id on new rows, as in the running app
    state.save_licence_key(key)
    install_id = state.installation_id()
    owner = payload.get("owner") or {}
    applied = await build_schema(uuid.UUID(payload["workspace"]["id"]), payload["workspace"]["name"])
    result = await create_workspace(
        payload,
        admin_username=admin_username or owner.get("login") or "admin",
        admin_password=admin_password,
        admin_name=admin_name or owner.get("full_name") or "مدير النظام",
        demo=demo,
    )
    await engine.dispose()
    return {**result, "installation_id": str(install_id), "mode": payload["mode"],
            "valid_until": payload["valid_until"], "migrations_applied": len(applied)}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m app.onprem.setup", description=__doc__.splitlines()[0])
    p.add_argument("--licence", required=True, help="the licence key from the owner panel")
    p.add_argument("--admin-password", required=True)
    p.add_argument("--admin-username", help="defaults to the owner's username")
    p.add_argument("--admin-name", help="defaults to the owner's name")
    p.add_argument("--demo", action="store_true", help="fill with sample data for the workspace's business type")
    args = p.parse_args(argv)
    if len(args.admin_password) < 8:
        p.error("the admin password must be at least 8 characters")
    try:
        result = asyncio.run(run(args.licence, admin_username=args.admin_username, admin_password=args.admin_password,
                                 admin_name=args.admin_name, demo=args.demo))
    except licensing.LicenceError as e:
        print(json.dumps({"ok": False, "error": str(e), "why": "licence"}), file=sys.stderr)
        return 2
    except MigrationError as e:
        print(json.dumps({"ok": False, "error": str(e), "why": "database"}, ensure_ascii=False))
        return 1
    print(json.dumps({"ok": True, **result}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
