"""Accounting: API routes (ADR-014: the read API and reports, the chart's settings, the opening entry, the year-end closing, manual
journal entries and reversals). Posted entries have no edit or delete route, by design (D1): they are reversed."""
import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.accounting.models import Account
from app.activities.general.modules.accounting.schemas import (AccountCreate, AccountUpdate, CategoryAccount, DayPosted, DaysIn, DayTotals, DraftIn, MissingDays,
                                                               OpeningCreate, PostDay, ReverseIn, SettingsUpdate)
from app.activities.general.modules.accounting.services import catch_up, chart, closing, journal, ledger, opening, posting, reports
from app.activities.general.modules.accounting.services import settings as acc_settings
from app.activities.general.modules.reporting.scope import branch_scope, company_scope
from app.core.exceptions import BusinessError, ConflictError, ForbiddenError, NotFoundError
from app.db.base import get_db
from app.dependencies import require_perm
from app.framework.activation import require_module
from app.framework.sheets import Cut
from app.platform.auth.models.user import User
from app.platform.tenancy.context import bound_tenant_id

router = APIRouter(prefix="/accounting", tags=["Accounting"], dependencies=[Depends(require_module("accounting"))])

PICK_BRANCH = "اختر فرعًا من فروعك: تقارير الشركة كلها تحتاج صلاحية الإشراف على كل الفروع"


async def _report_branch(db: AsyncSession, user: User, warehouse_id: uuid.UUID | None) -> uuid.UUID | None:
    """The branch a report covers, as in the reports module (reporting/scope.py): a manager, a holder
    of `supervise` or of `reports:finance` sees the company or the branch they pick; anyone else holding
    `accounting:view` only their own branches: the one they pick (403 for another, 404 for an unknown
    one), or their only branch when they pick none."""
    scope = await branch_scope(db, user, warehouse_id)
    if warehouse_id is not None or scope.everything:
        return warehouse_id
    if len(scope.warehouses) == 1:
        return scope.warehouses[0]
    raise ForbiddenError(PICK_BRANCH)


@router.get("/accounts")
async def list_accounts(db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("accounting:view"))):
    tree = await ledger.accounts_tree(db, user.tenant_id)
    await db.commit()  # the chart may just have been copied
    return tree


async def _account(db: AsyncSession, tenant_id, account_id) -> Account:
    acc = (await db.execute(select(Account).where(Account.tenant_id == tenant_id, Account.id == account_id))).scalar_one_or_none()
    if acc is None:
        raise NotFoundError("الحساب غير موجود")
    return acc


@router.post("/accounts", status_code=201)
async def create_account(data: AccountCreate, db: AsyncSession = Depends(get_db),
                         user: User = Depends(require_perm("accounting:settings"))):
    await chart.ensure_chart(db, user.tenant_id)
    parent = await _account(db, user.tenant_id, data.parent_id)
    acc = await chart.add_account(db, parent, data.name.strip(), data.name_en, data.code, data.is_group)
    await db.commit()
    return {"id": acc.id, "code": acc.code, "name": acc.name, "type": acc.type, "parent_id": acc.parent_id,
            "is_group": acc.is_group}


@router.put("/accounts/{account_id}")
async def update_account(account_id: uuid.UUID, data: AccountUpdate, db: AsyncSession = Depends(get_db),
                         user: User = Depends(require_perm("accounting:settings"))):
    """Rename an account, or stop/resume one the posting rules don't rely on."""
    acc = await _account(db, user.tenant_id, account_id)
    if data.name is not None:
        acc.name = data.name.strip()
    if "name_en" in data.model_fields_set:
        acc.name_en = data.name_en
    if data.active is not None and data.active != acc.active:
        in_use = acc.role or await db.scalar(text(
            "SELECT 1 FROM acc_money_accounts WHERE tenant_id = :tid AND account_id = :id"), {"tid": user.tenant_id, "id": acc.id})
        if not data.active and in_use:
            raise BusinessError("لا يمكن إيقاف حساب تستخدمه القيود التلقائية")
        # A group is stopped once its accounts are: a stopped group with postable accounts under it
        # looked closed in the chart while entries still reached it. Its accounts resume after it.
        if not data.active and acc.is_group and await db.scalar(text(
                "SELECT 1 FROM acc_accounts WHERE tenant_id = :t AND parent_id = :id AND active LIMIT 1"),
                {"t": user.tenant_id, "id": acc.id}):
            raise ConflictError("أوقف الحسابات الفرعية لهذا الحساب التجميعي أولاً")
        if data.active and acc.parent_id and not await db.scalar(text(
                "SELECT active FROM acc_accounts WHERE tenant_id = :t AND id = :id"), {"t": user.tenant_id, "id": acc.parent_id}):
            raise ConflictError("الحساب التجميعي الأعلى موقوف: أعد تشغيله أولاً")
        acc.active = data.active
    await db.commit()
    return {"id": acc.id, "code": acc.code, "name": acc.name, "name_en": acc.name_en, "active": acc.active}


@router.put("/categories/{category_id}/account")
async def set_category_account(category_id: uuid.UUID, data: CategoryAccount, db: AsyncSession = Depends(get_db),
                               user: User = Depends(require_perm("accounting:settings"))):
    """The account a financial category posts to (none: other income / other expenses)."""
    cat = (await db.execute(text("SELECT id, type FROM financial_categories WHERE id = :id"), {"id": category_id})).one_or_none()
    if cat is None:
        raise NotFoundError("البند غير موجود")
    if data.account_id:
        acc = await _account(db, user.tenant_id, data.account_id)
        if acc.is_group:
            raise BusinessError("اختر حساباً فرعياً وليس حساباً تجميعياً")
        wanted = "income" if cat.type == "income" else "expense"
        if acc.type != wanted:
            raise BusinessError("بند الإيرادات يُربط بحساب إيرادات، وبند المصروفات بحساب مصروفات")
    await db.execute(text("UPDATE financial_categories SET account_id = :a WHERE id = :id"),
                     {"a": data.account_id, "id": category_id})
    await db.commit()
    return {"id": category_id, "account_id": data.account_id}


@router.get("/entries")
async def list_entries(date_from: date | None = Query(None, alias="from"), date_to: date | None = Query(None, alias="to"),
                       source_type: Annotated[str | None, Query(max_length=32)] = None, account_id: uuid.UUID | None = None,
                       page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200),
                       db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("accounting:view"))):
    await company_scope(db, user)  # the journal covers every branch
    return await ledger.list_entries(db, user.tenant_id, date_from=date_from, date_to=date_to, source_type=source_type,
                                     account_id=account_id, page=page, page_size=page_size)


@router.get("/entries/{entry_id}")
async def get_entry(entry_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                    user: User = Depends(require_perm("accounting:view"))):
    await company_scope(db, user)
    return await ledger.get_entry(db, user.tenant_id, entry_id)


@router.get("/trial-balance")
async def trial_balance(date_from: date | None = Query(None, alias="from"), date_to: date | None = Query(None, alias="to"),
                        warehouse_id: uuid.UUID | None = None, include_zero: bool = False, include_closing: bool = True,
                        db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("accounting:view"))):
    warehouse_id = await _report_branch(db, user, warehouse_id)
    out = await reports.trial_balance(db, user.tenant_id, date_from, date_to, warehouse_id, include_zero, include_closing)
    await db.commit()  # the chart may just have been copied
    return out


@router.get("/income-statement")
async def income_statement(date_from: date | None = Query(None, alias="from"), date_to: date | None = Query(None, alias="to"),
                           warehouse_id: uuid.UUID | None = None, include_closing: bool = False,
                           db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("accounting:view"))):
    warehouse_id = await _report_branch(db, user, warehouse_id)
    out = await reports.income_statement(db, user.tenant_id, date_from, date_to, warehouse_id, include_closing)
    await db.commit()
    return out


@router.get("/balance-sheet")
async def balance_sheet(as_of: date | None = None, warehouse_id: uuid.UUID | None = None, include_closing: bool = True,
                        db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("accounting:view"))):
    warehouse_id = await _report_branch(db, user, warehouse_id)
    out = await reports.balance_sheet(db, user.tenant_id, as_of, warehouse_id, include_closing)
    await db.commit()
    return out


@router.get("/general-ledger/{account_id}")
async def general_ledger(account_id: uuid.UUID, date_from: date | None = Query(None, alias="from"),
                         date_to: date | None = Query(None, alias="to"), warehouse_id: uuid.UUID | None = None,
                         include_closing: bool = True, page: int = Query(1, ge=1), page_size: int = Query(200, ge=1, le=1000),
                         whole: bool = False, cut: Cut = False,
                         db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("accounting:view"))):
    warehouse_id = await _report_branch(db, user, warehouse_id)
    out = await reports.general_ledger(db, user.tenant_id, account_id, date_from, date_to, warehouse_id, include_closing,
                                       page, page_size, whole, cut)
    await db.commit()
    return out


@router.get("/party-statement/{party_type}/{party_id}")
async def party_statement(party_type: Literal["customer", "supplier", "employee"], party_id: uuid.UUID, date_from: date | None = Query(None, alias="from"),
                          date_to: date | None = Query(None, alias="to"), warehouse_id: uuid.UUID | None = None,
                          page: int = Query(1, ge=1), page_size: int = Query(200, ge=1, le=1000),
                          whole: bool = False, cut: Cut = False,
                          db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("accounting:view"))):
    """A customer's, supplier's or employee's statement from the lines carrying them as party."""
    warehouse_id = await _report_branch(db, user, warehouse_id)
    out = await reports.party_statement(db, user.tenant_id, party_type, party_id, date_from, date_to, warehouse_id,
                                        page, page_size, whole, cut)
    await db.commit()
    return out


PARTY_TABLES = {"customer": "customers", "supplier": "suppliers", "employee": "hr_employees"}


@router.get("/parties")
async def search_parties(type: Literal["customer", "supplier", "employee"],
                         q: Annotated[str | None, Query(max_length=128)] = None,
                         id: uuid.UUID | None = None, limit: int = Query(20, ge=1, le=50),
                         db: AsyncSession = Depends(get_db),
                         _: User = Depends(require_perm("accounting:view", "accounting:journal"))):
    """The customers, suppliers or employees a journal line or a statement names, searched on the
    server by name (and phone): [{id, name}], at most `limit`, by name. `id` also returns that party
    (the one already chosen) first."""
    table = PARTY_TABLES[type]
    params: dict = {"tid": bound_tenant_id(), "lim": limit}
    where = "true"
    if q and q.strip():
        where = "(t.name ILIKE :q" + (" OR t.phone ILIKE :q)" if type != "employee" else ")")
        params["q"] = f"%{q.strip()}%"
    rows = (await db.execute(text(
        f"SELECT t.id, t.name FROM {table} t WHERE t.tenant_id = :tid AND {where} ORDER BY t.name, t.id LIMIT :lim"), params)).mappings().all()  # noqa: S608 (fixed table names)
    out = [{"id": r["id"], "name": r["name"]} for r in rows]
    if id is not None and all(r["id"] != id for r in out):
        chosen = (await db.execute(text(f"SELECT t.id, t.name FROM {table} t WHERE t.id = :id"), {"id": id})).mappings().first()  # noqa: S608
        if chosen:
            out.insert(0, {"id": chosen["id"], "name": chosen["name"]})
    return out


@router.get("/vat-report")
async def vat_report(date_from: date | None = Query(None, alias="from"), date_to: date | None = Query(None, alias="to"),
                     db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("accounting:view"))):
    """Output VAT, input VAT and the net payable from the ledger, with the documents' VAT by tax code (D6)."""
    from app.activities.general.modules.accounting.services.vat import vat_report as build

    await company_scope(db, user)
    out = await build(db, user.tenant_id, date_from, date_to)
    await db.commit()
    return out


@router.get("/reconciliation")
async def reconciliation(db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("accounting:view"))):
    """The ledger against the operational balances (customers, suppliers, safes, wallets, stock): flags only."""
    await company_scope(db, user)
    out = await reports.reconciliation(db, user.tenant_id)
    await db.commit()
    return out


@router.get("/settings")
async def get_settings(db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("accounting:view"))):
    """The settings, and the state the screens need: the opening entry in force (none: the opening
    wizard is offered), the first entry's date, and the year-end closings in force."""
    out = await acc_settings.get(db, user.tenant_id)
    entry, _ = await posting.active_source(db, user.tenant_id, opening.SOURCE, "opening", opening.SOURCE)
    first = await db.scalar(text("SELECT MIN(date) FROM acc_entries WHERE tenant_id = :t"), {"t": user.tenant_id})
    closings = (await db.execute(text("""
        SELECT e.id, e.number, e.date, e.memo FROM acc_entries e
        WHERE e.tenant_id = :t AND e.source_type = 'year_end' AND e.event = 'close'
          AND NOT EXISTS (SELECT 1 FROM acc_entries r WHERE r.reverses_id = e.id)
        ORDER BY e.date DESC
    """), {"t": user.tenant_id})).mappings().all()
    return {**out, "opening_entry": None if entry is None else {"id": entry.id, "number": entry.number, "date": entry.date},
            "first_entry_date": first, "year_end_closings": [dict(r) for r in closings]}


@router.get("/periods")
async def list_periods(db: AsyncSession = Depends(get_db),
                       user: User = Depends(require_perm("accounting:view", "accounting:close", "accounting:settings"))):
    """Every month from the first one the books know (the first entry, or the first month ever closed)
    to the current month, newest first, with its status and whether it can be closed or reopened now
    (D7: in order); and each fiscal year with its closing entry in force. Closing and reopening go
    through /periods (finance)."""
    from app.activities.general.modules.finance.services import periods as finance_periods

    t = user.tenant_id
    now = finance_periods.current_month()
    out_months = await finance_periods.month_rows(db, t, accounting=True)
    months = [m["month"] for m in reversed(out_months)]
    closed = {m["month"] for m in out_months if m["status"] == "closed"}
    fy_start = (await acc_settings.get(db, t))["fiscal_year_start"]
    in_force = {r.number: r for r in (await db.execute(text("""
        SELECT e.id, e.number, e.date FROM acc_entries e
        WHERE e.tenant_id = :t AND e.source_type = 'year_end' AND e.event = 'close'
          AND NOT EXISTS (SELECT 1 FROM acc_entries r WHERE r.reverses_id = e.id)
    """), {"t": t})).all()}
    years = []
    today = posting.today()
    first_day = date(int(months[0][:4]), int(months[0][5:7]), 1)
    y = reports.fiscal_year_start_for(first_day, fy_start).year
    while True:
        start, end = closing.fiscal_year(y, fy_start)
        if start > today:
            break
        entry = next((e for e in in_force.values() if start <= e.date <= end), None)
        year_months = closing._months(max(start, first_day), end)
        years.append({"year": y, "from": start, "to": end, "over": end < today,
                      "open_months": [m for m in year_months if m not in closed],
                      "closing_entry": None if entry is None else {"id": entry.id, "number": entry.number, "date": entry.date}})
        y += 1
    return {"current_month": now, "fiscal_year_start": fy_start, "months": out_months, "years": list(reversed(years))}


# ── manual journal entries (D9) and reversals (D1) ────────────────────────────────────────────

@router.get("/drafts")
async def list_drafts(status: str = Query("draft", pattern="^(draft|posted)$"), page: int = Query(1, ge=1),
                      page_size: int = Query(50, ge=1, le=200), db: AsyncSession = Depends(get_db),
                      user: User = Depends(require_perm("accounting:journal"))):
    return await journal.list_drafts(db, user, status, page, page_size)


@router.get("/drafts/{draft_id}")
async def get_draft(draft_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                    user: User = Depends(require_perm("accounting:journal"))):
    """A draft with its lines, totals and `problems`: what stops it from being posted (empty: it can be)."""
    await journal.draft_in_reach(db, draft_id, user)
    return await journal.view(db, user.tenant_id, await journal._draft(db, user.tenant_id, draft_id))


@router.post("/drafts", status_code=201)
async def create_draft(data: DraftIn, db: AsyncSession = Depends(get_db),
                       user: User = Depends(require_perm("accounting:journal"))):
    await journal.names_their_branches(db, data, user)
    draft = await journal.save(db, user.tenant_id, data, user.id)
    out = await journal.view(db, user.tenant_id, draft)
    await db.commit()
    return out


@router.put("/drafts/{draft_id}")
async def update_draft(draft_id: uuid.UUID, data: DraftIn, db: AsyncSession = Depends(get_db),
                       user: User = Depends(require_perm("accounting:journal"))):
    await journal.draft_to_change(db, draft_id, user)
    await journal.names_their_branches(db, data, user)
    draft = await journal.save(db, user.tenant_id, data, user.id, draft_id)
    out = await journal.view(db, user.tenant_id, draft)
    await db.commit()
    return out


@router.delete("/drafts/{draft_id}", status_code=204)
async def delete_draft(draft_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                       user: User = Depends(require_perm("accounting:journal"))):
    await journal.draft_to_change(db, draft_id, user)
    await journal.remove(db, user.tenant_id, draft_id)
    await db.commit()


@router.post("/drafts/{draft_id}/post")
async def post_draft(draft_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                     user: User = Depends(require_perm("accounting:journal"))):
    """Post a draft (D9): every rule is checked again, then the entry is written and the customers',
    suppliers', safes' and wallets' balances follow it. Posting twice returns the same entry."""
    from app.platform.audit.service import log as audit_log

    await journal.draft_to_change(db, draft_id, user)
    out = await journal.post_draft(db, user.tenant_id, draft_id, user.id)
    if not out["already"]:
        await audit_log(db, "acc_entry", "post", user.id, user.full_name, out["entry"]["id"],
                        {"draft_id": str(draft_id), "number": out["entry"]["number"]}, f"ترحيل قيد يومية {out['entry']['number']}")
    await db.commit()
    return out


@router.post("/entries/{entry_id}/reverse")
async def reverse_entry(entry_id: uuid.UUID, data: ReverseIn | None = None, db: AsyncSession = Depends(get_db),
                        user: User = Depends(require_perm("accounting:journal", "accounting:settings"))):
    """Reverse a manual entry (accounting:journal) or the opening entry (accounting:settings). A
    year-end closing is reversed through /year-end/reverse; a document's entry by cancelling the
    document. Idempotent; the reversal links to the original (`reverses_id`)."""
    from app.platform.audit.service import log as audit_log
    from app.platform.permissions.access import can

    data = data or ReverseIn()
    await journal.entry_to_change(db, entry_id, user)
    entry = await journal.entry_or_404(db, user.tenant_id, entry_id)
    needed = "accounting:journal" if journal.reversal_kind(entry) == "journal" else "accounting:settings"
    if not can(user, needed):
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    out = await journal.reverse_entry(db, user.tenant_id, entry, data.date, data.memo, user.id)
    if not out["already"]:
        await audit_log(db, "acc_entry", "reverse", user.id, user.full_name, entry.id,
                        {"number": entry.number, "reversal": out["entry"]["number"], "memo": data.memo},
                        f"عكس القيد {entry.number}")
    await db.commit()
    return out


@router.put("/settings")
async def update_settings(data: SettingsUpdate, db: AsyncSession = Depends(get_db),
                          user: User = Depends(require_perm("accounting:settings"))):
    """The first month of the fiscal year (D7); fixed once a year-end closing is in force."""
    if await closing.closed_year_blocking(db, user.tenant_id, "0001-01"):
        raise BusinessError("لا يمكن تغيير بداية السنة المالية بعد إقفال سنة مالية. اعكس قيد الإقفال أولاً")
    out = await acc_settings.update(db, user.tenant_id, fiscal_year_start=data.fiscal_year_start)
    await db.commit()
    return out


@router.get("/missing-days", response_model=MissingDays)
async def missing_days(db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("accounting:view"))):
    """The days whose records have no entries (accounting was off), what was recorded on each, and which wait
    for a closed month or were entered by hand."""
    await company_scope(db, user)
    return await catch_up.overview(db, user.tenant_id)


@router.get("/missing-days/totals", response_model=list[DayTotals])
async def missing_day_totals(day: list[date] = Query(..., max_length=31), db: AsyncSession = Depends(get_db),
                             user: User = Depends(require_perm("accounting:view"))):
    """What posting each of these days would move each account by. Nothing is saved."""
    await company_scope(db, user)
    out = await catch_up.totals(db, user.tenant_id, day, user.id)
    await db.rollback()
    return out


@router.post("/missing-days/{day}", response_model=DayPosted)
async def post_missing_day(day: date, data: PostDay, db: AsyncSession = Depends(get_db),
                           user: User = Depends(require_perm("accounting:settings"))):
    """Post the day, whole or not at all. Refused when what is recorded on it isn't what was shown."""
    from app.platform.audit.service import log as audit_log

    await company_scope(db, user)
    out = await catch_up.post_day(db, user.tenant_id, day, data.token, user.id)
    if not out["already"]:
        await audit_log(db, "acc_day", "post", user.id, user.full_name, None, {"day": str(day), "records": out["records"]})
    await db.commit()
    return out


@router.put("/missing-days", status_code=204)
async def days_by_hand(data: DaysIn, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("accounting:settings"))):
    """The shop entered these days itself: they aren't offered again."""
    from app.platform.audit.service import log as audit_log

    await company_scope(db, user)
    if said := await catch_up.say_by_hand(db, user.tenant_id, data.days, user.id):
        await audit_log(db, "acc_day", "by_hand", user.id, user.full_name, None, {"days": [str(d) for d in said]})
    await db.commit()


@router.put("/missing-days/back", status_code=204)
async def days_back(data: DaysIn, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("accounting:settings"))):
    """Put days said to be entered by hand back on the list."""
    from app.platform.audit.service import log as audit_log

    await company_scope(db, user)
    if back := await catch_up.take_back(db, user.tenant_id, data.days):
        await audit_log(db, "acc_day", "back", user.id, user.full_name, None, {"days": [str(d) for d in back]})
    await db.commit()


@router.get("/opening/preview")
async def opening_preview(on: date | None = Query(None, alias="date"), db: AsyncSession = Depends(get_db),
                          user: User = Depends(require_perm("accounting:view"))):
    """The opening entry's lines and totals from today's balances, without posting anything."""
    await company_scope(db, user)
    out = await opening.preview(db, user.tenant_id, on or posting.today())
    await db.commit()
    return out


@router.post("/opening", status_code=201)
async def post_opening(data: OpeningCreate, db: AsyncSession = Depends(get_db),
                       user: User = Depends(require_perm("accounting:settings"))):
    """Post the workspace's opening entry (once, unless reversed) and record the start date."""
    out = await opening.create(db, user.tenant_id, data.date or posting.today(), user.id)
    await db.commit()
    return out


@router.post("/year-end")
async def year_end(year: int = Query(..., ge=2000, le=2200), db: AsyncSession = Depends(get_db),
                   user: User = Depends(require_perm("accounting:close"))):
    """Post the closing entry of a fiscal year whose months are all closed (D7). Once per year."""
    out = await closing.close_year(db, user.tenant_id, year, user.id)
    await db.commit()
    return out


@router.post("/year-end/reverse")
async def year_end_reverse(year: int = Query(..., ge=2000, le=2200), db: AsyncSession = Depends(get_db),
                           user: User = Depends(require_perm("accounting:close"))):
    out = await closing.reverse_year(db, user.tenant_id, year, user.id)
    await db.commit()
    return out
