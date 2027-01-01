"""Every notification Mizan writes carries its English (E1-06b, v170).

A notification's title and body were written once, in Arabic, when it was created, so the ERP's
English screen showed them in Arabic. `notifications` now has `title_en` and `body_en` (nullable:
the rows written before keep their Arabic only), and the 26 places that write a notification (the
ERP's modules, the nightly jobs, the system scan and the admin app) all go through one helper,
`app/platform/notifications/write.add_notification`, giving each text as an (Arabic, English) pair.
The English holds no Arabic words of its own; the shop's data in it (a customer's name, a product
with no English name) is the shop's.
"""
import ast
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parents[2]
SOURCES = (BACKEND / "app", ROOT / "admin" / "backend" / "admin_api", ROOT / "owner" / "backend" / "owner_api",
           ROOT / "website" / "backend" / "website_api")
HELPER = "system/core/backend/app/platform/notifications/write.py"
MIGRATIONS = "system/core/backend/app/db/migrations.py"
CALLS = {"add_notification", "notify_people", "notify_users", "notify_privacy_officers"}
ARABIC = re.compile(r"[\u0600-\u06FF]")
APP = "system/core/backend/app/"
CLINIC = APP + "activities/healthcare/modules/clinic/"
ARRIVALS = APP + "platform/site/arrivals.py"
# Where Mizan writes notifications, and how many calls each place makes.
WRITERS = {
    APP + "activities/general/modules/accounting/services/nightly.py": 1,   # the books and balances differ
    APP + "activities/general/modules/inventory/services/stock.py": 3,      # low stock after a sale
    APP + "activities/general/modules/inventory/stocktake/late.py": 1,      # counts came after the approval
    APP + "activities/general/modules/inventory/transfers/messages.py": 2,  # goods on their way, a difference to decide
    APP + "activities/general/modules/operations/messages.py": 1,           # a request for goods, and its answer
    APP + "activities/general/modules/pos/let_go.py": 1,                    # a refused sale deleted from its device
    APP + "activities/general/modules/pos/migrate.py": 1,                   # changed roles still can't open their own shift
    APP + "activities/general/modules/pos/recount.py": 1,                   # a closed shift's difference changed
    APP + "activities/general/modules/pos/rest.py": 1,                      # where the rest of a closed drawer went
    APP + "activities/general/modules/repairs/service.py": 1,               # a customer answered a repair's price
    APP + "activities/general/modules/sales/services/short.py": 1,         # an offline sale the stock didn't cover
    APP + "activities/general/modules/storefront/router.py": 1,             # a legacy storefront order
    CLINIC + "router.py": 1,                                                # emergency access to a record
    CLINIC + "routes/referrals.py": 3,                                      # a referral, accepted, declined
    CLINIC + "service.py": 2,                                               # the clinic's two senders
    APP + "framework/storage.py": 1,                                        # storage nearly full
    APP + "platform/automation_worker/runner.py": 3,                        # trial and paid period ended, digest
    APP + "platform/billing/services/invoice_notice.py": 1,                 # the month nears the plan's invoices
    APP + "platform/billing/services/end_notice.py": 1,                     # the trial or the paid period is about to end
    APP + "platform/notifications/router.py": 2,                            # sent by hand, the system scan's 2
    ARRIVALS: 1,                                   # an order, message or request from the site
    "admin/backend/admin_api/routers/activity_changes.py": 1,              # the business activity changed
}


def _trees():
    for base in SOURCES:
        for path in sorted(base.rglob("*.py")) if base.is_dir() else ():
            if "__pycache__" not in path.parts:
                yield path.relative_to(ROOT).as_posix(), ast.parse(path.read_text(encoding="utf-8"))


def _name(call: ast.Call) -> str | None:
    f = call.func
    if isinstance(f, ast.Name):
        return f.id
    if isinstance(f, ast.Attribute) and not (isinstance(f.value, ast.Name) and f.value.id == "messaging"):
        return f.attr  # firebase's messaging.Notification is a push message, not a stored notification
    return None


def _calls():
    """[(where, function, call, parameters of the function it is in)] for every call of the helpers."""
    found = []

    def visit(node, params, where):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            a = node.args
            params = {p.arg for p in a.posonlyargs + a.args + a.kwonlyargs}
        if isinstance(node, ast.Call) and _name(node) in CALLS:
            found.append((f"{where}:{node.lineno}", _name(node), node, params))
        for child in ast.iter_child_nodes(node):
            visit(child, params, where)

    for where, tree in _trees():
        if where != HELPER:  # notify_people there passes on what it was given
            visit(tree, set(), where)
    return found


def _strings(node):
    return [c.value for c in ast.walk(node) if isinstance(c, ast.Constant) and isinstance(c.value, str)]


def test_a_notification_is_only_made_by_the_helper():
    made = []
    for where, tree in _trees():
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and _name(node) == "Notification" and where != HELPER:
                made.append(f"{where}:{node.lineno} Notification(...)")
            elif isinstance(node, ast.Constant) and isinstance(node.value, str) and where != MIGRATIONS \
                    and re.search(r"INSERT\s+INTO\s+notifications\b", node.value, re.I):
                made.append(f"{where}:{node.lineno} INSERT INTO notifications")
    assert made == []


def test_the_scan_finds_the_31_places_that_notify():
    found = Counter(where.rsplit(":", 1)[0] for where, *_ in _calls())
    assert dict(found) == WRITERS
    assert sum(WRITERS.values()) == 31


def test_each_notification_gives_its_arabic_and_its_english():
    wrong = []
    for where, fn, call, params in _calls():
        args = {k.arg: k.value for k in call.keywords}
        for name in ("title", "body"):
            value = args.get(name)
            if isinstance(value, ast.Name) and value.id in params:
                continue  # a sender passing on the pair it was given
            if where.startswith(ARRIVALS) and isinstance(value, ast.Name):
                continue  # words() writes both; test_site_arrivals.py reads them
            if not (isinstance(value, ast.Tuple) and len(value.elts) == 2):
                wrong.append(f"{where} {fn}(): {name} is not an (Arabic, English) pair")
                continue
            ar, en = value.elts
            if isinstance(en, ast.Constant) and en.value is None or ast.dump(ar) == ast.dump(en):
                wrong.append(f"{where} {fn}(): {name} has no English of its own")
            if any(ARABIC.search(s) for s in _strings(en)):
                wrong.append(f"{where} {fn}(): {name}'s English has Arabic in it: {_strings(en)}")
    assert wrong == []


def test_only_a_change_of_activity_goes_to_everyone():
    """A notification with no user is read by every cashier, so Mizan writes one for what changes everyone's
    screens and nothing else: the rest name their people (notify_people, or a user_id)."""
    shared = [where.rsplit(":", 1)[0] for where, fn, call, _ in _calls()
              if fn == "add_notification" and not {"user_id", None} & {k.arg for k in call.keywords}]
    assert shared == ["admin/backend/admin_api/routers/activity_changes.py"]


def test_the_helper_writes_both_languages():
    import uuid

    from app.framework.settings import counted
    from app.models.registry import load_all_models
    from app.platform.notifications.write import add_notification, count

    load_all_models()  # another test may have loaded some of the classes only

    class Session:
        added = []

        def add(self, row):
            self.added.append(row)

    db, tid = Session(), uuid.uuid4()
    n = add_notification(db, tenant_id=tid, title=("طلب جديد", "New order"), body=("نص", "Text"), type="storefront_order")
    assert db.added == [n]
    assert (n.title, n.title_en, n.body, n.body_en, n.type, n.is_read) == ("طلب جديد", "New order", "نص", "Text",
                                                                          "storefront_order", False)
    sent = add_notification(db, tenant_id=tid, title=("عنوان", None), body=("نص", ""))
    assert sent.title_en is None and sent.body_en is None  # sent by hand without English: shown as written
    assert (count(1, "product"), count(3, "product"), count(2, "day")) == ("1 product", "3 products", "2 days")
    assert [counted(n, "منتج واحد", "منتجان", "منتجات", "منتجًا") for n in (1, 2, 3, 10, 11, 100, 103)] == [
        "منتج واحد", "منتجان", "3 منتجات", "10 منتجات", "11 منتجًا", "100 منتجًا", "103 منتجات"]


def test_notifications_have_nullable_english_columns_from_v170():
    from app.db.migrations import MIGRATIONS as ALL
    from app.platform.notifications.models.notification import Notification

    columns = Notification.__table__.c
    assert columns.title_en.nullable and columns.body_en.nullable
    assert columns.title_en.type.length == columns.title.type.length
    v170 = dict((m[0], m[1]) for m in ALL).get("v170_notification_english", "")
    assert re.search(r"ADD COLUMN IF NOT EXISTS title_en varchar\(256\)", v170)
    assert re.search(r"ADD COLUMN IF NOT EXISTS body_en text", v170)
