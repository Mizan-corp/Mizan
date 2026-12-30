"""«مين عمل إيه»: the audit trail in words. It reads `audit_log` and writes nothing.

- A row says only what its owner declared (actions.py): a detail nobody declared is left out, and a value
  that wasn't saved is said to be missing, never worked out.
- Each user reads the branches they read everywhere else (permissions/branches.py), the actions they hold the
  permission for, and never the lines about an account they may not change (permissions/rights.py): the
  owner's, or one with more rights."""
from __future__ import annotations

import asyncio
import json
import re
import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.framework import sheets
from app.platform.audit import actions
from app.platform.audit.actions import Action, Declared, Detail
from app.platform.permissions import rights
from app.platform.permissions.access import can
from app.platform.permissions.branches import Branches, readable
from app.platform.permissions.roles import ROLE_LABELS, ROLE_LABELS_EN, role_name_en
from app.platform.tenancy.clock import day_bounds
from app.platform.tenancy.context import bound_tenant_id

LOOK, MAIN = "look", "main"  # «محتاج مراجعة» and «المهم», beside the kinds
_NAME = "al.entity_type || '.' || al.action_type"
_KINDS = (actions.SALES, actions.MONEY, actions.STOCK, actions.PEOPLE, actions.SETTINGS)
_REASONS = (actions.DISCOUNT, actions.BELOW_PRICE, actions.CANCELLED, actions.SHORT)
_NOTHING = "'false', '0', '', '[]', '{}'"  # a detail that is there and says no, as declared_for reads it
_NAMED = 3  # of a list in one line; the rest are counted


@dataclass(frozen=True)
class Asked:
    who: uuid.UUID | None = None
    kind: str | None = None
    branch: uuid.UUID | None = None
    from_date: date | None = None
    to_date: date | None = None


# ── Which rows ────────────────────────────────────────────────────────────
class _Names:
    """Conditions on a row's action, by its declared names."""

    def __init__(self, params: dict):
        self.params = params

    def _list(self, values: Iterable[str]) -> str:
        key = f"names_{len(self.params)}"
        self.params[key] = sorted(values)
        return f"ANY(:{key})"

    def among(self, names: Iterable[str]) -> str:
        """The row is described by one of `names`: "<type>.*" stands for the type's actions without a name of their own."""
        names = set(names)
        exact = {n for n in names if not n.endswith(".*")}
        parts = [f"{_NAME} = {self._list(exact)}"] if exact else []
        for star in names - exact:
            entity = star[:-2]
            named = {n for n in actions.declared() if n.startswith(f"{entity}.") and n != star and ":" not in n}
            parts.append(f"(al.entity_type = {self._list([entity])} AND NOT {_NAME} = {self._list(named)})")
        return f"({' OR '.join(parts)})" if parts else "false"

    # CASE keeps each condition to its own action's rows: another's details may hold something else under the same name.
    def _rows(self, name: str, only: str = "") -> str:
        base, _, detail = name.partition(":")
        return " AND ".join(filter(None, [self.among([base]), detail and f"COALESCE(d ->> '{detail}', 'false') NOT IN ({_NOTHING})", only and f"({only})"]))

    def _looks(self) -> dict[str, str]:
        return {n: f"WHEN {self._rows(n, w.action.when)} THEN true" for n, w in actions.declared().items() if w.action.look}

    def worth_a_look(self) -> str:
        """The rows «محتاج مراجعة» lists."""
        looks = self._looks()
        return f"CASE WHEN NOT {self.among(_bases(looks))} THEN false {' '.join(looks.values())} ELSE false END"

    def that_matter(self) -> str:
        """The rows «المهم» lists: all but a day's routine, which is never one worth a look."""
        routine = {n: w.action.routine for n, w in actions.declared().items() if w.action.routine}
        usual = _bases(routine)
        named = [n for n in actions.declared() if ":" in n and n not in routine and _bases([n]) <= usual]
        parts = [look for n, look in self._looks().items() if _bases([n]) <= usual]
        parts += [f"WHEN {self._rows(n)} THEN true" for n in named]
        parts += [f"WHEN {self._rows(n, '' if only is True else only)} THEN false" for n, only in routine.items()]
        return f"CASE WHEN NOT {self.among(usual)} THEN true {' '.join(parts)} ELSE true END"


def _bases(names: Iterable[str]) -> set[str]:
    return {n.partition(":")[0] for n in names}


async def _of_branches(db: AsyncSession, scope: Branches, asked: Asked, above: list[uuid.UUID], params: dict) -> str:
    """The rows of the branches read, and of those that name none (a price, a setting: the whole shop's) the ones
    done by who works in these branches and isn't above the reader. A shop's one branch has them all."""
    if scope.everything or asked.branch:
        return scope.sql("al.branch_id", params)
    params["scope_wh"] = list(scope.warehouses or ())
    if scope.alone:
        return " AND (al.branch_id IS NULL OR al.branch_id = ANY(:scope_wh))"
    here = (await db.execute(text("SELECT DISTINCT user_id FROM user_warehouses WHERE warehouse_id = ANY(:w)"), {"w": params["scope_wh"]})).scalars()
    params["here"] = list(set(here) - set(above))
    return " AND (al.branch_id = ANY(:scope_wh) OR (al.branch_id IS NULL AND al.user_id = ANY(:here)))"


def _shown_to(user, what: Declared) -> bool:
    return not what.action.needs or can(user, *what.action.needs)


async def _where(db: AsyncSession, user, asked: Asked) -> tuple[str, dict]:
    params: dict = {"tid": bound_tenant_id()}
    names = _Names(params)
    where = ""
    if closed := {n for n, w in actions.declared().items() if ":" not in n and not _shown_to(user, w)}:
        where += f" AND NOT {names.among(closed)}"
    if above := await rights.out_of_reach(db, user):
        params["above"] = above
        where += " AND NOT (al.entity_type = 'user' AND al.entity_id IS NOT NULL AND al.entity_id = ANY(:above))"
    where += await _of_branches(db, await readable(db, user, asked.branch), asked, above, params)
    if asked.who:
        params["who"] = asked.who
        where += " AND al.user_id = :who"
    start, end = day_bounds(asked.from_date, asked.to_date)
    if start:
        params["start"] = start
        where += " AND al.created_at >= :start"
    if end:
        params["end"] = end
        where += " AND al.created_at < :end"
    if asked.kind == LOOK:
        where += f" AND {names.worth_a_look()}"
    elif asked.kind == MAIN:
        where += f" AND {names.that_matter()}"
    elif asked.kind:
        of_kind = {n for n, w in actions.declared().items() if ":" not in n and w.kind.id == asked.kind}
        if not of_kind:
            raise HTTPException(422, "النوع ده مش من الاختيارات")
        where += f" AND {names.among(of_kind)}"
    return where, params


_FROM = "FROM audit_log al, LATERAL (SELECT CAST(al.details AS jsonb) AS d) AS saved WHERE al.tenant_id = :tid"


async def page(db: AsyncSession, user, asked: Asked, lang: str, number: int, size: int) -> dict:
    where, params = await _where(db, user, asked)
    total = await _count(db, where, params)
    rows = await _rows(db, where, params, size, (number - 1) * size) if total else []
    return {"items": _in_words(rows, user, lang, await _names(db, rows, lang)), "total": total, "page": number, "page_size": size}


async def _count(db: AsyncSession, where: str, params: dict) -> int:
    return await db.scalar(text(f"SELECT count(*) {_FROM}{where}"), params)  # noqa: S608


async def _rows(db: AsyncSession, where: str, params: dict, limit: int, offset: int = 0) -> list[dict]:
    found = await db.execute(text(
        "SELECT al.id, al.created_at, al.entity_type, al.action_type, al.entity_id, al.user_id, al.user_name, al.branch_id, "
        f"al.reason, al.details {_FROM}{where} ORDER BY al.created_at DESC, al.id DESC LIMIT :limit OFFSET :offset"),  # noqa: S608
        {**params, "limit": limit, "offset": offset})
    out = []
    for r in found.mappings():
        details = json.loads(r["details"]) if r["details"] else {}
        details = details if isinstance(details, dict) else {}
        out.append({**r, "details": details, "what": actions.declared_for(r["entity_type"], r["action_type"], details)})
    return out


# ── What the filters offer ────────────────────────────────────────────────
async def choices(db: AsyncSession, user, lang: str) -> dict:
    """The kinds and the reasons for a look of the parts this workspace has on, and who and which branches the user may ask for."""
    from app.framework.activation import get_active_modules
    from app.framework.screens import installed

    active = await get_active_modules(db)
    here = [w for w in actions.declared().values()
            if _shown_to(user, w) and (w.owner.startswith("platform/") or installed(w.owner, active))]
    scope = await readable(db, user)
    params: dict = {"tid": bound_tenant_id()}
    branches = (await db.execute(text(
        f"SELECT id, name FROM warehouses WHERE tenant_id = :tid{scope.sql('id', params)} ORDER BY name"), params)).all()  # noqa: S608
    params = {"tid": bound_tenant_id()}
    beside = "" if scope.everything else (
        f" AND EXISTS (SELECT 1 FROM user_warehouses uw WHERE uw.user_id = u.id{scope.sql('uw.warehouse_id', params)})")
    people = (await db.execute(text(
        f"SELECT u.id, u.full_name FROM users u WHERE u.tenant_id = :tid{beside} ORDER BY u.is_active DESC, u.full_name"), params)).all()  # noqa: S608
    return {
        "kinds": [{"id": k.id, "name": _of(k, lang)} for k in _in_order(_KINDS, (w.kind for w in here))],
        "look": [_of(r, lang) for r in _in_order(_REASONS, (w.action.look for w in here if w.action.look))],
        "people": [{"id": str(p.id), "name": p.full_name} for p in people],
        "branches": [{"id": str(b.id), "name": b.name} for b in branches],
    }


def _in_order(first: tuple, found: Iterable) -> list:
    there = dict.fromkeys(found)
    return [x for x in first if x in there] + [x for x in there if x not in first]


# ── In words ──────────────────────────────────────────────────────────────
def _of(named, lang: str) -> str:
    return named.en if lang == "en" else named.ar


_PART = re.compile(r"\[([^\[\]]*)\]")
_FIELD = re.compile(r"\{(\w+)\}")


def fill(template: str, known: Mapping[str, str]) -> str:
    """The name of an action with what is known in it: "[a {x}|b]" is a, else b, else nothing (actions.py)."""
    def part(found: re.Match) -> str:
        for option in found[1].split("|"):
            if all(known.get(f) for f in _FIELD.findall(option)):
                return option
        return ""

    return _FIELD.sub(lambda f: known.get(f[1]) or "", _PART.sub(part, template)).strip()


def _plain(value) -> str:
    """A number without the zeros it was stored with."""
    try:
        return f"{Decimal(str(value)).normalize():f}"
    except InvalidOperation:
        return str(value)


class _Words:
    def __init__(self, lang: str):
        self.lang, self._tables = lang, {}

    def say(self, ar: str, en: str) -> str:
        return en if self.lang == "en" else ar

    def _named(self, detail: Detail, value) -> str:
        words = detail.words
        if callable(words):
            words = self._tables.setdefault(words, words())
        pair = (words or {}).get(str(value))
        if pair:
            return self.say(*pair)
        if isinstance(value, bool):
            return self.say("نعم" if value else "لا", "Yes" if value else "No")
        return str(value)

    def _list(self, detail: Detail, values: list, whole: bool) -> str:
        named = [f"{detail.sign} {self._named(detail, v)}".strip() for v in values if v is not None]
        shown = named if whole or len(named) <= _NAMED + 1 else named[:_NAMED]
        rest = len(named) - len(shown)
        return self.say("، ", ", ").join(shown) + (self.say(f" و{rest} كمان", f" and {rest} more") if rest else "")

    def value(self, detail: Detail, value, whole: bool = True) -> dict:
        """One saved value, as {"text", "money"?, "bad"?}; "" is nothing."""
        if value is None or value == "" or value == []:
            return {"text": "—"}
        if detail.gap:
            by = Decimal(str(value))
            if not by:
                return {"text": self.say("مظبوط", "Exact")}
            amount, short = f"{abs(by):,.2f}", by < 0
            return {"text": self.say(f"{'عجز' if short else 'زيادة'} {amount}", f"{amount} {'short' if short else 'over'}"), "bad": short}
        if detail.times:
            return {"text": self.say(_times(int(value)), f"{value} time{'' if int(value) == 1 else 's'}")}
        if isinstance(value, list):
            return {"text": self._list(detail, value, whole)}
        if detail.money and not isinstance(value, (bool, dict)):
            return {"text": _plain(value), "money": True}
        return {"text": _plain(value) if detail.number else self._named(detail, value)}


def _times(n: int) -> str:
    from app.framework.settings import counted

    return counted(n, "مرة واحدة", "مرتين", "مرات", "مرة")


_ISOLATE = "\u2068{}\u2069"  # a Latin name or number keeps its place in an Arabic line, and the other way round


class _Row:
    """One row in words."""

    def __init__(self, row: dict, user, words: _Words, names: dict, isolate: bool):
        self.row, self.user, self.words, self.names = row, user, words, names
        self.what: Declared | None = row["what"]
        self.action: Action | None = self.what.action if self.what else None
        self.details: dict = row["details"]
        self.isolate = isolate
        self.old = False
        self.lines = self._lines()

    def _record(self) -> str | None:
        record = self.what.record if self.what else None
        if not record:
            return None
        for key in record.saved:
            value = self.details.get(key)
            value = value.get("from") if isinstance(value, dict) else value
            if isinstance(value, (str, int)) and value != "":
                return str(value)
        about = self.details.get(record.by) if record.by else self.row["entity_id"]
        return self.names["records"].get((record.table, str(about)))

    def title(self) -> str:
        if not self.action:
            return self.words.say("حركة تانية", "Something else")
        known = {k: str(v) for k, v in self.details.items() if isinstance(v, (str, int, float)) and not isinstance(v, bool)}
        for value in self.details.values():
            if isinstance(value, list) and len(value) == 1 and isinstance(value[0], dict) and value[0].get("product"):
                known["product"] = str(value[0]["product"])
        if record := self._record():
            known["record"] = record
        if self.isolate:
            known = {k: _ISOLATE.format(v) for k, v in known.items() if v}
        return fill(_of(self.action, self.words.lang), known)

    def _detail(self, key: str) -> Detail | None:
        detail = self.what.detail(key) if self.what else None
        if not detail or (detail.needs and not can(self.user, *detail.needs)):
            return None
        return replace(detail, sign="") if detail.sign and "|" not in self.action.shows else detail  # the action's name says which

    def _line(self, name: str, detail: Detail, value) -> dict:
        if detail.private or (isinstance(value, dict) and value.get("hidden")):
            return {"name": name, "hidden": True}
        if actions.is_change(value):
            return {"name": name, "was": self.words.value(detail, value.get("from")), "now": self.words.value(detail, value["to"])}
        return {"name": name, "now": self.words.value(detail, value)}

    def _lines(self) -> list[dict]:
        """What the open row lists: every declared detail that its name doesn't already say."""
        if not self.action:
            return []
        said = set(_FIELD.findall(self.action.ar)) | set(self.what.record.saved if self.what.record else ()) | {self.action.reason}
        out = []
        for key, value in self.details.items():
            detail = self._detail(key)
            if not detail or (key in said and not actions.is_change(value)):
                continue
            name = _of(detail, self.words.lang)
            if role := key.partition("@")[2]:
                name += f" ({self.names['roles'].get(role) or self.words.say('دور اتحذف', 'a deleted role')})"
            if detail.lines is not None:
                for line in value if isinstance(value, list) else []:
                    change = line.get(detail.lines) if detail.lines else line
                    if actions.is_change(change):
                        out.append({**self._line(f"{name} · {line.get('product', '')}", detail, change), "key": key})
                continue
            line = self._line(name, detail, value)
            self.old = self.old or (self.action.changes and "was" not in line and "hidden" not in line)
            out.append({**line, "key": key})
        return out

    def change(self) -> dict | None:
        """The one change the list shows."""
        if not self.action:
            return None
        shows = self.action.shows
        if isinstance(shows, tuple):
            was, now = (self._detail(k) for k in shows)
            if not was or not now or self.details.get(shows[1]) is None:
                return None
            return {"was": self.words.value(was, self.details.get(shows[0])), "now": self.words.value(now, self.details[shows[1]])}
        for key in filter(None, shows.split("|")):
            found = [line for line in self.lines if line["key"] == key]
            if len(found) > 1:
                return {"now": {"text": self.words.say(f"{len(found)} أصناف", f"{len(found)} products")}}
            if found:
                return {**self._short(key, found[0]), **({"name": found[0]["name"]} if self.action.named else {})}
        if self.action.changes and len(self.lines) == 1:
            line = self.lines[0]
            return {**self._short(line["key"], line), "name": line["name"]}
        if self.action.changes and self.lines and not self.old:
            names = list(dict.fromkeys(line["name"] for line in self.lines))
            return {"now": {"text": self.words.say("، ", ", ").join(names[:_NAMED]) + (f" +{len(names) - _NAMED}" if len(names) > _NAMED else "")}}
        return None

    def _short(self, key: str, line: dict) -> dict:
        if "hidden" in line:
            return {"now": {"text": self.words.say("اتغيّر", "Changed")}}
        value, detail = self.details.get(key), self._detail(key)
        if isinstance(value, list) and detail and detail.lines is None:
            return {"now": self.words.value(detail, value, whole=False)}
        if detail and detail.listed[0] and value is not None:
            return {"now": {"text": self.words.say(*detail.listed).format(n=_plain(value))}}
        return {k: v for k, v in line.items() if k in ("was", "now")}

    def reason(self) -> str | None:
        if not self.action or not self.action.reason:
            return None
        said = self.row["reason"] if self.action.reason == "note" else self.details.get(self.action.reason)
        return str(said).strip() or None if said else None

    def out(self) -> dict:
        row, record = self.row, self.what.record if self.what else None
        person = self.names["people"].get(row["user_id"])
        nobody = bool(self.action and self.action.unknown)
        about = self.details.get(record.by) if record and record.by else row["entity_id"]
        there = record and about and (record.table, str(about)) in self.names["records"]
        return {
            "id": str(row["id"]), "at": row["created_at"],
            "who": None if nobody else row["user_name"] or (person or {}).get("name"),
            "role": person["role"] if person and not nobody else None,
            "what": self.title(), "change": self.change(),
            "branch": self.names["branches"].get(row["branch_id"]),
            "details": [{k: v for k, v in line.items() if k != "key"} for line in self.lines],
            "old": self.old, "reason": self.reason(),
            "open": {"to": record.page.replace("{id}", str(about)).replace("{branch}", str(row["branch_id"] or "")), "name": self.words.say(record.open_ar, record.open_en)}
            if there and record.page and can(self.user, *record.needs) else None,
        }


def _in_words(rows: list[dict], user, lang: str, names: dict, isolate: bool = True) -> list[dict]:
    words = _Words(lang)
    return [_Row(row, user, words, names, isolate).out() for row in rows]


async def _names(db: AsyncSession, rows: list[dict], lang: str) -> dict:
    """The names the rows only have the ids of: who, where and what they are about."""
    tid = bound_tenant_id()
    wanted: dict[tuple[str, str], set[str]] = {}
    for row in rows:
        if (what := row["what"]) and (record := what.record):
            about = row["details"].get(record.by) if record.by else row["entity_id"]
            if about:
                wanted.setdefault((record.table, record.column), set()).add(str(about))
    records = {}
    for (table, column), ids in wanted.items():
        # The table and the column are an owner's own declaration, never the caller's.
        found = await db.execute(text(f"SELECT CAST(id AS text) AS id, CAST({column} AS text) AS name FROM {table} "  # noqa: S608
                                      "WHERE tenant_id = :t AND CAST(id AS text) = ANY(:ids)"), {"t": tid, "ids": sorted(ids)})
        records |= {(table, r.id): r.name for r in found}
    roles = dict(ROLE_LABELS_EN if lang == "en" else ROLE_LABELS)
    if codes := {code for row in rows for key in row["details"] if (code := key.partition("@")[2]) and code not in roles}:
        for r in (await db.execute(text("SELECT code, name, name_en, tenant_id FROM sys_roles WHERE tenant_id = :t AND code = ANY(:codes)"),
                                   {"t": tid, "codes": sorted(codes)})).mappings():
            roles[r["code"]] = lang == "en" and role_name_en(r) or r["name"]
    people = {}
    if who := {r["user_id"] for r in rows if r["user_id"]}:
        for r in await db.execute(text("""
            SELECT u.id, u.full_name, u.owner_account_id IS NOT NULL AS owner, s.code, s.name, s.name_en, s.tenant_id
              FROM users u LEFT JOIN sys_roles s ON s.id = u.active_role_id WHERE u.tenant_id = :t AND u.id = ANY(:ids)"""),
                                  {"t": tid, "ids": list(who)}):
            people[r.id] = {"name": r.full_name, "role": _role(r, lang)}
    branches = {}
    if where := {r["branch_id"] for r in rows if r["branch_id"]}:
        branches = dict((await db.execute(text("SELECT id, name FROM warehouses WHERE tenant_id = :t AND id = ANY(:ids)"),
                                          {"t": tid, "ids": list(where)})).tuples().all())
    return {"records": records, "people": people, "branches": branches, "roles": roles}


_OWN_ROLE = re.compile(r"^(.+)-[0-9a-f]{8}$")  # a role edited for one person: `<standard role>-<their id's start>`


def _role(person, lang: str) -> str | None:
    if person.owner:
        return "Owner" if lang == "en" else "صاحب المحل"
    if not person.code:
        return None
    own = _OWN_ROLE.match(person.code)
    code = own[1] if own and own[1] in ROLE_LABELS else person.code
    role = {"code": code, "tenant_id": None if own else person.tenant_id, "name": person.name, "name_en": person.name_en}
    if lang == "en":
        return role_name_en(role) or person.name
    return ROLE_LABELS[code] if own and code in ROLE_LABELS else person.name


# ── The Excel file ────────────────────────────────────────────────────────
async def sheet(db: AsyncSession, user, asked: Asked, cut: bool) -> tuple[list[dict], str | None]:
    """The page's rows for its download, in Arabic like every other one, and what to write above them (sheets.left_out)."""
    where, params = await _where(db, user, asked)
    rows = await _rows(db, where, params, sheets.EXPORT_LIMIT)
    note = await sheets.left_out(rows, lambda: _count(db, where, params), sheets.PERIOD, cut, "created_at")
    said = await asyncio.to_thread(_in_words, rows, user, "ar", await _names(db, rows, "ar"), isolate=False)
    return [{"date": r["at"], "who": r["who"] or "مش معروف مين", "what": r["what"], "was": _cell((r["change"] or {}).get("was")),
             "now": _now(r["change"]), "all_details": _in_a_line(r), "warehouse": r["branch"], "reason": r["reason"]} for r in said], note and note.ar


def _cell(value: dict | None) -> Decimal | str | None:
    if not value:
        return None
    return Decimal(value["text"]) if value.get("money") else value["text"]


def _now(change: dict | None) -> Decimal | str | None:
    """As the list says it: one value under its name stays under it, so that a price isn't read as money taken."""
    now = _cell((change or {}).get("now"))
    if now is None or not change.get("name") or change.get("was"):
        return now
    return f"{change['name']}: {f'{now:,.2f}' if isinstance(now, Decimal) else now}"


def _in_a_line(row: dict) -> str:
    def side(value: dict) -> str:
        return f"{Decimal(value['text']):,.2f}" if value.get("money") else value["text"]

    out = [f"{d['name']}: " + ("اتغيّر" if d.get("hidden") else f"كان {side(d['was'])} وبقى {side(d['now'])}" if "was" in d else side(d["now"]))
           for d in row["details"]]
    return "، ".join(out + (["القيمة القديمة مش محفوظة"] if row["old"] else []))
