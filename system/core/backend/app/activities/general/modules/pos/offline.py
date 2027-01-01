"""What the till keeps on its device to go on selling when the connection drops.

The till then sells at the prices of its last sync. A price may change before the sale reaches the
server, and the goods are already gone; so every price is handed out signed with the time it was
given (an "offer"), and a sale made at it within OFFER_DAYS is taken at it. Nothing the till says about
prices is trusted without that signature (SAL-1).

What it made then reaches the server later, with the till's own time (its clock, corrected by the server's
at the last sync). `within` says whether such a time can be true.
"""
import base64
import hashlib
import hmac
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import keys
from app.platform.tenancy.context import bound_tenant_id

OFFER_DAYS = 7
# Something sent within LATE of being made is dated by the server.
LATE = timedelta(minutes=1)
# How far a till's corrected clock may still be off: a time this close outside a limit is moved to it.
SLACK = timedelta(minutes=5)
# A till syncs every 5 minutes while it is on screen. Not heard from for this long, it may hold sales it couldn't send.
AWAY = timedelta(minutes=10)


def within(claimed: datetime | None, first: datetime | None, now: datetime) -> datetime | None:
    """The till's time for something made without a connection, when it can be true: not in the future, not
    before `first` and not older than the prices the till may still sell at. None: it is dated now."""
    first = max(filter(None, (first, now - timedelta(days=OFFER_DAYS))))
    if claimed is None or now - claimed <= LATE or claimed < first - SLACK:
        return None
    return max(claimed, first)


def _sign(product_id, retail: Decimal, wholesale: Decimal, at: str, price_from: bool = False) -> str:
    message = f"{bound_tenant_id()}|{product_id}|{retail:.2f}|{wholesale:.2f}|{at}" + ("|from" if price_from else "")
    return base64.urlsafe_b64encode(hmac.new(keys.derive(keys.TILL_OFFER), message.encode(), hashlib.sha256).digest()[:16]).rstrip(b"=").decode()


def _given(item):
    """The line's offer when this workspace's server did give it, and whether its price was where a service starts from, which
    the signature says and not the till; else None."""
    offer = getattr(item, "offer", None)
    if offer is not None:
        sold = f"{item.product_id}:small" if getattr(item, "small", False) else item.product_id
        for price_from in (False, True):
            if hmac.compare_digest(offer.sig, _sign(sold, offer.retail, offer.wholesale, offer.at, price_from)):
                return offer, price_from
    return None


def saved_at(sale) -> datetime | None:
    """When a till saved this sale without a connection, as far as it can be proven; None when it can't, or when
    the sale wasn't saved. The device says how long ago (so its clock may be wrong), and that alone could be made
    up: the signed offers show when it last had a connection, and the sale is never taken as older than that."""
    ago = getattr(sale, "saved_seconds_ago", None)
    synced = [datetime.fromisoformat(offer.at) for offer, _ in filter(None, map(_given, sale.items))]
    if ago is None or not synced:
        return None
    return max(datetime.now(UTC) - timedelta(seconds=ago), *synced)


def waited(kept_at: datetime | None) -> bool:
    """Whether a sale is proven (`saved_at`) to have waited on a till: its goods are gone and its money is in the drawer."""
    return kept_at is not None and datetime.now(UTC) - kept_at > LATE


async def till_takes(db: AsyncSession, made_at: datetime | None = None) -> None:
    """Refuses while the till is off, except what was made before it was turned off (`made_at`, which the caller has to
    prove): that is taken for LATE_DAYS after, as at a plan's end (plan_gating.py)."""
    from app.framework.activation import get_active_modules
    from app.framework.composition import off_since
    from app.framework.events import ModuleOff
    from app.platform.billing.services.plan_gating import LATE_DAYS

    if "pos" in await get_active_modules(db):
        return
    off = await off_since(db, "pos")
    if made_at is None or off is None or made_at > off or datetime.now(UTC) > off + timedelta(days=LATE_DAYS):
        raise ModuleOff("pos", "البيع محتاجها", "selling needs it")


def given_price(item, wholesale_mode: bool) -> Decimal | None:
    """The price this workspace's server gave the till for the line's product, however long ago, or None: no
    offer, or one it never gave."""
    given = _given(item)
    if given is None:
        return None
    offer, _ = given
    return offer.wholesale if wholesale_mode and offer.wholesale > 0 else offer.retail


def offered_price(item, wholesale_mode: bool) -> Decimal | None:
    """`given_price` while the till may still sell at it: for OFFER_DAYS."""
    price = given_price(item, wholesale_mode)
    if price is None or datetime.now(UTC) - datetime.fromisoformat(item.offer.at) > timedelta(days=OFFER_DAYS):
        return None
    return price


def given_start(item, wholesale_mode: bool) -> Decimal | None:
    """`given_price` when it was where a service starts from, else None."""
    given = _given(item)
    return given_price(item, wholesale_mode) if given and given[1] else None


async def catalogue(db: AsyncSession, user, warehouse_id: uuid.UUID) -> dict:
    """The branch's active products as the till sells them, and the rules it needs to say no in time:
    `stock_checked` (selling below the stock would be refused) and the weighing-scale label format. The stock is what
    can be sold of it, the expired, the held and the controlled without a batch apart (`undated_qty`: what of it has no
    expiry date). Where stock is kept in batches nobody sells past them, whatever
    they may do elsewhere, nor what is in none: it is all checked, a product not counted yet included."""
    from app.activities.general.modules.inventory.services.stock import not_for_sale, sold_undated
    from app.activities.general.modules.sales.services.checks import negative_stock_allowed
    from app.framework import variants
    from app.framework.fields import masker
    from app.framework.hooks import workspace_activity

    at = datetime.now(UTC).isoformat(timespec="seconds")
    mask = await masker(db, "product", user)
    activity = await workspace_activity(db)
    unsold = await not_for_sale(db, warehouse_id=warehouse_id, activity_id=activity)
    undated = await sold_undated(db, warehouse_id=warehouse_id, activity_id=activity)
    batches, none = unsold is not None, dict.fromkeys(("expired", "held", "needs_date"), Decimal(0))
    rows = (await db.execute(text("""
        SELECT p.id, p.name, p.barcode, p.code, p.unit, p.image_url, p.tax_code, p.extra, p.kind, p.price_from,
               COALESCE(p.retail_price, 0) AS retail_price, COALESCE(p.wholesale_price, 0) AS wholesale_price,
               s.product_id IS NOT NULL OR (:batches AND p.kind <> 'service') AS tracked, COALESCE(b.qty, 0) AS current_qty,
               (SELECT json_agg(c.barcode) FROM product_barcodes c WHERE c.product_id = p.id) AS barcodes
          FROM products p
          LEFT JOIN stock_balances b ON b.product_id = p.id AND b.warehouse_id = :w AND b.tenant_id = p.tenant_id
          LEFT JOIN warehouse_product_status s ON s.product_id = p.id AND s.warehouse_id = :w AND s.status = 'tracked'
         WHERE p.tenant_id = :t AND p.is_active
         ORDER BY NULLIF(p.code, '') NULLS LAST, p.name"""), {"t": bound_tenant_id(), "w": warehouse_id, "batches": batches})).mappings()
    return {
        "at": at,
        "warehouse_id": str(warehouse_id),
        "stock_checked": batches or not await negative_stock_allowed(db, user),
        "scale": variants.setting("pos", "scale_barcode", activity, None),
        "products": [{**r, "id": str(r["id"]), "extra": mask(r["extra"]), "barcodes": r["barcodes"] or [],
                      "retail_price": str(r["retail_price"]), "wholesale_price": str(r["wholesale_price"]),
                      "current_qty": str(r["current_qty"] - sum(cut.values())),
                      **{f"{why}_qty": str(n) for why, n in cut.items()}, "undated_qty": str(undated.get((r["id"], warehouse_id), 0)),
                      "offer_sig": _sign(r["id"], r["retail_price"], r["wholesale_price"], at, r["price_from"])}
                     for r in rows for cut in [(unsold or {}).get((r["id"], warehouse_id), none)]],
    }


async def till_seen(db: AsyncSession, user, warehouse_id: uuid.UUID, at: str) -> None:
    """The till of the user's open shift synced now: whoever closes the shift from another device is told when it
    last did (`away_since`). A shift a sale is holding right now is skipped, not waited for."""
    await db.execute(text("""
        UPDATE shifts SET till_seen_at = :at WHERE id = (
            SELECT id FROM shifts WHERE tenant_id = :t AND cashier_id = :u AND warehouse_id = :w AND status = 'open'
               FOR UPDATE SKIP LOCKED)"""),
        {"at": datetime.fromisoformat(at), "t": bound_tenant_id(), "u": user.id, "w": warehouse_id})
    await db.commit()


def away_since(shift, stopped: bool = False) -> datetime | None:
    """When the till of an open shift was last heard from, if that is too long ago to be sure it sent everything,
    or its cashier can't sign in any more (`stopped`): it won't be heard from again."""
    seen = shift.till_seen_at
    return seen if shift.closed_at is None and seen and (stopped or datetime.now(UTC) - seen > AWAY) else None
