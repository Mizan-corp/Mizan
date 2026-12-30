"""Every address that reaches a branch's records keeps to the branches its user reads or works in.

The rule is app/platform/permissions/branches.py. This follows each route through the functions it names
(the source, nothing runs) to the SQL and models they read: a route that reaches a table with a
`warehouse_id` and never the rule fails here. One that is right without it goes in OPEN with the reason.
A table with a `warehouse_id` is watched from the day its model is written; COMPANY has the ones anyone may read.

It can't see a rule asked about the wrong record: test_branch_limits.py asks each address as a user of
another branch.
"""
import ast
import re
import typing
from functools import cached_property
from pathlib import Path

from fastapi.routing import APIRoute
from pydantic import BaseModel

import main  # it loads every model
from app.db.base import Base

BACKEND = Path(__file__).resolve().parents[4] / "system" / "core" / "backend"
RULE = {"readable", "must_read", "must_change", "must_work_in"}
METHODS = {"get", "post", "put", "patch", "delete"}

# Tables with a branch that any branch may read, and why.
COMPANY = {
    "stock_balances": "what each branch has is no secret: a transfer or a sale from another branch starts there",
    "warehouse_product_status": "the same: which branch sells a product",
    "clinic_encounters": "a patient's file is one for every branch: whoever treats them reads it (clinic/service.py)",
    "clinic_lab_orders": "one lab may work for every branch, so its queue is whole; the bill goes to the branch that asked",
    "user_warehouses": "who works where; written by whoever may (platform/permissions/rights.py)",
    "safes": "a safe's branch has a question of its own (finance/services/accounts.py), asked wherever somebody names one: below",
    "payment_wallets": "the same",
}
# What asks about a safe or a wallet somebody named. It isn't followed to the rule: asking where the money goes says nothing of
# whose record it is for.
ACCOUNT_RULE = {"must_reach", "offered"}
# Records that reach their branch through another row.
THROUGH = {"archived_documents"}

FINANCE = "the company's vendors and categories: only how many expenses each has"
BOOKS = "the company's books, not one entry: which months and years have entries, are open or closed"
CUSTOMERS = "a customer is the company's: every branch reads what they owe and takes their payment"
PAYROLL = "payroll is the company's: its expense names no branch"
WEBSITE = "website orders name no branch; stock leaves the one the user works in (_stock_warehouse_id)"
ORDER_SALE = ("website orders name no branch: whoever holds `site.orders` reads them all and completes them, which makes this same "
              "invoice, in the branch the goods left. These ask for `sales` as well: stricter than completing one")
REPAIR = ("a repair ticket is the company's, whichever branch its device is in: every branch's desk follows it, answers its customer "
          "and hands the device over. Of a branch's records it shows its own parts and its own invoice; changing its parts asks the rule")
COUNT = "how many invoices the company's plan has left this month: a number"
ETA = "the company's one registration with the tax authority: who runs the workspace (`settings`) fills in every branch"
HOURS = ("the clinic's rooms and its doctors' hours name no branch yet: whoever manages the clinic (`clinic:manage`) sets them. A doctor's bookings "
         "are read in every branch, so he is never in two at once")
# "file:function" -> why it is right without the rule.
OPEN = {
    "accounting/router.py:get_settings": BOOKS,
    "accounting/router.py:update_settings": BOOKS,
    "accounting/router.py:list_periods": BOOKS,
    "accounting/router.py:post_opening": BOOKS,
    "accounting/router.py:year_end": BOOKS,
    "accounting/router.py:year_end_reverse": BOOKS,
    "finance/routes/periods.py:list_periods": BOOKS,
    "finance/routes/periods.py:reopen_period": BOOKS,
    "contacts/routes/parties.py:customer_ledger": CUSTOMERS,
    "contacts/routes/parties.py:customer_open_invoices": CUSTOMERS,
    "contacts/routes/parties.py:add_payment": CUSTOMERS,
    "contacts/routes/parties.py:set_customer_balance": CUSTOMERS,
    "contacts/routes/parties.py:delete_customer": "only whether the customer has invoices",
    "finance/routes/expenses.py:list_vendors": FINANCE,
    "finance/routes/finance.py:delete_category": FINANCE,
    "hr/routes/hr.py:approve_payroll_period": PAYROLL,
    "hr/routes/hr.py:pay_payroll_period": PAYROLL,
    "hr/routes/hr.py:reopen_payroll_period": PAYROLL,
    "inventory/routes/products.py:update_product": "a product and its cost are the company's: a first cost reaches its movements",
    "inventory/routes/branches.py:list_branches": "the company's branches, for `settings`: only whether a drawer is open in each",
    "inventory/routes/stock.py:update_warehouse": "a branch is stopped by `settings`, and not while a drawer is open in it",
    "purchases/routes/suppliers.py:delete_supplier": "only whether the supplier has orders",
    "sales/routes/sales.py:update_sale_item_qty": "always refused",
    "sales/routes/sales.py:delete_sale_item": "always refused",
    "clinic/router.py:record_lab_result": "the lab may be another branch's: the bill is filed in the branch that asked for the test",
    "clinic/router.py:seed_clinic_data": "sample visits, in the shop's first branch",
    "clinic/router.py:delete_patient": "a patient's file is one for every branch, and goes with all its visits: whoever manages the clinic",
    "clinic/routes/scheduling.py:create_room": HOURS,
    "clinic/routes/scheduling.py:update_room": HOURS,
    "clinic/routes/scheduling.py:create_schedule": HOURS,
    "clinic/routes/scheduling.py:update_schedule": HOURS,
    "clinic/routes/scheduling.py:delete_schedule": HOURS,
    "clinic/routes/scheduling.py:list_slots": "when a doctor is busy, in any branch, so they aren't booked in two at once; it names no patient",
    "community/ext_api.py:sales": "an installed app, with a key of its own and the permissions the owner gave it: no user",
    "billing/router.py:get_my_subscription": COUNT,
    "billing/router.py:plan_page": COUNT,
    "notifications/router.py:generate_system_alerts": COUNT,
    "site/orders.py:update_order_status": WEBSITE,
    "sales/routes/orders.py:orders_without_invoice": ORDER_SALE,
    "sales/routes/orders.py:order_recorded_by_hand": ORDER_SALE,
    "sales/routes/orders.py:order_not_recorded_by_hand": ORDER_SALE,
    "repairs/router.py:list_tickets": REPAIR,
    "repairs/router.py:open_tickets": REPAIR,
    "repairs/router.py:get_ticket": REPAIR,
    "repairs/router.py:move_branch": "a device is sent to where others work; " + REPAIR,
    "repairs/router.py:correct_customer": REPAIR,
    "repairs/router.py:ticket_history": REPAIR,
    "repairs/router.py:ticket_messages": REPAIR,
    "repairs/router.py:set_consent": REPAIR,
    "repairs/router.py:ticket_receipt": REPAIR,
    "repairs/router.py:move_ticket": REPAIR,
    "repairs/router.py:cancel_ticket": REPAIR,
    "repairs/router.py:set_price": REPAIR,
    "repairs/router.py:answer_price": REPAIR,
    "repairs/router.py:get_bill": REPAIR,
    "repairs/router.py:ticket_invoice": REPAIR,
    "eta_einvoice/router.py:get_setup": ETA,
    "eta_einvoice/router.py:put_profile": ETA,
    "eta_einvoice/router.py:put_branch": ETA,
    "eta_einvoice/router.py:post_till": ETA,
    "eta_einvoice/router.py:put_till": ETA,
    "eta_einvoice/router.py:delete_till": ETA,
    "eta_einvoice/router.py:put_connection": ETA,
    "eta_einvoice/router.py:delete_connection": ETA,
    "eta_einvoice/router.py:get_codes": "a product's code is the company's: of the sales, only whether any was delivered",
    "eta_einvoice/router.py:put_product_code": ETA,
    "eta_einvoice/router.py:put_category_code": ETA,
    "eta_einvoice/router.py:put_delivery_code": ETA,
    "eta_einvoice/router.py:post_barcodes": ETA,
    "eta_einvoice/router.py:put_unit": ETA,
}


def _tables() -> set[str]:
    named = {t.name for t in Base.metadata.tables.values() if "warehouse_id" in t.c}
    assert COMPANY.keys() <= named, "a table in COMPANY no longer has a branch"
    return (named - COMPANY.keys()) | THROUGH


class Source:
    """The functions of the backend, what each names and which tables it reads."""

    def __init__(self, files: dict[str, str], tables: set[str]):
        self.sql = re.compile(rf"\b(?:FROM|JOIN|UPDATE|INTO)\s+(?:ONLY\s+)?(?:public\.)?({'|'.join(sorted(tables))})\b", re.I)
        self.packages = {n.removesuffix(".__init__") for n in files if n.endswith(".__init__")}
        self.trees = {n.removesuffix(".__init__"): ast.parse(text) for n, text in files.items()}
        self.models, self.functions = {}, {}
        for module, tree in self.trees.items():
            for x in tree.body:
                if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    self.functions[module, x.name] = x
                elif isinstance(x, ast.ClassDef):
                    for y in x.body:
                        if isinstance(y, ast.Assign) and ast.unparse(y.targets[0]) == "__tablename__" and ast.literal_eval(y.value) in tables:
                            self.models[module, x.name] = ast.literal_eval(y.value)

    @cached_property
    def imports(self) -> dict[str, dict[str, tuple[str, str | None]]]:
        out = {}
        for module, tree in self.trees.items():
            names = out[module] = {}
            for x in ast.walk(tree):
                if isinstance(x, ast.ImportFrom):
                    parts = module.split(".")
                    above = parts[:len(parts) - x.level + (module in self.packages)] if x.level else []
                    source = ".".join([*above, *([x.module] if x.module else [])])
                    names.update({a.asname or a.name: (source, a.name) for a in x.names})
                elif isinstance(x, ast.Import):
                    names.update({a.asname: (a.name, None) for a in x.names if a.asname})
        return out

    def named(self, module: str, name: str) -> tuple[str, str | None] | None:
        """(module, name) of what `name` is in `module`; (module, None) for a module."""
        for _ in range(6):
            if (module, name) in self.functions or (module, name) in self.models:
                return module, name
            source, inner = self.imports.get(module, {}).get(name, (None, None))
            if source is None:
                return None
            if inner is None or f"{source}.{inner}" in self.trees:
                return (f"{source}.{inner}" if inner else source), None
            module, name = source, inner
        return None

    def _read(self, key: tuple[str, str]) -> tuple[set, set, bool]:
        """(the functions it names, the tables it reads, whether it asks the rule)."""
        module, function = key[0], self.functions[key]
        doc, names, tables = ast.get_docstring(function, clean=False), set(), set()
        for x in ast.walk(function):
            found = None
            if isinstance(x, ast.Constant) and isinstance(x.value, str) and x.value != doc:
                tables |= {t.lower() for t in self.sql.findall(x.value)}
            elif isinstance(x, ast.Name):
                found = self.named(module, x.id)
            elif isinstance(x, ast.Attribute) and isinstance(x.value, ast.Name):
                holder = self.named(module, x.value.id)
                found = self.named(holder[0], x.attr) if holder and holder[1] is None else None
            if found in self.models:
                tables.add(self.models[found])
            elif found in self.functions and found != key:
                names.add(found)
        return names, tables, any(name in RULE for _, name in names)

    def reaches(self, route: tuple[str, str], rule: set[str]) -> bool:
        """The route calls one of `rule`, itself or through what it names."""
        seen, todo = {route}, [route]
        while todo:
            names = self._read(todo.pop())[0]
            if any(name in rule for _, name in names):
                return True
            todo += names - seen
            seen |= names
        return False

    def unlimited(self) -> dict[str, str]:
        """The routes that reach a branch's records and never the rule: {"file:function": where}."""
        read, out = {}, {}
        for route, function in self.functions.items():
            if not any(isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr in METHODS for d in function.decorator_list):
                continue
            seen, todo, tables, limited = {route}, [route], {}, False
            while todo:
                key = todo.pop()
                if key not in read:
                    read[key] = self._read(key)
                names, found, asks = read[key]
                names = {n for n in names if n[1] not in ACCOUNT_RULE}
                limited |= asks
                tables |= {t: key[1] for t in found}
                todo += names - seen
                seen |= names
            if tables and not limited:
                out[f"{route[0]}:{route[1]}"] = ", ".join(f"{t} in {f}" for t, f in sorted(tables.items()))
        return out


def _backend() -> dict[str, str]:
    return {".".join(p.relative_to(BACKEND).with_suffix("").parts): p.read_text(encoding="utf-8") for p in sorted(BACKEND.glob("app/**/*.py"))}


def test_every_address_that_reaches_a_branchs_records_asks_the_rule():
    found = Source(_backend(), _tables()).unlimited()
    open_ = {place.replace(".py", "").replace("/", "."): place for place in OPEN}
    new = {k: v for k, v in found.items() if not any(f".{k}".endswith(f".{o}") for o in open_)}
    assert not new, ("these reach a branch's records without readable(), must_read(), must_change() or must_work_in() "
                     "(platform/permissions/branches.py), so a user of another branch reads or changes them:\n"
                     + "\n".join(f"  {k}: {v}" for k, v in new.items()))
    gone = [place for o, place in open_.items() if not any(f".{k}".endswith(f".{o}") for k in found)]
    assert not gone, f"no longer needed in OPEN: {gone}"


ACCOUNT_FIELDS = {"safe_id", "wallet_id", "from_wallet_id", "to_safe_id", "wid"}
OWN = "whoever holds `finance` adds, renames and stops the shop's accounts; no money moves"
# "file:function" -> why it needn't ask whether the safe or wallet it names is one its user may use.
ANY_ACCOUNT = {
    "finance/routes/safes.py:update_safe": OWN,
    "finance/routes/safes.py:deactivate_safe": OWN,
    "finance/routes/safes.py:activate_safe": OWN,
    "finance/routes/wallets.py:update_wallet": OWN,
    "finance/routes/wallets.py:delete_wallet": OWN,
    "finance/routes/wallets.py:activate_wallet": OWN,
}


def _fields(kind, seen: set) -> set[str]:
    """The names of the fields of a request's body, and of what is inside it."""
    out = set()
    for inner in typing.get_args(kind):
        out |= _fields(inner, seen)
    if isinstance(kind, type) and issubclass(kind, BaseModel) and kind not in seen:
        seen.add(kind)
        for name, field in kind.model_fields.items():
            out |= {name} | _fields(field.annotation, seen)
    return out


def _names_an_account(route: APIRoute) -> bool:
    asked = {p.name for p in (*route.dependant.path_params, *route.dependant.query_params)}
    for p in route.dependant.body_params:
        asked |= {p.name} | _fields(p.field_info.annotation, set())
    return bool(asked & ACCOUNT_FIELDS)


def test_every_address_that_names_a_safe_or_a_wallet_asks_whether_its_user_may_use_it():
    source, new, named = Source(_backend(), _tables()), [], set()
    for route in main.app.routes:
        if not isinstance(route, APIRoute) or not _names_an_account(route):
            continue
        at = (route.endpoint.__module__, route.endpoint.__name__)
        place = f"{'/'.join(at[0].split('.'))}.py:{at[1]}"
        named.add(at)
        if not source.reaches(at, {"must_reach"}) and not any(place.endswith(f"/{o}") for o in ANY_ACCOUNT):
            new.append(f"{sorted(route.methods)} {route.path} ({place})")
    assert len(named) > 15, f"it found too few: {named}"
    assert not new, "these take a safe or a wallet somebody names, and never ask accounts.must_reach():\n" + "\n".join(f"  {n}" for n in new)


def test_it_follows_a_route_to_what_it_reads():
    files = {
        "app.rule": "async def readable(): ...",
        "app.models": "class Sale:\n    __tablename__ = 'sales'",
        "app.service": "from app.models import Sale\nasync def total(db):\n    return select(Sale.total)\n"
                       "async def lines(db):\n    '''The lines FROM sales.'''\n    return text('SELECT 1 FROM sale_items')",
        "app.pages.__init__": "from app.rule import readable\nasync def guard():\n    await readable()",
        "app.pages.one": "from . import guard\nfrom app import service as s\nfrom app.service import total as t\n"
                         "@router.get('/a')\nasync def model(): return await t(db)\n"
                         "@router.get('/b')\nasync def module(): return await s.total(db)\n"
                         "@router.get('/c')\nasync def sql():\n    x = 1\n    return text(f'UPDATE sales SET a = {x}')\n"
                         "@router.get('/d')\nasync def limited():\n    await guard()\n    return await t(db)\n"
                         "@router.get('/e')\nasync def other(): return await s.lines(db)\n"
                         "async def helper(): return await t(db)",
    }
    assert sorted(Source(files, {"sales"}).unlimited()) == ["app.pages.one:model", "app.pages.one:module", "app.pages.one:sql"]
