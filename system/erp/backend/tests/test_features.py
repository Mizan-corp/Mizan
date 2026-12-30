"""Features and variations of a module (ADR-024 D2 to D6): what a manifest may declare, what is on in a shop,
and what "off" closes. The tests give `hr` and `inventory` some of their own, over what they really declare.
"""
import json
import os
import subprocess
import uuid
from pathlib import Path

import pytest
from fastapi import Depends, HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app.db.base import AsyncSessionLocal
from app.factory import create_app
from app.framework import activation, events, features, loader, screens, settings
from app.framework.features import Choices, WorkspaceChoice, must_have, of_feature, of_workspace, require_feature
from app.platform.tenancy.context import current_tenant_id
from main import app
from tests.test_access_english import _member
from tests.test_reporting import _auth, _scenario, _sql

needs_db = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")

SHOP, NASR, MAADI, MONA, ALI = (uuid.uuid4() for _ in range(5))
WORDS = {"name": "تجربة", "name_en": "Trial", "opens": "بيفتح كذا", "opens_en": "Opens this"}
FEATURE = {**WORDS, "default": "on", "open_work": False, "stays": False}
HR = {"features": [
    {**FEATURE, "id": "attendance", "name": "الحضور والشيفتات", "name_en": "Attendance"},
    {**FEATURE, "id": "bonus", "default": "off"},
    {**FEATURE, "id": "shares", "needs": ["finance", "hr.attendance"]},
    {**FEATURE, "id": "rota", "per": "branch", "default": "off", "needs": ["hr.attendance"], "name": "جدول الورديات"}],
    "variations": [{"id": "sheet", "name": "الكشف", "name_en": "Sheet", "for": "person", "default": "daily", "otherwise": "plain"},
                   {"id": "slip", "name": "القسيمة", "name_en": "Slip", "for": "device", "default": "short"}]}
OPTIONS = {"hr/options/sheet/daily": {"needs": ["hr.attendance"]}, "hr/options/sheet/plain": {}, "hr/options/sheet/monthly": {},
           "hr/options/slip/short": {}, "hr/options/slip/long": {}, "inventory/options/hr.sheet/count": {"needs": ["finance"]}}


@pytest.fixture
def declare(monkeypatch, tmp_path):
    """Gives modules features, variations and options, over the real manifests."""
    def give(manifests: dict[str, dict], options: dict[str, dict]) -> None:
        real = loader.manifest_index()
        index = {**real, **{mid: {**real.get(mid, {"id": mid}), **m, "_dir": str(tmp_path / mid)} for mid, m in manifests.items()}}
        for folder, option in options.items():
            index[folder.split("/")[0]] = {**index[folder.split("/")[0]], "_dir": str(tmp_path / folder.split("/")[0])}
            (tmp_path / folder).mkdir(parents=True)
            (tmp_path / folder / "option.json").write_text(json.dumps({"name": "اختيار", "name_en": "Option", **option}), encoding="utf-8")
        monkeypatch.setattr(features, "manifest_index", lambda: index)
        features.declared.cache_clear()
    yield give
    features.declared.cache_clear()


def _shop(*rows, modules=("core", "hr", "finance", "inventory")) -> Choices:
    return Choices(SHOP, frozenset(modules), {(name, place): value for name, place, value in rows})


# ── What is declared ────────────────────────────────────────────────────────────────────────────

def test_what_this_version_declares_follows_the_rules():
    assert not (wrong := features.problems()), "\n".join(wrong)


def test_a_well_made_declaration_has_no_problems(declare):
    declare({"hr": HR}, OPTIONS)
    assert features.problems() == []


@pytest.mark.parametrize("change, says", [
    ({"id": "Attendance"}, "the id must be"),
    ({"name_en": " "}, "'name_en' is missing"),
    ({"opens": None}, "'opens' is missing"),
    ({"default": True}, "'default' is"),
    ({"why_on": " "}, "'why_on' says why"),
    ({"why_on": "مفيش محل شغال بيه", "default": "off"}, "'why_on' says why"),
    ({"per": "device"}, "'per' is company or branch"),
    ({"open_work": None}, "'open_work' says whether"),
    ({"stays": None}, "'stays' is missing: what can still be read"),
    ({"stays": "الكشوف القديمة"}, "'stays_en' is missing"),
    ({"need": ["finance"]}, "unknown key 'need'"),
    ({"needs": ["hr.nothing"]}, "needs 'hr.nothing', which nothing declares"),
    ({"needs": ["nothing"]}, "needs 'nothing', which nothing declares"),
    ({"needs": ["hr.rota"]}, "needs 'hr.rota', which is per branch"),
    ({"needs": ["hr.shares"]}, "needs itself, through what it needs"),
    ({"id": "bonus"}, "the id is used twice"),
    ({"id": "old"}, "the id is used twice, or was retired"),
])
def test_a_feature_is_refused(declare, change, says):
    first, *rest = HR["features"]
    declare({"hr": {**HR, "features": [{**first, **change}, *rest], "retired": ["old"]}}, OPTIONS)
    assert any(says in p for p in features.problems()), features.problems()


@pytest.mark.parametrize("change, options, says", [
    ({"for": "shop"}, {}, "'for' is one of"),
    ({"default": "weekly"}, {}, "its 'default' isn't one of its options"),
    ({"otherwise": None}, {}, "its default needs something, so 'otherwise' names"),
    ({"otherwise": "daily"}, {}, "'otherwise' can't need anything"),
    ({}, {"inventory/options/hr.sheet/plain": {}}, "hr.sheet/plain: two modules give it"),
    ({}, {"inventory/options/hr.report/plain": {}}, "hr.report/plain: no manifest declares the variation (in inventory)"),
    ({}, {"hr/options/sheet/weekly": {"needs": ["hr.rota"]}}, "needs 'hr.rota', which is per branch"),
    ({}, {"hr/options/sheet/weekly": {"suggests": ["hr.nothing"]}}, "suggests 'hr.nothing'"),
    ({}, {"hr/options/sheet/weekly": {"name_en": ""}}, "'name_en' is missing"),
])
def test_a_variation_is_refused(declare, change, options, says):
    first, *rest = HR["variations"]
    declare({"hr": {**HR, "variations": [{k: v for k, v in {**first, **change}.items() if v is not None}, *rest]}}, {**OPTIONS, **options})
    assert any(says in p for p in features.problems()), features.problems()


async def _listener(db, **_ctx):
    return None


@pytest.mark.parametrize("event, feature, says", [
    ("sale.confirmed", "attendance", None),
    ("sale.confirmed", "nothing", "which its manifest doesn't declare"),
    ("sale.cancelled", "attendance", "undoes something"),
    ("import.undoing", "attendance", "undoes something"),
])
def test_a_listener_that_undoes_is_never_part_of_a_feature(declare, monkeypatch, event, feature, says):
    declare({"hr": HR}, OPTIONS)
    monkeypatch.setattr(events, "_listeners", lambda: {event: [("hr", of_feature(feature, _listener)), ("finance", _listener)]})
    assert [says in p for p in features.problems()] == ([True] if says else [])


def test_a_listener_keeps_its_other_marks():
    async def listener(db, **_ctx):
        return None
    listener.needed = ("why", "why_en")
    part = of_feature("points", listener)
    assert part.feature == "points" and part.needed == ("why", "why_en") and not hasattr(listener, "feature")


# ── Ids that are merged stay ────────────────────────────────────────────────────────────────────

def at_base(pattern: str, name: str) -> list[dict]:
    """Every `name` file that holds the pattern, at the commit the change started from, as `test_structure.py` finds it."""
    here = Path(loader.APP_DIR)

    def git(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["git", *args], cwd=here, capture_output=True, text=True, encoding="utf-8")

    base = os.environ.get("STRUCTURE_BASE", "")
    if not base.strip("0"):
        base = git("merge-base", "HEAD", "origin/master").stdout.strip() or "master"
    if git("cat-file", "-e", f"{base}^{{commit}}").returncode:
        fetched = git("fetch", "--no-tags", "--depth=1", "origin", base)
        assert fetched.returncode == 0, fetched.stderr
        base = git("rev-parse", "FETCH_HEAD").stdout.strip()
    named = git("grep", "-lE", pattern, base, "--", ".")
    assert named.returncode in (0, 1), named.stderr
    return [json.loads(git("show", f"{base}:./{line.split(':', 1)[1]}").stdout) for line in named.stdout.splitlines() if line.endswith(f"/{name}")]


def test_what_is_merged_keeps_its_id_and_its_default():
    before = {m["id"]: m for m in at_base('"(features|variations|retired)": *\\[', "manifest.json")}
    assert not (broken := features.broken_since(before, loader.manifest_index())), "\n".join(broken)


@pytest.mark.parametrize("now, says", [
    ({"hr": HR}, []),
    ({}, []),  # the module is gone, and its own went with it
    ({"hr": {**HR, "features": HR["features"][1:]}}, ["hr.attendance: removed; add its id to the manifest's 'retired'"]),
    ({"hr": {**HR, "features": HR["features"][1:], "retired": ["attendance"]}}, []),
    ({"hr": {**HR, "features": [{**HR["features"][0], "default": "off"}, *HR["features"][1:]]}}, ["hr.attendance: its default changed"]),
    ({"hr": {**HR, "variations": HR["variations"][:1]}}, ["hr.slip: removed"]),
])
def test_what_a_change_may_not_do(now, says):
    broken = features.broken_since({"hr": HR}, now)
    assert len(broken) == len(says) and all(b.startswith(s) for b, s in zip(broken, says, strict=True)), broken
    assert features.broken_since({"hr": {"retired": ["old"]}}, {"hr": {}}) == ["hr.old: it was retired, and leaves that list"]


# ── What is on ──────────────────────────────────────────────────────────────────────────────────

def test_no_row_means_what_the_manifest_says(declare):
    declare({"hr": HR}, OPTIONS)
    on = _shop()
    assert on.has("hr.attendance") and on.has("hr.shares") and not on.has("hr.bonus")
    assert _shop(("hr.bonus", SHOP, "on")).has("hr.bonus")


def test_a_feature_stops_with_what_it_needs_and_comes_back_as_it_was(declare):
    declare({"hr": HR}, OPTIONS)
    picked = ("hr.shares", SHOP, "on")
    assert not _shop(picked, ("hr.attendance", SHOP, "off")).has("hr.shares")
    assert not _shop(picked, modules=("core", "hr")).has("hr.shares")  # finance is off
    assert not _shop(picked, modules=("core", "finance")).has("hr.shares")
    assert _shop(picked).has("hr.shares")


def test_a_branch_s_row_goes_before_the_company_s(declare):
    declare({"hr": HR}, OPTIONS)
    on = _shop(("hr.rota", SHOP, "on"), ("hr.rota", MAADI, "off"))
    assert on.has("hr.rota", NASR) and not on.has("hr.rota", MAADI) and on.has("hr.rota", None)
    assert on.anywhere("hr.rota") and not on.anywhere("hr.rota", [MAADI]) and on.anywhere("hr.rota", [MAADI, NASR])
    only = _shop(("hr.rota", NASR, "on"))
    assert only.has("hr.rota", NASR) and not only.has("hr.rota", MAADI) and only.anywhere("hr.rota") and not only.anywhere("hr.rota", [])
    assert not _shop(("hr.rota", NASR, "on"), ("hr.attendance", SHOP, "off")).anywhere("hr.rota")
    with pytest.raises(TypeError, match="pass the record's branch"):
        on.has("hr.rota")
    with pytest.raises(LookupError):
        on.has("hr.nothing")


def test_the_option_in_use(declare):
    declare({"hr": HR}, OPTIONS)
    on = _shop(("hr.sheet", SHOP, "monthly"), ("hr.sheet", MONA, "count"), ("hr.slip", SHOP, "long"))
    assert on.option("hr.sheet", MONA) == "count" and on.option("hr.sheet", ALI) == "monthly" and on.option("hr.sheet", None) == "monthly"
    assert on.option("hr.slip") == "long"  # the server knows no devices: the company's
    with pytest.raises(TypeError, match="picked per person"):
        on.option("hr.sheet")


@pytest.mark.parametrize("rows, modules, used", [
    ([], ("hr", "finance", "inventory"), "daily"),
    ([("hr.sheet", MONA, "count")], ("hr", "finance"), "daily"),  # the module that gives it is off
    ([("hr.sheet", MONA, "count")], ("hr", "inventory"), "daily"),  # what it needs is off
    ([("hr.sheet", MONA, "gone")], ("hr", "finance", "inventory"), "daily"),  # not in this version
    ([("hr.sheet", MONA, "daily"), ("hr.attendance", SHOP, "off")], ("hr", "finance", "inventory"), "plain"),
])
def test_an_option_that_can_t_be_used(declare, rows, modules, used):
    declare({"hr": HR}, OPTIONS)
    assert _shop(*rows, modules=modules).option("hr.sheet", MONA) == used


# ── In a workspace ──────────────────────────────────────────────────────────────────────────────

PARTS = {"screens": [{"id": "hr.days", "path": "/hr/days", "label": "الحضور", "label_en": "Attendance", "feature": "attendance"},
                     {"id": "hr.rota", "path": "/hr/rota", "label": "الورديات", "label_en": "Rota", "feature": "rota"},
                     {"id": "hr.people", "path": "/hr/people", "label": "الناس", "label_en": "People"}],
         "widgets": [{"id": "hr.late", "label": "المتأخرين", "label_en": "Late today", "size": "s", "feature": "attendance"}],
         "permissions": [{"id": "hr.days", "name": "الحضور", "name_en": "Attendance", "feature": "attendance"},
                         {"id": "payroll", "name": "الرواتب", "name_en": "Payroll"}]}


@pytest.mark.parametrize("kind", ["screens", "widgets", "permissions"])
def test_what_points_to_a_feature_names_one_of_its_own_module(declare, kind):
    first, *rest = PARTS[kind]
    declare({"hr": {**HR, **PARTS}}, OPTIONS)
    assert features.problems() == []
    declare({"hr": {**HR, **PARTS, kind: [{**first, "feature": "nothing"}, *rest]}}, {})
    assert f"hr: {first['id']} is part of 'nothing', which its manifest doesn't declare" in features.problems()


def test_a_settings_section_that_is_part_of_a_feature(monkeypatch, tmp_path):
    section = {"page": "staff", "id": "late", "order": 1, "permission": "settings", "title": "التأخير", "title_en": "Lateness",
               "settings": [{"key": "grace", "type": "number", "default": 5}]}
    declared = {"pages": [{"id": "staff", "group": "people", "order": 1, "title": "الناس", "title_en": "People"}],
                "sections": [{**section, "feature": "attendance"}, {**section, "id": "pay", "settings": [{"key": "day", "type": "number", "default": 1}]}]}
    monkeypatch.setattr(settings, "owners", lambda: (settings.Owner("hr", tmp_path, True, False, declared),))

    def seen(*active) -> list[dict]:
        return settings.layout(list(active), frozenset(["settings"]))["sections"]
    assert [s["id"] for s in seen("hr", "hr.attendance")] == ["late", "pay"] and "feature" not in seen("hr", "hr.attendance")[0]
    assert [s["id"] for s in seen("hr")] == ["pay"]


@pytest.fixture
async def shop(declare):
    from app.db.base import engine

    await engine.dispose()
    declare({"hr": HR}, OPTIONS)
    env = await _scenario()
    await _sql(env, "UPDATE tenants SET active_modules = active_modules || '[\"hr\"]' WHERE id = :t", t=env["tenant_id"])
    yield env
    await engine.dispose()
    current_tenant_id.set(None)


async def _pick(env: dict, name: str, value: str, place=None) -> None:
    async with AsyncSessionLocal() as db:
        await db.merge(WorkspaceChoice(tenant_id=env["tenant_id"], name=name, place_id=place or env["tenant_id"], value=value))
        await db.commit()


@needs_db
async def test_a_shop_starts_with_no_row_and_another_s_is_not_read(shop):
    other = (await _scenario())["tenant_id"]
    current_tenant_id.set(shop["tenant_id"])
    await _pick(shop, "hr.bonus", "on")
    async with AsyncSessionLocal() as db:
        assert (await of_workspace(db)).has("hr.bonus")
        current_tenant_id.set(other)
        assert not (await of_workspace(db)).has("hr.bonus")
        assert await db.scalar(select(func.count()).select_from(WorkspaceChoice)) == 0
        current_tenant_id.set(None)
        assert (await of_workspace(db)).has("hr.attendance")  # no workspace: the default modules, as before


@needs_db
async def test_it_is_read_once_a_transaction_and_a_change_is_seen_in_the_next(shop, monkeypatch):
    reads = []
    real = activation.get_active_modules

    async def counted(db):
        reads.append(1)
        return await real(db)
    monkeypatch.setattr(activation, "get_active_modules", counted)
    async with AsyncSessionLocal() as db:
        assert not (await of_workspace(db)).has("hr.bonus")
        await _pick(shop, "hr.bonus", "on")
        assert (await of_workspace(db)) is (await of_workspace(db)) and len(reads) == 1
        await db.commit()
        assert (await of_workspace(db)).has("hr.bonus") and len(reads) == 2


@needs_db
async def test_a_route_of_a_feature_that_is_off_says_so(shop):
    api = create_app(title="Trial", routers=[])

    @api.get("/hr/attendance", dependencies=[Depends(require_feature("hr.attendance"))])
    @api.get("/hr/rota", dependencies=[Depends(require_feature("hr.rota"))])
    async def answer():
        return {"ok": True}

    async def ask(path: str, who: str):
        async with AsyncClient(transport=ASGITransport(app=api), base_url="http://test") as c:
            return await c.get(path, headers=_auth(shop["users"][who], shop["tenant_id"]))

    assert (await ask("/hr/attendance", "manager")).json() == {"ok": True}
    await _pick(shop, "hr.attendance", "off")
    refused = await ask("/hr/attendance", "manager")
    assert refused.status_code == 404
    assert refused.json() == {"detail": "«الحضور والشيفتات» مقفولة عندك دلوقتي.", "detail_en": "“Attendance” is turned off at the moment.",
                              "code": "feature_off", "feature": "hr.attendance"}

    await _pick(shop, "hr.attendance", "on")
    await _pick(shop, "hr.rota", "on", place=shop["warehouse2_id"])  # the cashier works in the other branch
    assert (await ask("/hr/rota", "manager")).status_code == 200
    assert (await ask("/hr/rota", "cashier")).status_code == 404
    async with AsyncSessionLocal() as db:
        await must_have(db, "hr.rota", shop["warehouse2_id"])
        with pytest.raises(features.FeatureOff, match="«جدول الورديات» مقفولة في فرع وسط البلد دلوقتي"):
            await must_have(db, "hr.rota", shop["warehouse_id"])


@needs_db
async def test_a_listener_of_a_feature_that_is_off_does_not_run(shop, monkeypatch):
    ran = []

    def hears(name):
        async def listener(db, **_ctx):
            ran.append(name)
        return listener
    monkeypatch.setattr(events, "_listeners", lambda: {"sale.confirmed": [
        ("inventory", hears("stock")), ("inventory", of_feature("points", hears("points")))]})
    real = features.manifest_index()
    monkeypatch.setattr(features, "manifest_index", lambda: {**real, "inventory": {**real["inventory"], "features": [{**FEATURE, "id": "points"}]}})
    features.declared.cache_clear()

    async def happen() -> list[str]:
        ran.clear()
        async with AsyncSessionLocal() as db:
            await events.notify("sale.confirmed", db)
        return list(ran)
    assert await happen() == ["stock", "points"]
    await _pick(shop, "inventory.points", "off")
    assert await happen() == ["stock"]

    # A change that is wrong without a listener's part is refused while that is off, before anything runs.
    why = ("بيعمل الفاتورة", "it makes the invoice")
    monkeypatch.setattr(events, "_listeners", lambda: {"sale.confirmed": [
        ("inventory", hears("stock")), ("inventory", of_feature("points", events.needed(*why)(hears("points"))))]})
    with pytest.raises(features.FeatureOff):
        await happen()
    assert ran == []
    monkeypatch.setattr(events, "_listeners", lambda: {"sale.confirmed": [
        ("inventory", hears("stock")), ("restaurant", events.needed(*why)(hears("kitchen")))]})
    with pytest.raises(events.ModuleOff, match="بيعمل الفاتورة"):
        await happen()
    assert ran == []


@needs_db
async def test_what_is_part_of_a_feature_goes_with_it(shop, declare, monkeypatch):
    """The menu, the first page, the role editor, and the list the app's own buttons ask."""
    from app.platform.permissions import access

    declare({"hr": {**HR, **PARTS}}, {})
    _, owner = await _member(shop["tenant_id"], "admin", "صاحب المحل")
    index = features.manifest_index()
    real = screens.catalogue()
    mine = [{s["id"]: {**s, "module": "hr"} for s in PARTS[kind]} for kind in ("screens", "widgets")]
    monkeypatch.setattr(screens, "catalogue", lambda: ({**real[0], **mine[0]}, {**real[1], **mine[1]}))
    monkeypatch.setattr(access, "declared_permissions", lambda: [{**p, "module": m} for m in ("hr", "users") for p in index.get(m, {}).get("permissions", [])])

    async def seen(who: str) -> tuple[set[str], dict]:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            answer = (await c.get("/settings/screens", headers=_auth(shop["users"][who], shop["tenant_id"]))).json()
        return {s["id"] for s in answer["screens"] if s["id"] in mine[0]}, answer["features"]

    async def grantable() -> dict[str, bool]:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            answer = await c.get("/authz/access/permissions", headers=owner)
        return {p["id"]: p["installed"] for p in answer.json() if p["id"] in ("hr.days", "payroll")}

    assert await seen("manager") == ({"hr.days", "hr.people"}, {"hr.attendance": True, "hr.shares": True})
    assert await grantable() == {"hr.days": True, "payroll": True}

    await _pick(shop, "hr.rota", "on", place=shop["warehouse2_id"])
    assert await seen("manager") == ({"hr.days", "hr.people", "hr.rota"}, {"hr.attendance": True, "hr.shares": True, "hr.rota": [str(shop["warehouse2_id"])]})
    assert await seen("cashier") == ({"hr.days", "hr.people"}, {"hr.attendance": True, "hr.shares": True})  # not their branch

    await _pick(shop, "hr.attendance", "off")
    assert await seen("manager") == ({"hr.people"}, {})
    assert await grantable() == {"hr.days": False, "payroll": True}


# ── Turning one on or off ─────────────────────────────────────────────────────

@needs_db
async def test_turning_one_writes_only_another_answer_and_tells_its_module(shop, monkeypatch):
    from app.platform.auth.models.user import User

    heard = []

    async def hears(db, *, name, on, was, place, user):
        heard.append((name, on, was, place, (await of_workspace(db)).answered(name, place)))  # already the new answer
    monkeypatch.setattr(events, "_listeners", lambda: {"feature.turned": [("hr", hears)]})

    async def turn(name: str, on: bool, place=None) -> bool:
        async with AsyncSessionLocal() as db:
            changed = await features.turn(db, name, on, await db.get(User, shop["users"]["manager"]), place)
            await db.commit()
            return changed

    async def rows() -> dict:
        async with AsyncSessionLocal() as db:
            return {(r.name, r.place_id): (r.value, r.changed_at) for r in (await db.execute(select(WorkspaceChoice))).scalars()}

    # Saying "on" for the first time is an answer, though it was on by default.
    assert await turn("hr.attendance", True) and heard == [("hr.attendance", True, None, None, True)]
    first = await rows()
    assert [k for k in first] == [("hr.attendance", shop["tenant_id"])]
    assert not await turn("hr.attendance", True) and len(heard) == 1 and await rows() == first
    assert await turn("hr.attendance", False) and heard[-1] == ("hr.attendance", False, True, None, False)
    assert (await rows())["hr.attendance", shop["tenant_id"]][1] > first["hr.attendance", shop["tenant_id"]][1]

    # A branch's own answer, of a branch of this shop; and none for what is the company's.
    assert await turn("hr.rota", True, shop["warehouse2_id"]) and heard[-1][3:] == (shop["warehouse2_id"], True)
    with pytest.raises(HTTPException) as gone:
        await turn("hr.rota", True, uuid.uuid4())
    assert gone.value.status_code == 404
    with pytest.raises(TypeError):
        await turn("hr.attendance", True, shop["warehouse2_id"])
    with pytest.raises(LookupError):
        await turn("hr.nothing", True)
    await _sql(shop, "UPDATE tenants SET active_modules = active_modules - 'hr' WHERE id = :t", t=shop["tenant_id"])
    with pytest.raises(events.ModuleOff):
        await turn("hr.attendance", True)


@needs_db
async def test_one_with_work_unfinished_isnt_turned_off(shop, declare, monkeypatch):
    from app.platform.auth.models.user import User

    monkeypatch.setattr(events, "_listeners", lambda: {})
    features.declared.cache_clear()
    real = features.manifest_index()
    monkeypatch.setattr(features, "manifest_index", lambda: {**real, "hr": {**real["hr"], "features": [{**FEATURE, "id": "leave", "open_work": True}]}})
    left = [{"text": "طلبين إجازة مستنيين رد", "text_en": "2 leave requests waiting"}]

    async def left_by(db, name, place=None):
        return left
    monkeypatch.setattr(features, "left_by", left_by)
    async with AsyncSessionLocal() as db:
        user = await db.get(User, shop["users"]["manager"])
        with pytest.raises(HTTPException) as kept:
            await features.turn(db, "hr.leave", False, user)
        assert kept.value.status_code == 409 and left[0]["text"] in kept.value.detail and left[0]["text_en"] in kept.value.en
        assert await features.turn(db, "hr.leave", True, user)
        left.clear()
        assert await features.turn(db, "hr.leave", False, user)


async def test_one_that_can_leave_work_unfinished_isnt_turned_off_until_its_module_says_what(declare):
    declare({"hr": {"features": [{**FEATURE, "id": "leave", "open_work": True}]}}, {})
    with pytest.raises(NotImplementedError, match="hr.leave can leave work unfinished"):
        await features.left_by(None, "hr.leave")


def test_a_listener_of_the_turning_itself_is_never_part_of_a_feature(declare, monkeypatch):
    declare({"hr": HR}, OPTIONS)
    monkeypatch.setattr(events, "_listeners", lambda: {"feature.turned": [("hr", of_feature("attendance", lambda db: None))]})
    assert any("never hear" in p for p in features.problems())
