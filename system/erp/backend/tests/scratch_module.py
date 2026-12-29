"""The scratch module of ADR-022 D12: one of everything a module can give (D10), and what a copy of the
system makes of it. `test_self_contained.py` runs this file inside that copy, never in the checkout:

    python scratch_module.py write     make the module with the scaffold, and fill it
    python scratch_module.py use       install it, use it, and print {point: true, or why not}
    python scratch_module.py boot      start without it

A point answers true only when the module got it from files in its own folder.
"""
from __future__ import annotations

import asyncio
import json
import sys
import uuid

ID = "scratch_cards"
RECORD = "scratch_card"
PERMISSION = f"{ID}:view"

MANIFEST = {
    "icon": "Gift", "description": "Scratch cards", "dependencies": ["core"],
    "permissions": [{"id": PERMISSION, "name": "عرض البطاقات", "name_en": "View cards", "roles": ["manager", "cashier"],
                     "needs_branch": True}],
    "screens": [{"id": f"{ID}.list", "path": "/scratch-cards", "label": "البطاقات", "label_en": "Cards", "icon": "Gift",
                 "permission": PERMISSION, "group": {"id": "sales", "label": "المبيعات", "label_en": "Sales"}}],
    "widgets": [{"id": f"{ID}.today", "label": "بطاقات اليوم", "label_en": "Cards today", "permission": PERMISSION, "size": "s"}],
    "forms": {RECORD: {"label": "بطاقة", "label_en": "Card", "fields": [{"key": "title", "label": "العنوان", "label_en": "Title"}]}},
    "records": {RECORD: {"table": ID, "label": "البطاقات", "label_en": "Cards", "extra_fields": True, "stage_history": True}},
}
STAGES = [
    {"id": "new", "name": "جديدة", "name_en": "New", "kind": "open", "public": 1, "required": True},
    {"id": "used", "name": "مستخدمة", "name_en": "Used", "kind": "done", "public": 2, "required": True},
    {"id": "cancelled", "name": "ملغاة", "name_en": "Cancelled", "kind": "cancelled"},
]
SETTINGS = {
    "pages": [{"id": "scratch", "group": "selling", "order": 90, "icon": "Gift", "title": "البطاقات", "title_en": "Cards",
               "intro": "إعدادات البطاقات.", "intro_en": "The cards' settings.", "summary": ["prefix"]}],
    "sections": [{"page": "scratch", "id": "codes", "order": 10, "permission": "settings", "title": "الأكواد", "title_en": "Codes",
                  "settings": [{"key": "prefix", "type": "text", "default": "SC", "label": "بادئة الكود", "label_en": "Code prefix",
                                "help": "أول حروف الكود.", "help_en": "How a code starts.", "words": "كود بادئة code prefix",
                                "read_by": [f"core/backend/app/activities/general/modules/{ID}/router.py"]}]}],
}
MIGRATION = "20261228_01_cards"
FILES = {
    "models.py": '''"""Scratch cards: database models."""
import uuid

from sqlalchemy import String, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.platform.tenancy.context import TenantScoped


class ScratchCard(TenantScoped, Base):
    __tablename__ = "scratch_cards"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(64), nullable=False)
    stage: Mapped[str] = mapped_column(String(32), nullable=False, default="new", server_default=text("'new'"))
''',
    f"migrations/{MIGRATION}.sql": '''CREATE TABLE scratch_cards (
    id uuid PRIMARY KEY, tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    title varchar(64) NOT NULL, stage varchar(32) NOT NULL DEFAULT 'new');
ALTER TABLE scratch_cards ENABLE ROW LEVEL SECURITY;
ALTER TABLE scratch_cards FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON scratch_cards USING (
    current_setting('app.bypass', true) = 'on' OR tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
''',
    "router.py": '''"""Scratch cards: API routes."""
import uuid
from html import escape

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.scratch_cards.models import ScratchCard
from app.db.base import get_db
from app.dependencies import get_print_user, require_perm
from app.framework import stages
from app.framework.activation import get_active_modules, require_module


class Card(BaseModel):
    id: uuid.UUID
    title: str
    stage: str


work = APIRouter(dependencies=[Depends(require_module("scratch_cards"))])
documents = APIRouter()  # opened with a print token, which require_module's sign-in doesn't read


@work.get("/cards", response_model=list[Card])
async def cards(db: AsyncSession = Depends(get_db), _=Depends(require_perm("scratch_cards:view"))):
    return (await db.scalars(select(ScratchCard).order_by(ScratchCard.title))).all()


@work.post("/cards/{card_id}/use", response_model=Card)
async def use(card_id: uuid.UUID, db: AsyncSession = Depends(get_db), user=Depends(require_perm("scratch_cards:view"))):
    card = await db.get(ScratchCard, card_id)
    card.stage = (await stages.move(db, "scratch_card", card.id, card.stage, "used", user=user))["id"]
    await db.commit()
    return card


@documents.get("/cards/{card_id}/print", response_class=HTMLResponse)
async def printed(card_id: uuid.UUID, db: AsyncSession = Depends(get_db), _=Depends(get_print_user)):
    if "scratch_cards" not in await get_active_modules(db):
        raise HTTPException(403)
    return f"<p>{escape((await db.get(ScratchCard, card_id)).title)}</p>"


router = APIRouter(prefix="/scratch-cards", tags=["Scratch cards"])
router.include_router(work)
router.include_router(documents)
''',
    "listeners.py": '''"""Scratch cards: what it does when something happens elsewhere."""
heard = []


async def on_stage_moved(db, *, record, stage, **_):
    heard.append((record, stage["id"]))


LISTENERS = {"stage.moved": on_stage_moved}
''',
    "jobs.py": '''"""Scratch cards: scheduled jobs."""


async def expire(db):
    return {"message": "0", "items_processed": 0}


JOBS = {"scratch_cards.expire": {"title": "انتهاء البطاقات", "title_en": "Expire cards", "description": "",
                                 "cron": "0 3 * * *", "handler": expire}}
''',
    "seed.py": '''"""Scratch cards: sample data."""


async def seed(db, ctx):
    from app.activities.general.modules.scratch_cards.models import ScratchCard

    db.add(ScratchCard(tenant_id=ctx.tenant_id, title="sample"))
''',
    "site/sections/scratch_note/__init__.py": "",
    "site/sections/scratch_note/section.py": '''from app.platform.site.sections.common import label
from app.platform.site.sections.declare import SectionType, Variant
from app.platform.site.sections.kinds import Text

SECTION = SectionType(
    id="scratch-note", version=1, name=label("ملاحظة", "Note"), group="content",
    content={"title": Text(80, label=label("العنوان", "Title"))}, settings={},
    variants=[Variant("plain", name=label("بسيط", "Plain"), renders=("title",))],
)
''',
    "site/sections/scratch_note/plain.html": "<p>{{ c.title | tx }}</p>\n",
}

# Points the core doesn't offer yet, so there is nothing to ask: the file that will fill each. The change
# that builds one puts a real question in `use` in its place, and takes it off the list.
NOT_OFFERED = {
    "app page without routeTable.baseline.json": "ui/index.ts routes",
    "translations": "ui/i18n/en.json",
    "search and commands": "ui/index.ts search, actions",
    "notifications and waiting": "notices.py",
    "site data": "site/data.py",
    "public page": "site/public.py",
    "plan limits": "usage.py",
    "new workspace": "listeners.py on workspace.created",
    "ext records": "ext_records.py",
    "plan texts": "manifest sells",
}


def write() -> None:
    from app.framework import scaffold

    folder = scaffold.new_module("general", ID, "بطاقات تجريبية", name_en="Scratch cards")
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    variant = folder / "variants/standard/variant.json"
    files = {
        **FILES,
        "manifest.json": json.dumps({**manifest, **MANIFEST}, ensure_ascii=False),
        "settings.json": json.dumps(SETTINGS, ensure_ascii=False),
        "variants/standard/variant.json": json.dumps(
            {**json.loads(variant.read_text(encoding="utf-8")), "stages": {RECORD: STAGES}}, ensure_ascii=False),
    }
    for name, body in files.items():
        target = folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")


class Answers(dict):
    """Each question's answer: true, or why not. A question that breaks is a no, with its error."""

    def ask(self, point: str, question) -> None:
        try:
            self[point] = question() or "no"
        except Exception as err:  # noqa: BLE001
            self[point] = f"{type(err).__name__}: {str(err)[:300]}"


async def _workspace(db, modules: list[str]):
    """A workspace with a manager who holds the module's permission. (its id, the manager)"""
    from app.platform.auth.models.user import User
    from app.platform.permissions.access import set_access
    from app.platform.tenancy.context import bind_tenant
    from app.platform.tenancy.models import Tenant

    tid = uuid.uuid4()
    db.add(Tenant(id=tid, name="Scratch", slug=f"scratch-{tid.hex[:8]}", status="active", sector="retail", active_modules=modules))
    await db.flush()
    await bind_tenant(db, tid)
    user = User(id=uuid.uuid4(), tenant_id=tid, username=f"m_{tid.hex[:8]}", full_name="Manager", role="manager",
                password_hash="x", permissions=[PERMISSION, "settings"], is_active=True, is_manager=True)
    db.add(user)
    await db.flush()
    await set_access(db, user, "manager", [PERMISSION, "settings"])
    return tid, user


async def _in_the_app(answers: Answers) -> None:
    """The points that need the running app, its database and somebody signed in."""
    import httpx
    from sqlalchemy import delete, text

    import main
    from app.activities.general.modules.scratch_cards import listeners
    from app.activities.general.modules.scratch_cards.models import ScratchCard
    from app.db.base import AsyncSessionLocal
    from app.framework import demo
    from app.platform.auth.security import create_access_token
    from app.platform.tenancy.context import bind_tenant, current_tenant_id
    from app.platform.tenancy.models import Tenant

    made, card = [], uuid.uuid4()
    try:
        people = []
        for modules in (["core", ID], ["core"]):
            current_tenant_id.set(None)
            async with AsyncSessionLocal() as db:
                tid, user = await _workspace(db, modules)
                if ID in modules:
                    db.add(ScratchCard(id=card, tenant_id=tid, title="First <card>"))
                await db.commit()
                made.append(tid)
                people.append({"Authorization": "Bearer " + create_access_token({"sub": str(user.id), "tid": str(tid)})})
        current_tenant_id.set(None)
        on, off = people
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://scratch") as c:
            listed = await c.get("/scratch-cards/cards", headers=on)
            answers.ask("routes", lambda: listed.json()[0]["title"] == "First <card>")
            refused = await c.get("/scratch-cards/cards", headers=off)
            answers.ask("switched off with the module", lambda: refused.status_code in (403, 404))
            screens = (await c.get("/settings/screens", headers=on)).text
            answers.ask("menu", lambda: f"{ID}.list" in screens or "/scratch-cards" in screens)
            moved = await c.post(f"/scratch-cards/cards/{card}/use", headers=on)
            answers.ask("stage moves", lambda: moved.json()["stage"] == "used")
            answers.ask("events", lambda: listeners.heard == [(RECORD, "used")])
            token = (await c.post("/auth/print-token", headers=on)).json()["token"]
            printed = await c.get(f"/scratch-cards/cards/{card}/print", params={"token": token})
            answers.ask("printed document", lambda: "First &lt;card&gt;" in printed.text)
            settings = await c.get("/settings/pages", headers=on)
            answers.ask("settings page", lambda: settings.status_code == 200 and "scratch" in settings.text)

        async with AsyncSessionLocal() as db:
            await bind_tenant(db, made[0])
            owner = await db.scalar(text("SELECT id FROM users WHERE tenant_id = :t"), {"t": made[0]})
            await demo.seed_workspace(db, made[0], owner, "retail", "small")
            await db.flush()
            samples = await db.scalar(text("SELECT count(*) FROM scratch_cards WHERE title = 'sample'"))
            answers.ask("sample data", lambda: samples == 1)
            await db.rollback()
    finally:
        current_tenant_id.set(None)
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            await db.execute(delete(Tenant).where(Tenant.id.in_(made)))
            await db.commit()


async def use() -> dict:
    from sqlalchemy import text

    from app.db.base import Base, engine
    from app.models.registry import load_all_models

    answers = Answers({point: f"the core doesn't read {file}" for point, file in NOT_OFFERED.items()})
    load_all_models()  # before anything imports the module's router, as a migration or another API sees it
    answers.ask("model", lambda: ID in Base.metadata.tables)

    from app.db.migrate import apply_migrations
    from app.db.migrations import MIGRATIONS
    from app.framework import fields, screens, stages
    from app.framework.loader import module_dirs
    from app.platform.auth.services import branches
    from app.platform.automation_worker import runner
    from app.platform.permissions import roles
    from app.platform.site.assemble import PageRender, render_page
    from app.platform.site.sections import registry

    folder, mid = module_dirs()[ID], f"{ID}/{MIGRATION}.sql"
    answers.ask("migration", lambda: mid in [m for m, _ in MIGRATIONS])
    answers.ask("widget", lambda: f"{ID}.today" in screens.catalogue()[1])
    answers.ask("stage list", lambda: [s["id"] for s in stages.declared(RECORD, "retail")] == ["new", "used", "cancelled"])
    answers.ask("stage list's name", lambda: RECORD in stages.RECORD_LABELS)
    answers.ask("stage history", lambda: RECORD in stages.HISTORY_FROM)
    answers.ask("extra fields", lambda: RECORD in fields.RECORDS)
    answers.ask("roles' first grants", lambda: PERMISSION in roles.standard_permissions("manager"))
    answers.ask("permission that needs a branch", lambda: PERMISSION in branches.BRANCH_PERMISSIONS)
    answers.ask("job", lambda: f"{ID}.expire" in runner.JOB_REGISTRY)

    def section():
        types = registry()
        assert not [e for e in types.errors if "scratch" in e], types.errors
        doc = {"schema": 2, "kind": "page", "template": None, "sections": [
            {"id": "a1", "type": "scratch-note", "type_version": 1, "variant": "plain", "content": {"title": {"ar": "أهلا", "en": "Hi"}}, "settings": {}}]}
        site = {"schema": 2, "theme": {"id": "classic", "overrides": {}}, "identity": {"name": {"ar": "محل", "en": "Shop"}},
                "languages": {"list": ["ar", "en"], "default": "ar"}}
        page = PageRender(lang="en", languages=("ar", "en"), link_base="", path="/", contacts={})
        return "<p>Hi</p>" in render_page(doc, page, types=types.types, title={"ar": "ص", "en": "Page"}, site=site, home="/")
    answers.ask("site section", section)

    from app.framework import scaffold
    catalogue = scaffold.REPO / "docs/MODULE_CATALOG.md"
    answers.ask("no list of modules to regenerate", lambda: scaffold.catalog_markdown() == catalogue.read_text(encoding="utf-8"))

    # Its table, by the runner. Twice, because a release runs the whole list again.
    sql = (folder / f"migrations/{MIGRATION}.sql").read_text(encoding="utf-8")
    try:
        for _ in range(2):
            await apply_migrations(engine, migrations=[(mid, sql)], say=lambda _: None)
        await _in_the_app(answers)
    finally:
        async with engine.begin() as conn:
            await conn.execute(text("DROP TABLE IF EXISTS scratch_cards"))
            await conn.execute(text("DELETE FROM schema_migrations WHERE id = :m"), {"m": mid})
            await conn.execute(text("DELETE FROM record_stage_events WHERE record = :r"), {"r": RECORD})
        await engine.dispose()
    return answers


def boot() -> dict:
    import main
    from app.framework.loader import registry
    from app.models.registry import load_all_models

    load_all_models()
    return {"modules": len(registry.get_all_manifests()), "errors": registry.errors,
            "left": [r.path for r in main.app.routes if "scratch" in getattr(r, "path", "")]}


if __name__ == "__main__":
    step = sys.argv[1]
    done = write() if step == "write" else asyncio.run(use()) if step == "use" else boot()
    print("ANSWER " + json.dumps(done, ensure_ascii=False))
