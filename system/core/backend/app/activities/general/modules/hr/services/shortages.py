"""A shift's shortage and the pay of its cashier. It never comes off a salary by itself: whoever prepares the payroll sees
each one, and deducts it, part of it, or nothing.

- The shortage is the shift's (pos answers "shifts.short"), as it is now: an undecided one follows it by itself, and waits
  for the next month when a month is approved without a decision. Nothing of it expires. The shifts that count are those of
  the employee's own account, closed since `drawer_from` (employees.py).
- What was decided is a row of `hr_shift_shortages`. What is deducted is a deduction in `hr_advances`, so the salary, its
  slip and the reports count it like any other.
- The shortage changes later (a sale that arrives after the closing makes it bigger, a payment found never taken smaller):
  `follow`. While the month it was decided in is open, the deduction is taken off and the line asks again. After an approved
  month nothing in it changes: what was added asks in the next one, and what was deducted beyond the shortage that is left
  goes back with the next salary.
- A pay that doesn't cover what was to be deducted: the month's salary, its slip and the reports have only what it covers
  (payroll._covered), the approval makes the answer about that much (`approved`), and the rest is asked about in the next
  month. Lateness and the other deductions come first, so what is called deducted was surely taken, and advances after.
- Nobody decides on his own, but the owner. A surplus is on the shift only, and touches no pay.
- Cash the closing put in somebody's name, who says he never received it, can be made a shortage of the shift by the owner
  (finance's safes.settle_held). Whoever was named decides nothing about that shift, and neither the slip nor the advances
  tab names him.
"""
import json
import uuid
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.hr.services import payroll, recalculation
from app.activities.general.modules.hr.services.audit import audit
from app.activities.general.modules.hr.services.shift_words import shift_of
from app.core.exceptions import Refusal
from app.framework.questions import ask
from app.platform.tenancy.clock import current_month, today
from app.platform.tenancy.context import bound_tenant_id

ZERO = Decimal("0")
PAY = ("lateness_deduction", "overtime_pay", "bonus_payment", "bonus", "drawer_variance")
CLOSED = (409, "الشهر ده معتمد أو اتصرف. القرار بيتغير قبل الاعتماد بس.", "This month is approved or paid. The decision changes only before approval.")
CHANGED = (409, "العجز ده اتغيّر. حدّث الصفحة وشوفه تاني.", "This shortage has changed. Refresh the page and look at it again.")
HIS_OWN = (403, "ده عجز ورديتك إنت. خلّي صاحب المحل أو حد تاني معاه صلاحية المرتبات يقرر فيه.",
                  "This is your own shift's shortage. Ask the owner, or someone else who prepares the payroll, to decide.")
NAMED = (403, "جزء من فلوس الوردية دي كان مكتوب معاك، فصاحب المحل هو اللي يقرر في عجزها.",
              "Part of this shift's cash was written as with you, so the owner decides about its shortage.")
TOO_MUCH = (422, "المبلغ أكبر من العجز.", "This is more than the shortage.", "amount")


async def _answers(db: AsyncSession, shift_ids, *, lock: bool = False) -> dict[uuid.UUID, list]:
    """The rows of each of these shifts, oldest first, each with its month's `status` (None: given back since). One that asked
    again and was approved without an answer decided nothing."""
    rows = (await db.execute(text(f"""
        SELECT sh.*, p.month, p.status, u.full_name AS decided_by_name FROM hr_shift_shortages sh
          LEFT JOIN hr_payroll_periods p ON p.id = sh.period_id AND p.tenant_id = :t LEFT JOIN users u ON u.id = sh.decided_by AND u.tenant_id = :t
         WHERE sh.tenant_id = :t AND sh.shift_id = ANY(:ids) AND NOT (sh.asks_again AND p.status NOT IN ('draft', 'review')) ORDER BY sh.decided_at, sh.id {'FOR UPDATE OF sh' if lock else ''}
    """), {"t": bound_tenant_id(), "ids": list(shift_ids)})).mappings().all()
    out: dict = {}
    for r in rows:
        out.setdefault(r["shift_id"], []).append(r)
    return out


def _is_open(row) -> bool:
    return row["status"] in payroll.EDITABLE_STATUSES


def _asked(short: Decimal, rows: list, but=None) -> Decimal:
    """What of the shortage none of these rows, `but` this one, was about."""
    return max(short - sum((r["shortage"] for r in rows if r is not but), ZERO), ZERO)


def _changed(rows: list, short: Decimal) -> list[tuple[dict, Decimal]]:
    """What was decided in a month still open, about a shortage that is no longer the same, each with what it is now."""
    rows, out = [dict(r) for r in rows], []
    for r in reversed([r for r in rows if _is_open(r)]):
        left = _asked(short, rows, r)
        if left != r["shortage"] and not r["asks_again"]:
            out.append((dict(r), left))
        r["shortage"] = left
    return out


def _own(cashier_id, user) -> bool:
    return cashier_id == user.id and user.owner_account_id is None


def _named(s: dict, user) -> bool:
    return user.owner_account_id is None and any(h["holder_id"] == user.id for h in s["held"])


def _held(s: dict, amount: Decimal, since) -> dict | None:
    """The shift's cash that was in somebody's name and became its shortage, for whoever decides: `names`, each with how
    much. `new`: some of it came after what was decided last (`since`); `within`: all of it did, and is in this `amount`."""
    if not s["held"]:
        return None
    names: dict = {}
    for h in s["held"]:
        names[h["who"]] = names.get(h["who"], ZERO) + h["amount"]
    new = [h["amount"] for h in s["held"] if since is None or h["at"] > since]
    return {"names": [{"name": n, "amount": a} for n, a in names.items()], "new": bool(new), "within": len(new) == len(s["held"]) and sum(new) <= amount}


async def _of_the_month(db: AsyncSession, period: dict, month: str, user) -> list[dict]:
    """The lines of the month's cashiers: every shortage to decide on, and what was decided in this month."""
    people = {r["user_id"]: r for r in (await db.execute(text("""
        SELECT e.id, e.name, e.user_id, e.drawer_from FROM hr_employees e
          JOIN hr_payroll_entries pe ON pe.employee_id = e.id AND pe.period_id = :p AND pe.tenant_id = :t
         WHERE e.tenant_id = :t AND e.user_id IS NOT NULL ORDER BY e.is_active"""), {"t": bound_tenant_id(), "p": period["id"]})).mappings()}
    decided = {r["shift_id"]: r["employee_id"] for r in (await db.execute(text(
        "SELECT shift_id, employee_id FROM hr_shift_shortages WHERE tenant_id = :t AND period_id = :p"),
        {"t": bound_tenant_id(), "p": period["id"]})).mappings()}
    if not people and not decided:
        return []
    end, shifts = payroll.month_range(month)[1], await ask(db, "shifts.short", users=list(people), shift_ids=list(decided))
    rows, out = await _answers(db, [s["id"] for s in shifts or []]), []
    beyond = await _not_covered(db, period["id"])
    names = {e["id"]: e["name"] for e in people.values()}
    for s in shifts or []:
        said, person = rows.get(s["id"], []), people.get(s["cashier_id"])
        mine = next((r for r in said if r["period_id"] == period["id"]), None)
        if mine is None and (person is None or s["closed_on"] >= end or any(_is_open(r) for r in said)
                             or said and said[-1]["employee_id"] != person["id"]  # the account was someone else's then
                             or not said and (person["drawer_from"] is None or s["closed_on"] < person["drawer_from"])):
            continue
        settled = mine is not None and not mine["asks_again"]
        amount = mine["shortage"] if settled else _asked(s["short"], said, mine)
        if not amount:
            continue
        employee_id = mine["employee_id"] if mine else person["id"]
        last = next((r for r in reversed(said) if not _is_open(r)), None)
        short = beyond.get(mine["id"]) if settled else None
        since = mine["decided_at"] if mine and not settled else last["decided_at"] if last else None
        out.append({**_line(s), "employee_id": employee_id, "name": names.get(employee_id) or await db.scalar(
                        text("SELECT name FROM hr_employees WHERE tenant_id = :t AND id = :e"), {"t": bound_tenant_id(), "e": employee_id}),
                    "amount": amount, "state": ("deducted" if mine["deducted"] else "kept") if settled else "undecided",
                    "deducted": mine["deducted"] if settled else ZERO, "back": ZERO,
                    "was": {"amount": mine["shortage"], "deducted": mine["deducted"]} if mine and not settled else None,
                    "added": bool(not settled and last),
                    "uncovered": short["cut"] if short else ZERO, "others": short["others"] if short else ZERO, "carried": short["carried"] if short else ZERO,
                    "left_of": {"month": last["month"], "amount": min(last["uncovered"], amount)} if not settled and last and last["uncovered"] else None,
                    "decided_by": mine["decided_by_name"] if settled else None,
                    "decided_on": mine["decided_at"] if settled else None, "own": _own(s["cashier_id"], user), "named": _named(s, user),
                    "held": _held(s, amount, since), "taken_in": None, "_shift": s})
    return out


def _line(s: dict) -> dict:
    return {"shift_id": s["id"], "on": s["on"], "at": s["at"], "branch": s["branch"]}


async def _going_back(db: AsyncSession, period: dict, month: str) -> list[dict]:
    """What was deducted beyond the shortage that was left, and goes back in the pay of this month."""
    rows = (await db.execute(text("""
        SELECT sh.shift_id, sh.shift_on, sh.shift_at, sh.branch, sh.employee_id, e.name, a.amount, before.*
          FROM hr_shift_shortages sh
          JOIN LATERAL (SELECT sum(o.shortage) + sh.shortage AS short, sum(o.deducted) AS deducted, max(p.month) FILTER (WHERE o.deducted > 0) AS taken_in
                          FROM hr_shift_shortages o LEFT JOIN hr_payroll_periods p ON p.id = o.period_id AND p.tenant_id = :t
                         WHERE o.tenant_id = :t AND o.shift_id = sh.shift_id AND o.decided_at < sh.decided_at) before ON true
          JOIN hr_advances a ON a.id = sh.advance_id AND a.tenant_id = :t JOIN hr_employees e ON e.id = sh.employee_id
          JOIN hr_payroll_entries pe ON pe.employee_id = sh.employee_id AND pe.period_id = :p AND pe.tenant_id = :t
         WHERE sh.tenant_id = :t AND sh.deducted < 0 AND a.collected_in_period_id IS NULL AND a.status <> 'cancelled' AND a.date < :end
         ORDER BY e.name, sh.shift_on, sh.id"""), {"t": bound_tenant_id(), "p": period["id"], "end": payroll.month_range(month)[1]})).mappings().all()
    return [{"shift_id": r["shift_id"], "on": r["shift_on"], "at": r["shift_at"], "branch": r["branch"], "employee_id": r["employee_id"], "name": r["name"],
             "amount": r["short"], "state": "back", "deducted": r["deducted"], "back": r["amount"], "was": None, "added": False,
             "uncovered": ZERO, "others": ZERO, "carried": ZERO, "left_of": None, "decided_by": None, "decided_on": None, "own": False, "named": False, "held": None,
             "taken_in": r["taken_in"]} for r in rows]


async def listed(db: AsyncSession, period: dict | None, month: str, user) -> list[dict]:
    """The month's lines, by name and day; none once it is approved (its slips say what it counted). `state`: `undecided`,
    `deducted` (`deducted` of its `amount`), `kept`, or `back` (`back` of what was `deducted` in `taken_in` returns to them).
    `was`: what had been decided before it changed; `added`: an approved month already asked about the rest of it;
    `uncovered`: what the month's pay doesn't cover of what is `deducted`, with what is taken before it (`others`) and the
    advances after it that wait (`carried`); `left_of`: how much of an undecided one an approved month's pay didn't cover, and
    which; `own`: whoever asks can't decide it, nor when `named`, as some of it was in his name; `held` (_held)."""
    if not period or not period.get("id") or period["status"] not in payroll.EDITABLE_STATUSES:
        return []
    lines = [*await _of_the_month(db, period, month, user), *await _going_back(db, period, month)]
    return sorted(({k: v for k, v in x.items() if k != "_shift"} for x in lines), key=lambda x: (x["name"], x["on"], x["at"] or ""))


def _note(s: dict, back: bool = False) -> str:
    """The record's note, as the advances tab shows it."""
    return f"{'راجع من ' if back else ''}عجز وردية {shift_of(s['on'], s['at'], s['branch'], 'ar')}"


async def _take_off(db: AsyncSession, advance_id, by, why: str) -> None:
    if advance_id:
        await db.execute(text("UPDATE hr_advances SET status = 'cancelled', cancelled_at = now(), cancelled_by = :by, cancel_reason = :why, updated_at = now() "
                              "WHERE tenant_id = :t AND id = :a AND status <> 'cancelled'"), {"t": bound_tenant_id(), "a": advance_id, "by": by, "why": why})


async def _put(db: AsyncSession, employee_id, amount: Decimal, kind: str, on, note: str, shift_id, by) -> uuid.UUID:
    return await db.scalar(text("""
        INSERT INTO hr_advances (id, tenant_id, employee_id, amount, note, record_type, date, created_by, shift_id)
        VALUES (gen_random_uuid(), :t, :e, :amount, :note, :kind, :on, :by, :s) RETURNING id"""),
        {"t": bound_tenant_id(), "e": employee_id, "amount": amount, "note": note, "kind": kind, "on": on, "by": by, "s": shift_id})


async def decide(db: AsyncSession, month: str, shift_id: uuid.UUID, amount: Decimal, asked: Decimal, user) -> None:
    """Deduct `amount` of the shortage (0: nothing), and calculate its cashier's pay again, in one transaction. `asked`: the
    shortage as whoever decides saw it; one that changed meanwhile is looked at again first."""
    # The shift before the month, as a late sale locks them (pos/recount.py, then `follow`).
    if not await ask(db, "shifts.short", shift_ids=[shift_id], lock=True):
        raise Refusal(*CHANGED)
    period = await payroll._lock_period(db, month)
    if not period or period["status"] not in payroll.EDITABLE_STATUSES:
        raise Refusal(*CLOSED)
    line = next((x for x in await _of_the_month(db, period, month, user) if x["shift_id"] == shift_id), None)
    if line is None or line["amount"] != asked:
        raise Refusal(*CHANGED)
    if line["own"]:
        raise Refusal(*HIS_OWN)
    if line["named"]:
        raise Refusal(*NAMED)
    if amount > line["amount"]:
        raise Refusal(*TOO_MUCH)
    s, start = line["_shift"], payroll.month_range(month)[0]
    before = await db.scalar(text("SELECT advance_id FROM hr_shift_shortages WHERE tenant_id = :t AND shift_id = :s AND period_id = :p FOR UPDATE"),
                             {"t": bound_tenant_id(), "s": shift_id, "p": period["id"]})
    if amount and before:
        advance_id = await db.scalar(text("UPDATE hr_advances SET amount = :amount, created_by = :by, updated_at = now() WHERE tenant_id = :t AND id = :a RETURNING id"),
                                     {"t": bound_tenant_id(), "a": before, "amount": amount, "by": user.id})
    else:
        await _take_off(db, before, user.id, "اتغيّر القرار")
        # Of the shift's day, or of the month's first for a shift of an earlier one: this is the month that takes it.
        advance_id = await _put(db, line["employee_id"], amount, "خصم", max(s["closed_on"], start), _note(s), shift_id, user.id) if amount else None
    await db.execute(text("""
        INSERT INTO hr_shift_shortages (tenant_id, shift_id, employee_id, period_id, advance_id, shortage, deducted, shift_on, shift_at, branch, decided_by)
        VALUES (:t, :s, :e, :p, :a, :shortage, :amount, :on, :at, :branch, :by)
        ON CONFLICT (tenant_id, shift_id, period_id) WHERE period_id IS NOT NULL DO UPDATE SET advance_id = EXCLUDED.advance_id, shortage = EXCLUDED.shortage,
            deducted = EXCLUDED.deducted, uncovered = 0, asks_again = false, decided_by = EXCLUDED.decided_by, decided_at = now()"""),
        {"t": bound_tenant_id(), "s": shift_id, "e": line["employee_id"], "p": period["id"], "a": advance_id, "shortage": line["amount"],
         "amount": amount, "on": s["on"], "at": s["at"], "branch": s["branch"], "by": user.id})
    held = {"held": {"names": [{"name": h["name"], "amount": str(h["amount"])} for h in line["held"]["names"]], "within": line["held"]["within"]}} if line["held"] else {}
    await audit(db, "deduct" if amount else "keep", "shortage", line["employee_id"], user.id, "",
                {"date": s["on"].isoformat(), "branch": s["branch"], "shortage": str(line["amount"]), "deducted": str(amount), "month": month, **held})
    await payroll.calculate_payroll_month(db, month, str(user.id), line["employee_id"])


# ── The month is approved ──

async def _not_covered(db: AsyncSession, period_id) -> dict[uuid.UUID, dict]:
    """The month's answers its pay doesn't cover (payroll._covered), by id, each with how much of it (`cut`), what the pay
    takes before it (`others`: lateness and the other deductions) and the advances that wait for the next month (`carried`)."""
    out = {}
    for r in (await db.execute(text("""
        SELECT sh.id, sh.employee_id, sh.advance_id, sh.shortage, sh.deducted, sh.shift_on, sh.branch, pe.calculated_from, pe.advances_carried,
               pe.lateness_deduction + pe.deductions + GREATEST(-COALESCE(pe.drawer_variance, 0), 0) AS taken
          FROM hr_shift_shortages sh JOIN hr_payroll_entries pe ON pe.tenant_id = :t AND pe.period_id = sh.period_id AND pe.employee_id = sh.employee_id
         WHERE sh.tenant_id = :t AND sh.period_id = :p AND sh.deducted > 0 AND NOT sh.asks_again"""), {"t": bound_tenant_id(), "p": period_id})).mappings():
        source = r["calculated_from"] or {"records": []}
        kept = next((x for x in source["records"] if x["id"] == str(r["advance_id"])), None)
        if kept and (cut := Decimal(kept["amount"]) - recalculation.taken(kept)):
            out[r["id"]] = {**r, "cut": cut, "others": r["taken"] - recalculation.of_shifts(source, "deduction"), "carried": r["advances_carried"] or ZERO}
    return out


async def paid_nothing(db: AsyncSession, period: dict | None) -> list[str]:
    """Who gets nothing this month because of what is deducted for their shifts, by name: said before the approval, which goes
    on all the same."""
    if not period or not period.get("id") or period["status"] not in payroll.EDITABLE_STATUSES:
        return []
    rows = (await db.execute(text(f"""
        SELECT e.name, pe.calculated_from, pe.deductions, pe.advances, COALESCE(pe.base_pay, pe.base_salary) AS base_pay, pe.{', pe.'.join(PAY)}
          FROM hr_payroll_entries pe JOIN hr_employees e ON e.id = pe.employee_id AND e.tenant_id = :t
         WHERE pe.tenant_id = :t AND pe.period_id = :p AND pe.net_salary = 0 ORDER BY e.name"""), {"t": bound_tenant_id(), "p": period["id"]})).mappings()
    return [r["name"] for r in rows if (shifts := recalculation.of_shifts(r["calculated_from"], "deduction"))
            and payroll.compose_net(deductions=r["deductions"] - shifts, **{k: r[k] for k in ("advances", "base_pay", *PAY)})]


async def _count(db: AsyncSession, period_id, row: dict, by: Decimal, user_id) -> None:
    """An answer is about this much more (below zero: less) than it was, with its record and what the entry keeps of it. The
    entry's own figures stay: they never had what the pay doesn't cover."""
    ids, now = {"t": bound_tenant_id(), "p": period_id, "e": row["employee_id"], "a": row["advance_id"]}, row["deducted"] + by
    await db.execute(text("UPDATE hr_shift_shortages SET shortage = shortage + :by, deducted = deducted + :by, uncovered = uncovered - :by WHERE tenant_id = :t AND id = :i"),
                     {"t": ids["t"], "i": row["id"], "by": by})
    if now:
        await db.execute(text("UPDATE hr_advances SET amount = :now, status = 'active', cancelled_at = NULL, cancelled_by = NULL, cancel_reason = NULL, updated_at = now() "
                              "WHERE tenant_id = :t AND id = :a"), {"t": ids["t"], "a": ids["a"], "now": now})
    else:  # none of it: a record of nothing isn't one
        await _take_off(db, row["advance_id"], user_id, "المرتب ما كفّاش")
        await db.execute(text("UPDATE hr_advances SET collected_in_period_id = NULL WHERE tenant_id = :t AND id = :a"), {"t": ids["t"], "a": ids["a"]})
    source = await db.scalar(text("SELECT calculated_from FROM hr_payroll_entries WHERE tenant_id = :t AND period_id = :p AND employee_id = :e FOR UPDATE"), ids)
    for r in (source or {}).get("records", ()):
        if r["id"] == str(row["advance_id"]):
            r["taken"], r["amount"] = str(recalculation.taken(r)), str(now)
    await db.execute(text("UPDATE hr_payroll_entries SET calculated_from = CAST(:src AS jsonb) WHERE tenant_id = :t AND period_id = :p AND employee_id = :e"),
                     {**ids, "src": json.dumps(source, ensure_ascii=False) if source else None})


async def approved(db: AsyncSession, period_id, month: str, user_id) -> None:
    """The month is approved, in the same transaction: what its pay didn't cover was deducted from nobody, so the answer was
    about that much less. A correction later gives back what was taken and no more, and the next month asks about the rest."""
    for row in (await _not_covered(db, period_id)).values():
        cut = row["cut"]
        await _count(db, period_id, row, -cut, user_id)
        await audit(db, "carry", "shortage", row["employee_id"], user_id, "",
                    {"date": row["shift_on"].isoformat(), "branch": row["branch"], "shortage": str(row["shortage"]), "deducted": str(row["deducted"] - cut),
                     "uncovered": str(cut), "month": month})


# ── The shortage changed ──

async def _owed(db: AsyncSession, rows: list, short: Decimal) -> dict:
    """What was deducted for the shift in approved months beyond the shortage that is left, and who it goes back to: `by`
    is "salary", or "expense" for someone who left and has no next one."""
    kept = [r for r in rows if not _is_open(r)]
    if not kept:
        return {"back": ZERO, "by": None}
    back = max(sum((r["deducted"] for r in kept), ZERO) - short, ZERO)
    who = (await db.execute(text("""
        SELECT e.id, e.name, e.is_active OR EXISTS (SELECT 1 FROM hr_payroll_entries pe JOIN hr_payroll_periods p ON p.id = pe.period_id AND p.tenant_id = :t
                   WHERE pe.tenant_id = :t AND pe.employee_id = e.id AND p.status IN ('draft', 'review') AND p.month >= :month) AS has_a_salary
          FROM hr_employees e WHERE e.tenant_id = :t AND e.id = :e"""),
        {"t": bound_tenant_id(), "e": kept[-1]["employee_id"], "month": current_month()})).one()
    return {"back": back, "by": ("salary" if who.has_a_salary else "expense") if back else None, "employee_id": who.id, "name": who.name}


async def would(db: AsyncSession, *, shift_id: uuid.UUID, short: Decimal) -> dict:
    """What `follow` will do once the shift's shortage is `short`: `asks_again`, an open month's deduction of this much is
    taken off until someone decides again; `back`, this much goes back to the cashier, `by` his salary or an expense."""
    rows = (await _answers(db, [shift_id])).get(shift_id, [])
    return {"asks_again": sum((r["deducted"] for r, _ in _changed(rows, short)), ZERO), **await _owed(db, rows, short)}


async def follow(db: AsyncSession, shift_id: uuid.UUID, user_id, correction_id: uuid.UUID | None = None) -> None:
    """After the shift's shortage changed, in the same transaction. `correction_id`: the reversal of a payment found never taken."""
    rows = (await _answers(db, [shift_id])).get(shift_id, [])
    if not rows:
        return
    for month in sorted({r["month"] for r in rows if _is_open(r)}):
        await payroll._lock_period(db, month)  # not approved, nor decided in, meanwhile
    rows = (await _answers(db, [shift_id], lock=True))[shift_id]
    shift = (await ask(db, "shifts.short", shift_ids=[shift_id]) or [None])[0]
    if shift is None:
        return
    for now, left in _changed(rows, shift["short"]):
        await _take_off(db, now["advance_id"], user_id, "العجز اتغيّر")
        asks = (now["deducted"] > 0 or left > now["shortage"])  # what wasn't deducted and got smaller needs no new answer
        if left:
            await db.execute(text("UPDATE hr_shift_shortages SET advance_id = NULL, asks_again = :asks, shortage = CASE WHEN :asks THEN shortage ELSE :left END, "
                                  "deducted = CASE WHEN :asks THEN deducted ELSE 0 END WHERE tenant_id = :t AND id = :i"),
                             {"t": bound_tenant_id(), "i": now["id"], "asks": asks, "left": left})
        else:  # nothing is left to answer about here; if some comes back, it is asked about as new
            await db.execute(text("DELETE FROM hr_shift_shortages WHERE tenant_id = :t AND id = :i"), {"t": bound_tenant_id(), "i": now["id"]})
        await audit(db, "reopen_shortage", "shortage", now["employee_id"], user_id, "",
                    {"date": now["shift_on"].isoformat(), "branch": now["branch"], "shortage": {"from": str(now["shortage"]), "to": str(left)}, "month": now["month"]})
    asked = sum((r["shortage"] for r in rows if not _is_open(r)), ZERO)
    if shift["short"] >= asked:
        return
    owed, advance_id = await _owed(db, rows, shift["short"]), None
    if owed["back"] and owed["by"] == "expense" and correction_id:
        from app.activities.general.modules.finance.services import expenses
        from app.platform.auth.models.user import User

        await expenses.owe(db, await db.get(User, user_id), correction_id=correction_id, owed_to=owed["name"], amount=owed["back"],
                           description=f"{_note(shift, back=True)}، لـ {owed['name']}", warehouse_id=shift["warehouse_id"])
    elif owed["back"]:
        advance_id = await _put(db, owed["employee_id"], owed["back"], "مكافأة", today(), _note(shift, back=True), shift_id, user_id)
    await db.execute(text("""
        INSERT INTO hr_shift_shortages (tenant_id, shift_id, employee_id, advance_id, shortage, deducted, shift_on, shift_at, branch)
        VALUES (:t, :s, :e, :a, :shortage, :back, :on, :at, :branch)"""),
        {"t": bound_tenant_id(), "s": shift_id, "e": owed["employee_id"], "a": advance_id, "shortage": shift["short"] - asked, "back": -owed["back"],
         "on": shift["on"], "at": shift["at"], "branch": shift["branch"]})
    if owed["back"]:
        await audit(db, "give_back", "shortage", owed["employee_id"], user_id, "",
                    {"date": shift["on"].isoformat(), "branch": shift["branch"], "shortage": str(shift["short"]), "amount": str(owed["back"])})


async def reopened(db: AsyncSession, period_id, user_id) -> None:
    """A month opened again: its decisions can change, so what went back since for its shifts, and no month took yet, is
    undone, what its pay didn't cover is to be deducted again, unless a month approved since asked about it, and those whose
    shortage isn't what was decided about ask again. Whoever left since keeps his."""
    shifts = (await db.execute(text("SELECT shift_id FROM hr_shift_shortages WHERE tenant_id = :t AND period_id = :p ORDER BY shift_id"),
                               {"t": bound_tenant_id(), "p": period_id})).scalars().all()
    given = (await db.execute(text("""
        SELECT sh.id, sh.advance_id FROM hr_shift_shortages sh JOIN hr_employees e ON e.id = sh.employee_id AND e.tenant_id = :t
          LEFT JOIN hr_advances a ON a.id = sh.advance_id AND a.tenant_id = :t
         WHERE sh.tenant_id = :t AND sh.shift_id = ANY(:shifts) AND sh.period_id IS NULL AND e.is_active
           AND (sh.deducted = 0 OR a.id IS NOT NULL AND a.collected_in_period_id IS NULL)"""),
        {"t": bound_tenant_id(), "shifts": shifts})).all()
    for row in given:
        await _take_off(db, row.advance_id, user_id, "اتفتح شهر الخصم تاني")
        await db.execute(text("DELETE FROM hr_shift_shortages WHERE tenant_id = :t AND id = :i"), {"t": bound_tenant_id(), "i": row.id})
    for row in (await db.execute(text("""
        SELECT sh.* FROM hr_shift_shortages sh WHERE sh.tenant_id = :t AND sh.period_id = :p AND sh.uncovered > 0 AND NOT EXISTS (
            SELECT 1 FROM hr_shift_shortages o LEFT JOIN hr_payroll_periods p ON p.id = o.period_id AND p.tenant_id = :t
             WHERE o.tenant_id = :t AND o.shift_id = sh.shift_id AND o.decided_at > sh.decided_at AND (p.id IS NULL OR p.status IN ('approved', 'paid')))"""),
        {"t": bound_tenant_id(), "p": period_id})).mappings().all():
        await _count(db, period_id, dict(row), row["uncovered"], user_id)
    for shift_id in shifts:
        await follow(db, shift_id, user_id)
