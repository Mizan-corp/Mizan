"""The sample data of a workspace (rows marked `is_demo`, written by framework/demo.py): what is
there, and taking it out once the owner has started working.

`plan()` decides everything and writes nothing; `remove()` locks the workspace, plans again and
carries out that plan in the caller's transaction, so what the owner was shown is what goes.

What the owner used stays, and stops being a sample:
- a sample record that any record of the owner's points at (a sale, a purchase, a stock movement, a
  payment, a website order, any module's table: the database's own columns are searched, so a table
  added later counts too), or that the owner edited;
- a sample sale the owner returned from, or collected on, with everything on it;
- the main branch and the main safe, always: the shop sells from one and is paid into the other.

Stock and cash keep only what is the owner's, to the unit:
- stock: the product's movements are replayed with each branch's sample goods apart from the owner's
  (`own_stock`). Goods leave the owner's first; sample goods moved to another branch are still sample
  goods, and a return puts back what the sale took;
- cash: the sample opening balance comes out of the safe and out of its statement.
Where the owner sold or spent more than was really there, the shortfall is written as an adjustment
the owner can see, never as a negative balance.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

ZERO = Decimal("0")
IN_TYPES = ("opening_stock", "purchase", "return_in", "adjustment_in", "transfer_in")
STOCK_NOTE = "بضاعة تجريبية اتباعت أو خرجت قبل تسجيل رصيد حقيقي (مسح البيانات التجريبية)"
CASH_NOTE = "مبالغ اتصرفت من رصيد تجريبي (مسح البيانات التجريبية)"
LEDGER_STARTED = ("المحاسبة بدأت بقيد افتتاحي فيه أرصدة البيانات التجريبية. اعكس القيد الافتتاحي من شاشة المحاسبة، "
                  "وامسح البيانات التجريبية، وبعدها سجّل القيد الافتتاحي من جديد.")
LEDGER_STARTED_EN = ("Accounting started from an opening entry that includes the sample balances. Reverse the opening entry "
                     "in Accounting, remove the sample data, then post the opening entry again.")

# A sample record's own parts and settings: rows here don't mean the owner used it.
_PARTS = {
    "products": {"stock_balances", "warehouse_product_status", "batches_lots", "site_customer_wishlist_items", "site_carts"},
    "customers": set(),
    "suppliers": set(),
    "warehouses": {"stock_balances", "warehouse_product_status", "batches_lots", "user_warehouses", "users"},
    "payment_wallets": set(),
    "sales": {"sale_items", "sale_payments"},
}
_COLUMN = {"products": "product_id", "customers": "customer_id", "suppliers": "supplier_id",
           "warehouses": "warehouse_id", "payment_wallets": "wallet_id", "sales": "sale_id"}
# Tables whose customer_id is a website account (site_customers), not a customer of the shop.
_OTHER_CUSTOMERS = ("site_%", "storefront_%")


@dataclass
class Plan:
    """Ids to delete and to keep, per table, and what the owner's own stock and cash come to."""
    remove: dict[str, set[uuid.UUID]] = field(default_factory=dict)
    keep: dict[str, set[uuid.UUID]] = field(default_factory=dict)
    stock: dict[tuple[uuid.UUID, uuid.UUID], Decimal] = field(default_factory=dict)  # (product, branch) -> the owner's
    cash: dict[uuid.UUID, tuple[Decimal, Decimal]] = field(default_factory=dict)     # safe -> (sample opening, the owner's)
    owed: dict[uuid.UUID, Decimal] = field(default_factory=dict)                     # kept customer -> sample debt on it
    blocked: str | None = None
    blocked_en: str | None = None

    @property
    def token(self) -> str:
        """Changes when what would be removed, or kept, changes."""
        body = {k: {t: sorted(map(str, ids)) for t, ids in getattr(self, k).items()} for k in ("remove", "keep")}
        body["stock"] = sorted((str(p), str(w), str(q)) for (p, w), q in self.stock.items())
        body["cash"] = sorted((str(s), str(a), str(b)) for s, (a, b) in self.cash.items())
        return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:32]

    def counts(self, which: str) -> dict[str, int]:
        return {t: len(ids) for t, ids in getattr(self, which).items() if ids}

    @property
    def empty(self) -> bool:
        return not any(self.remove.values()) and not any(self.keep.values())


async def _ids(db: AsyncSession, sql: str, **params) -> set[uuid.UUID]:
    return set((await db.execute(text(sql), params)).scalars().all())


async def _references(db: AsyncSession, table: str) -> list[tuple[str, str, bool, bool]]:
    """Every column of the database that points at `table`: by a foreign key, or by its usual name.
    (table, column, has tenant_id, has is_demo)"""
    rows = (await db.execute(text("""
        WITH cols AS (
            SELECT c.conrelid::regclass::text AS t, a.attname::text AS col
            FROM pg_constraint c JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = c.conkey[1]
            WHERE c.contype = 'f' AND c.confrelid = to_regclass('public.' || :target) AND array_length(c.conkey, 1) = 1
            UNION
            SELECT table_name::text, column_name::text FROM information_schema.columns
            WHERE table_schema = 'public' AND column_name = :col AND udt_name = 'uuid'
              AND NOT (:target = 'customers' AND table_name LIKE ANY(:others)))
        SELECT cols.t, cols.col,
               EXISTS (SELECT 1 FROM information_schema.columns i WHERE i.table_schema = 'public' AND i.table_name = cols.t AND i.column_name = 'tenant_id') AS tenant,
               EXISTS (SELECT 1 FROM information_schema.columns i WHERE i.table_schema = 'public' AND i.table_name = cols.t AND i.column_name = 'is_demo') AS demo
        FROM cols JOIN pg_class k ON k.oid = to_regclass('public.' || quote_ident(cols.t)) AND k.relkind IN ('r', 'p')
        ORDER BY 1, 2
    """), {"target": table, "col": _COLUMN[table], "others": list(_OTHER_CUSTOMERS)})).all()
    return [(r.t, r.col, r.tenant, r.demo) for r in rows if r.t not in _PARTS[table]]


async def _used(db: AsyncSession, tid: uuid.UUID, table: str, ids: set[uuid.UUID], kept_sales: set[uuid.UUID],
                gone_sales: set[uuid.UUID]) -> set[uuid.UUID]:
    """Those of the sample `ids` that a record of the owner's, or a sample sale that stays, points at."""
    if not ids:
        return set()
    used: set[uuid.UUID] = set()
    for t, col, tenant, demo in await _references(db, table):
        where = [f'"{col}" = ANY(:ids)']
        if tenant:
            where.append("tenant_id = :t")
        if t == "sale_items":
            where.append("(NOT is_demo OR sale_id = ANY(:kept))")
        elif t == "sales":
            where.append("(NOT is_demo OR id = ANY(:kept))")
        elif demo:
            where.append("NOT is_demo")
        if t == "stock_movements":
            # The stock a cancelled sample sale put back goes with that sale.
            where.append("(sale_id IS NULL OR NOT sale_id = ANY(:gone))")
        used |= await _ids(db, f'SELECT DISTINCT "{col}" FROM "{t}" WHERE {" AND ".join(where)}',  # noqa: S608
                           ids=list(ids), t=tid, kept=list(kept_sales), gone=list(gone_sales))
        if used >= ids:
            break
    return used


async def _used_sales(db: AsyncSession, tid: uuid.UUID, ids: set[uuid.UUID]) -> set[uuid.UUID]:
    """Sample sales the owner did something with: returned from them, collected on them, or used them in
    another module. Cancelling one only closes the sample."""
    if not ids:
        return set()
    used = await _ids(db, "SELECT id FROM sales WHERE tenant_id = :t AND id = ANY(:ids) AND is_credit AND COALESCE(paid_amount, 0) > 0",
                      t=tid, ids=list(ids))
    used |= await _ids(db, "SELECT return_of FROM sales WHERE tenant_id = :t AND return_of = ANY(:ids) AND NOT is_demo",
                       t=tid, ids=list(ids))
    used |= await _ids(db, "SELECT sale_id FROM sale_payments WHERE tenant_id = :t AND sale_id = ANY(:ids) AND NOT is_demo",
                       t=tid, ids=list(ids))
    for t, col, tenant, demo in await _references(db, "sales"):
        if t in ("sales", "stock_movements"):
            continue
        extra = (" AND tenant_id = :t" if tenant else "") + (" AND NOT is_demo" if demo else "")
        used |= await _ids(db, f'SELECT DISTINCT "{col}" FROM "{t}" WHERE "{col}" = ANY(:ids){extra}', ids=list(ids), t=tid)  # noqa: S608
    return used


async def _edited(db: AsyncSession, tid: uuid.UUID, samples: dict[str, set[uuid.UUID]]) -> dict[str, set[uuid.UUID]]:
    """Sample records the owner changed by hand and made their own."""
    from app.activities.general.modules.contacts.seed import CUSTOMER_NAMES, SUPPLIER_NAMES
    from app.activities.general.modules.finance.seed import WALLET_NAMES
    from app.activities.general.modules.inventory.seed import BRANCH_NAMES

    out = {"products": samples["products"] & await _ids(
        db, "SELECT DISTINCT entity_id FROM audit_log WHERE tenant_id = :t AND entity_type = 'product'"
            " AND action_type <> 'inventory_discrepancy'", t=tid)}
    for table, names in (("customers", CUSTOMER_NAMES), ("suppliers", SUPPLIER_NAMES)):
        out[table] = await _ids(db, f"SELECT id FROM {table} WHERE tenant_id = :t AND is_demo AND (NOT name = ANY(:n)"  # noqa: S608
                                    " OR COALESCE(address, '') <> '' OR COALESCE(email, '') <> '')", t=tid, n=names)
    out["warehouses"] = await _ids(db, "SELECT id FROM warehouses WHERE tenant_id = :t AND is_demo AND NOT name = ANY(:n)",
                                   t=tid, n=BRANCH_NAMES)
    out["payment_wallets"] = await _ids(db, "SELECT id FROM payment_wallets WHERE tenant_id = :t AND is_demo"
                                            " AND (NOT name = ANY(:n) OR COALESCE(phone, '') <> '')", t=tid, n=WALLET_NAMES)
    return out


def replay(movements, opening: dict, sample_sales: set, returns_of: dict) -> dict:
    """The owner's own stock of one product per branch, from its movements in order.

    `opening`: the sample quantity each branch started with. `sample_sales`: sample sales, whose goods
    never were. `returns_of`: return document -> the sale it returns from."""
    own: dict = defaultdict(lambda: ZERO)
    sample: dict = defaultdict(lambda: ZERO, {w: Decimal(q) for w, q in opening.items()})
    taken: dict = defaultdict(lambda: [ZERO, ZERO])  # document -> [owner's, sample] goods it took and still holds

    def leave(w, qty):
        mine = min(max(own[w], ZERO), qty)
        own[w] -= mine
        sample[w] -= qty - mine
        return mine, qty - mine

    for m in movements:
        kind, w, qty = str(m.kind), m.warehouse_id, Decimal(m.qty)
        doc = returns_of.get(m.ref_id, m.ref_id)
        if kind == "adjustment_out":
            # A count found less on the shelf than the screen said: what is left is what is really there.
            own[w], sample[w] = own[w] + sample[w] - qty, ZERO
        elif kind == "transfer_in" or kind == "return_in":
            if doc in sample_sales or m.sale_id in sample_sales:
                sample[w] += qty
                continue
            mine = min(taken[doc][0], qty)
            if not any(taken[doc]):
                mine = qty  # no record of what it took: the goods are in the shop
            theirs = qty - mine
            taken[doc][0] -= min(taken[doc][0], mine)
            taken[doc][1] -= min(taken[doc][1], theirs)
            own[w] += mine
            sample[w] += theirs
        elif kind in IN_TYPES:
            own[w] += qty
        else:
            mine, theirs = leave(w, qty)
            if m.ref_id is not None:
                taken[doc][0] += mine
                taken[doc][1] += theirs
    # Below zero only where the shop lets stock go negative, past the sample goods too.
    return {w: own[w] + min(sample[w], ZERO) for w in set(own) | set(sample)}


async def own_stock(db: AsyncSession, tid: uuid.UUID, products: set[uuid.UUID],
                    sample_sales: set[uuid.UUID]) -> dict[tuple[uuid.UUID, uuid.UUID], Decimal]:
    if not products:
        return {}
    p = {"t": tid, "ids": list(products), "ins": list(IN_TYPES)}
    # Within one moment, goods leave a branch before they reach the other.
    moves = (await db.execute(text("""
        SELECT product_id, warehouse_id, movement_type::text AS kind, qty, ref_id, sale_id FROM stock_movements
        WHERE tenant_id = :t AND product_id = ANY(:ids)
        ORDER BY created_at, movement_type::text = ANY(:ins), id"""), p)).all()
    now = {(r.product_id, r.warehouse_id): Decimal(r.qty) for r in (await db.execute(text(
        "SELECT product_id, warehouse_id, qty FROM stock_balances WHERE tenant_id = :t AND product_id = ANY(:ids)"), p)).all()}
    returns = dict((await db.execute(text(
        "SELECT id, return_of FROM sales WHERE tenant_id = :t AND return_of IS NOT NULL"), p)).all())
    by_product, opening = defaultdict(list), dict(now)
    for m in moves:
        by_product[m.product_id].append(m)
        key = (m.product_id, m.warehouse_id)
        opening[key] = opening.get(key, ZERO) - (Decimal(m.qty) if m.kind in IN_TYPES else -Decimal(m.qty))
    out = {}
    for pid in products:
        mine = replay(by_product[pid], {w: q for (i, w), q in opening.items() if i == pid}, sample_sales, returns)
        out.update({(pid, w): q for w, q in mine.items()})
    return out


async def has_samples(db: AsyncSession, tid: uuid.UUID) -> dict[str, int]:
    """How many sample sales, products and customers there are (the bar's line); all zero when none."""
    row = (await db.execute(text(
        "SELECT (SELECT count(*) FROM sales WHERE tenant_id = :t AND is_demo) AS sales,"
        " (SELECT count(*) FROM products WHERE tenant_id = :t AND is_demo) AS products,"
        " (SELECT count(*) FROM customers WHERE tenant_id = :t AND is_demo) AS customers"), {"t": tid})).one()
    return dict(row._mapping)


async def plan(db: AsyncSession, tid: uuid.UUID) -> Plan:
    """What removing the sample data would do now. Writes nothing."""
    out = Plan()
    tables = ("sales", "products", "customers", "suppliers", "warehouses", "payment_wallets", "safes")
    samples = {t: await _ids(db, f"SELECT id FROM {t} WHERE tenant_id = :t AND is_demo", t=tid) for t in tables}  # noqa: S608
    if not any(samples.values()):
        return out
    entry = await db.scalar(text("SELECT to_regclass('public.acc_entries')"))
    if entry is not None:
        from app.activities.general.modules.accounting.services import opening, posting

        if (await posting.active_source(db, tid, opening.SOURCE, "opening", opening.SOURCE))[0] is not None:
            out.blocked, out.blocked_en = LEDGER_STARTED, LEDGER_STARTED_EN

    kept_sales = await _used_sales(db, tid, samples["sales"])
    gone_sales = samples["sales"] - kept_sales
    out.keep["sales"], out.remove["sales"] = kept_sales, gone_sales
    edited = await _edited(db, tid, samples)
    for t in ("products", "customers", "suppliers", "warehouses", "payment_wallets"):
        kept = (await _used(db, tid, t, samples[t], kept_sales, gone_sales) | edited[t]) & samples[t]
        out.keep[t], out.remove[t] = kept, samples[t] - kept

    # The shop keeps a branch to sell from: the one it always had.
    main = await db.scalar(text("SELECT id FROM warehouses WHERE tenant_id = :t ORDER BY is_demo, (code <> 'WH1'), created_at, code LIMIT 1"),
                           {"t": tid})
    if main in out.remove["warehouses"]:
        out.remove["warehouses"].discard(main)
        out.keep["warehouses"].add(main)

    out.stock = await own_stock(db, tid, out.keep["products"], samples["sales"])
    # A branch whose shelves hold the owner's goods stays.
    for (_, w), qty in out.stock.items():
        if qty and w in out.remove["warehouses"]:
            out.remove["warehouses"].discard(w)
            out.keep["warehouses"].add(w)

    for t, child, col in (("subcategories", "products", "subcategory_id"), ("categories", "products", "category_id")):
        ids = await _ids(db, f"SELECT id FROM {t} WHERE tenant_id = :t AND is_demo", t=tid)  # noqa: S608
        kept = await _ids(db, f"SELECT DISTINCT {col} FROM {child} WHERE tenant_id = :t AND {col} = ANY(:ids)"  # noqa: S608
                              " AND NOT id = ANY(:gone)", t=tid, ids=list(ids), gone=list(out.remove["products"]))
        if t == "categories":
            kept |= await _ids(db, "SELECT DISTINCT category_id FROM subcategories WHERE tenant_id = :t AND category_id = ANY(:ids)"
                                   " AND NOT id = ANY(:gone)", t=tid, ids=list(ids), gone=list(out.remove["subcategories"]))
        out.keep[t], out.remove[t] = kept, ids - kept

    # The safe stays (a shop has one from its first day), with the owner's cash only.
    out.keep["safes"], out.remove["safes"] = samples["safes"], set()
    for r in (await db.execute(text("""
            SELECT s.id, s.balance, COALESCE(SUM(CASE x.tx_type WHEN 'deposit' THEN x.amount ELSE -x.amount END), 0) AS moved
            FROM safes s LEFT JOIN safe_transactions x ON x.safe_id = s.id
            WHERE s.tenant_id = :t AND s.is_demo GROUP BY s.id"""), {"t": tid})).all():
        out.cash[r.id] = (Decimal(r.balance) - Decimal(r.moved), Decimal(r.moved))

    if out.keep["customers"]:
        out.owed = dict((await db.execute(text("""
            SELECT c.id, SUM(GREATEST(s.net_total - COALESCE(s.returns_total, 0) - COALESCE(s.paid_amount, 0), 0))
            FROM customers c JOIN sales s ON s.customer_id = c.id AND s.tenant_id = c.tenant_id
            WHERE c.tenant_id = :t AND c.id = ANY(:ids) AND s.id = ANY(:gone) AND s.is_credit AND s.status::text = 'confirmed'
              AND c.extra ? 'sample_balance'
            GROUP BY c.id"""), {"t": tid, "ids": list(out.keep["customers"]), "gone": list(gone_sales)})).all())
    return out


async def lock(db: AsyncSession, tid: uuid.UUID) -> None:
    """Nothing new is recorded in the workspace until this transaction ends: every record points at
    its tenant row, so its insert waits for this lock."""
    await db.execute(text("SELECT id FROM tenants WHERE id = :t FOR UPDATE"), {"t": tid})


async def remove(db: AsyncSession, tid: uuid.UUID, p: Plan, user) -> None:
    """Carry out a plan made under `lock`. The caller commits."""
    from app.activities.general.modules.inventory.services.stock import recompute_avg_cost, settle_own_stock

    async def run(sql: str, **params) -> int:
        return (await db.execute(text(sql), {"t": tid, **params})).rowcount

    async def drop(table: str) -> None:
        ids = list(p.remove.get(table) or ())
        if ids and (n := await run(f"DELETE FROM {table} WHERE tenant_id = :t AND id = ANY(:ids)", ids=ids)) != len(ids):  # noqa: S608
            raise RuntimeError(f"sample data: {n} of {len(ids)} rows of {table} removed")

    gone = list(p.remove["sales"])
    await run("DELETE FROM stock_movements WHERE tenant_id = :t AND sale_id = ANY(:ids)", ids=gone)
    await drop("sales")
    for cid, amount in p.owed.items():
        await run("UPDATE customers SET balance = COALESCE(balance, 0) - :a WHERE tenant_id = :t AND id = :id", a=amount, id=cid)
    await run("UPDATE customers SET extra = extra - 'sample_balance' WHERE tenant_id = :t AND extra ? 'sample_balance'")

    for (pid, wid), qty in p.stock.items():
        await settle_own_stock(db, pid, wid, qty, note=STOCK_NOTE, user_id=user.id)
    for pid in p.keep["products"]:
        await recompute_avg_cost(db, pid)

    for table in ("products", "subcategories", "categories", "customers", "suppliers", "payment_wallets"):
        await drop(table)
    if p.remove["warehouses"]:
        # Staff who worked only in a sample branch go to the shop's own.
        await run("""INSERT INTO user_warehouses (user_id, warehouse_id)
                     SELECT DISTINCT uw.user_id, (SELECT w.id FROM warehouses w WHERE w.tenant_id = :t AND NOT w.id = ANY(:ids)
                                                  ORDER BY (w.code <> 'WH1'), w.created_at LIMIT 1)
                     FROM user_warehouses uw WHERE uw.warehouse_id = ANY(:ids)
                       AND NOT EXISTS (SELECT 1 FROM user_warehouses o WHERE o.user_id = uw.user_id AND NOT o.warehouse_id = ANY(:ids))
                     ON CONFLICT DO NOTHING""", ids=list(p.remove["warehouses"]))
        await drop("warehouses")

    from app.activities.general.modules.finance.services import safes

    for sid, (opening, own) in p.cash.items():
        await run("UPDATE safes SET balance = balance - :o WHERE tenant_id = :t AND id = :id", o=opening, id=sid)
        await run("UPDATE safe_transactions SET balance_after = balance_after - :o WHERE tenant_id = :t AND safe_id = :id", o=opening, id=sid)
        if own < 0:
            await safes._post(db, sid, "deposit", -own, CASH_NOTE, user.id)

    for table in ("sales", "sale_items", "sale_payments", "products", "subcategories", "categories", "customers", "suppliers",
                  "warehouses", "payment_wallets", "safes", "stock_balances"):
        await run(f"UPDATE {table} SET is_demo = FALSE WHERE tenant_id = :t AND is_demo")  # noqa: S608
