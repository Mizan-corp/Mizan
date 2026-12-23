"""What a page reads from business data.

Most readers say so with a `bindings`, `card` or `repeat` payload. The two Help Desk
blocks do not: the services catalogue and the request form read the module's own website
publication (the merchant's consent list, `helpdesk.services`) and carry no binding at
all. Without a rule that names them, such a page looks static to every gate that asks
whether it reads business data, and the gates disagree with the renderer, which happily
serves the offerings when the activation allows connected data.

That disagreement is what stopped a visitor from asking for a service: the page was
refused connected-data access ("This page reads no business data"), so the visitor
render fell back to its sample rows and the request dropdown could not name anything.

Kept free of framework imports so the rule can be tested on its own.
"""

BOUND_KEYS = ("bindings", "card", "repeat")

# Blocks that read the Help Desk catalogue without a binding payload.
SERVICE_BLOCKS = {"services_catalog": "helpdesk.services", "service_request": "helpdesk.services"}

# Blocks that read the shop's consented catalogue without a binding payload: the
# cart and the checkout re-price every line through the same consent-checked
# reader the product page uses, so a page carrying only these reads business
# data. Without this the page could never be granted connected-data access and
# the cart block rendered its empty state for every visitor, forever.
COMMERCE_BLOCKS = {"cart": "inventory.products", "checkout": "inventory.products",
                   # The shop's blocks (ADR-020 P2-D3) read the same consented catalogue.
                   "product_listing": "inventory.products", "product_detail": "inventory.products",
                   "product_rail": "inventory.products", "category_tiles": "inventory.products"}


def has_data_reads(node) -> bool:
    """True when the tree reads business data at all."""
    if isinstance(node, dict):
        if any(key in node for key in BOUND_KEYS):
            return True
        if node.get("type") in SERVICE_BLOCKS or node.get("type") in COMMERCE_BLOCKS:
            return True
        return any(has_data_reads(value) for value in node.values())
    if isinstance(node, list):
        return any(has_data_reads(value) for value in node)
    return False


def data_read_sources(tree) -> list[str]:
    """The sorted module.source pairs a tree reads, from scalar bindings, item
    bindings, repeat plans, card plans and the Help Desk service blocks, in every
    language. Defensive shape handling: anything unrecognized simply yields no pair;
    validation of the binding itself happens in check_bound_tree / the resolve
    dry-run."""
    found: set[str] = set()

    def collect(payload) -> None:
        if isinstance(payload, dict):
            module, source = payload.get("module"), payload.get("source")
            if isinstance(module, str) and isinstance(source, str):
                found.add(f"{module}.{source}")

    def visit(node) -> None:
        if isinstance(node, dict):
            source = (SERVICE_BLOCKS.get(node.get("type")) or COMMERCE_BLOCKS.get(node.get("type"))) if isinstance(node.get("type"), str) else None
            if source:
                found.add(source)
            bindings = node.get("bindings")
            if isinstance(bindings, dict):
                content = bindings.get("content")
                if isinstance(content, dict):
                    for fields in content.values():
                        if isinstance(fields, dict):
                            for binding in fields.values():
                                collect(binding)
            for key in ("repeat", "card"):
                payload = node.get(key)
                if isinstance(payload, dict):
                    collect(payload)
                    content = payload.get("content")
                    if isinstance(content, dict):
                        for plan in content.values():
                            collect(plan)
            for value in node.values():
                visit(value)
        elif isinstance(node, list):
            for value in node:
                visit(value)

    visit(tree)
    return sorted(found)
