"""What a shop's website may do with a medicine, by the product's own fields (`extra`; the pharmacy variant adds them):
a controlled one is never on the site, one sold by prescription is shown and never ordered.

QA, 29 December 2026: a pharmacy's site sold Tramadol to a visitor, and the register of controlled medicines stayed empty.
The fields count whatever the shop's activity, and anything but a clear "no" counts as yes.
"""
from uuid import UUID

from sqlalchemy import and_, exists, func, not_, select

from app.activities.general.modules.inventory.models.product import Product

CONTROLLED, PRESCRIPTION = "is_controlled", "requires_prescription"


def _said(key: str):
    return func.lower(func.coalesce(Product.extra[key].astext, "false")).not_in(("false", "0", ""))


def controlled():
    return _said(CONTROLLED)


def by_prescription():
    return _said(PRESCRIPTION)


def on_site():
    """The products a visitor can be shown, in every list, search, address and sitemap: active, not controlled, and not
    the item of a service, which the site shows once, with the services."""
    return and_(Product.is_active.is_(True), not_(controlled()), Product.offering_id.is_(None))


def only_controlled(tenant_id, kept_in, group_id):
    """Whether a category (`kept_in`: the product's column that names it) holds controlled medicines and nothing a visitor
    can be shown: it has no page and no link on the site. An empty one keeps both, as ever."""
    def holds(which):
        return exists().where(Product.tenant_id == tenant_id, kept_in == group_id, which)

    return and_(holds(and_(Product.is_active.is_(True), controlled())), not_(holds(on_site())))


async def prescription_only(db, tenant_id, ids) -> set[str]:
    """Those of `ids` that a visitor can't order."""
    wanted = set()
    for i in ids:
        try:
            wanted.add(UUID(str(i)))
        except ValueError:
            continue
    if not wanted:
        return set()
    rows = await db.execute(select(Product.id).where(Product.tenant_id == tenant_id, Product.id.in_(wanted), controlled() | by_prescription()))
    return {str(i) for i in rows.scalars()}


async def mark_page(db, tenant_id, tree: dict) -> None:
    """On a finished page's tree: every button that would order a prescription medicine says so instead (render.py)."""
    buttons = []

    def collect(node):
        if node.get("type") == "add_to_cart":
            buttons.append(node)
        for child in node.get("children") or []:
            collect(child)

    def products(node):
        return {c["product"] for c in (node.get("content") or {}).values() if isinstance(c, dict) and isinstance(c.get("product"), str)}

    collect(tree)
    marked = await prescription_only(db, tenant_id, set().union(*map(products, buttons))) if buttons else set()
    for node in buttons:
        if products(node) & marked:
            node["settings"] = {**(node.get("settings") or {}), "by_prescription": True}
