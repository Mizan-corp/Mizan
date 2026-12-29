"""The installed copy, used the way a shop uses it. `ci_smoke.py` runs this on every build of the installers: on a new
install, and on the published version updated to the build.

Three versions had less than the source they were made from: 1.0.2 had no module's routes; 1.0.3 had no messages to
customers, settings pages that didn't open, and sample data nobody could remove. Each passed its tests, because those run
on the source. So every step here reads its result back as a person would see it, and all of them run before any failure
is reported.

Add a step when a module gains something a shop can't do without.
"""
from __future__ import annotations

import base64
import json
import struct
import urllib.error
import urllib.request
import uuid
import zlib
from collections.abc import Callable
from decimal import Decimal

ABOVE, BELOW = "Walk: welcome to the shop", "Walk: goods are exchanged within 14 days"
PRICE = "77.50"


class Shop:
    """A signed-in owner."""

    def __init__(self, base: str, password: str, context) -> None:
        self.base, self.context, self.token = base, context, None
        self.token = self("POST", "/auth/login", {"username": "owner", "password": password})["access_token"]

    def __call__(self, method: str, path: str, data: dict | None = None):
        """The answer: JSON, or the text of a page. Anything but a success is an AssertionError that says what came back."""
        headers = {"Content-Type": "application/json", **({"Authorization": f"Bearer {self.token}"} if self.token else {})}
        req = urllib.request.Request(f"{self.base}/api{path}", method=method, headers=headers,
                                     data=None if data is None else json.dumps(data).encode())
        try:
            with urllib.request.urlopen(req, timeout=60, context=self.context) as r:
                body = r.read().decode("utf-8")
                return json.loads(body) if "json" in r.headers.get("Content-Type", "") else body
        except urllib.error.HTTPError as e:
            raise AssertionError(f"{method} {path.split('?')[0]} answered {e.code}: {e.read()[:300].decode('utf-8', 'replace')}") from None

    def products(self) -> list[dict]:
        return self("GET", "/products?limit=200")["items"]


def before(shop: Shop) -> dict:
    """What the shop makes its own: a sample product it sells at its own price, and a product it added."""
    sample = next(p for p in shop.products() if p["is_demo"] and Decimal(p["current_qty"]) >= 5)
    shop("PUT", f"/products/{sample['id']}", {"retail_price": PRICE})
    added = shop("POST", "/products", {"name": "Walk: the shop's own", "retail_price": "10"})
    return {"branch": shop("GET", "/stock/warehouses")[0]["id"], "sold": sample["id"], "own": {sample["id"], added["id"]}, "sales": []}


def sells(shop: Shop, mine: dict) -> None:
    if not any(s["status"] == "open" for s in shop("GET", "/shifts")):
        shop("POST", "/shifts/open", {"warehouse_id": mine["branch"], "initial_amount": "0"})
    had = next(Decimal(p["current_qty"]) for p in shop.products() if p["id"] == mine["sold"])
    sale = shop("POST", "/sales", {"warehouse_id": mine["branch"], "local_id": str(uuid.uuid4()), "paid_amount": PRICE,
                                   "items": [{"product_id": mine["sold"], "qty": "1", "unit_price": PRICE}]})
    mine["sales"].append(sale["id"])
    has = next(Decimal(p["current_qty"]) for p in shop.products() if p["id"] == mine["sold"])
    assert has == had - 1, f"the stock was {had} and is {has} after selling one"
    assert Decimal(shop("GET", f"/sales/{sale['id']}")["net_total"]) == Decimal(PRICE), "the invoice's total isn't the price"


def close_shift(shop: Shop) -> None:
    """The day's count. An update is refused while a till's shift is open."""
    for shift in shop("GET", "/shifts"):
        if shift["status"] == "open":
            shop("POST", f"/shifts/{shift['id']}/close", {"closing_balance": PRICE})


def _receipt(shop: Shop, mine: dict) -> None:
    """The roll's width and the shop's words: saved, shown again, and on the paper."""
    wanted = {"printing.roll_width": "58mm", "sales.header_note": ABOVE, "sales.footer_note": BELOW}
    shop("PUT", "/settings/values", {"values": wanted})
    shown = shop("GET", "/settings/pages")["values"]
    assert {k: shown.get(k) for k in wanted} == wanted, f"the settings show {({k: shown.get(k) for k in wanted})}"
    paper = shop("GET", f"/sales/{mine['sales'][-1]}/receipt?token={shop('POST', '/auth/print-token')['token']}")
    missing = [what for what in (ABOVE, BELOW, "size:58mm") if what not in paper]
    assert not missing, f"the printed receipt lacks {missing}"


def _messages(shop: Shop, mine: dict) -> None:
    """A device taken in for repair, then ready: its message is written, and waits for someone to send it."""
    ticket = shop("POST", "/repairs/tickets", {"customer_name": "Walk", "customer_phone": "01012345678", "messages_ok": True,
                                               "device_label": "Samsung A54", "fault": "Screen"})["item"]
    shop("POST", f"/repairs/tickets/{ticket['id']}/stage", {"stage": "ready"})
    said = shop("GET", f"/repairs/tickets/{ticket['id']}/messages")
    assert said["whatsapp"] and ticket["tracking_code"] in said["items"][0]["text"], f"no message is written: {said}"
    waiting = shop("GET", "/customer-messages/waiting")["items"]
    assert ticket["id"] in {m["record_id"] for m in waiting}, f"its message isn't among the {len(waiting)} waiting"


def _samples(shop: Shop, mine: dict) -> None:
    """The sample data goes, and what the shop made its own stays."""
    assert shop("GET", "/platform/samples")["counts"].get("products"), "the bar on every screen doesn't say there is sample data"
    shop("POST", "/platform/wipe-demo", {"token": shop("GET", "/platform/samples/plan")["token"]})
    left = shop.products()
    assert {p["id"] for p in left} == mine["own"], f"left: {[p['name'] for p in left]}"
    kept = next(p for p in left if p["id"] == mine["sold"])
    assert Decimal(kept["retail_price"]) == Decimal(PRICE), f"its price became {kept['retail_price']}"
    assert not shop("GET", "/platform/samples")["any"], "the bar still speaks of sample data"
    for sale in mine["sales"]:
        shop("GET", f"/sales/{sale}")


def _pages(shop: Shop, mine: dict) -> None:
    """What the main screens open with."""
    for path in ("/settings/screens", "/settings/pages", "/customers", "/suppliers", "/purchases", "/hr/employees", "/users",
                 "/authz/access/roles", "/modules", "/themes", "/platform/samples", "/customer-messages/switches"):
        shop("GET", path)


def _editor(shop: Shop, mine: dict) -> None:
    """The site's editor is a page beside the app. Left out of a build, its address answers with the app: 1.0.4 was so."""
    def page(path: str) -> str:
        with urllib.request.urlopen(shop.base + path, timeout=60, context=shop.context) as r:
            return r.read().decode("utf-8")

    editor = page("/studio-preview.html")
    assert editor != page("/"), "the editor's address answers with the app"
    scripts = [part.split('"')[0] for part in editor.split('src="')[1:]]
    assert scripts and all("<html" not in page(s) for s in scripts), f"the editor's scripts aren't in the build: {scripts}"


def _png(side: int = 64) -> bytes:
    def part(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    rows = b"".join(b"\0" + b"\x20\x60\xa0" * side for _ in range(side))
    return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", side, side, 8, 2, 0, 0, 0)) + part(b"IDAT", zlib.compress(rows)) + part(b"IEND", b"")


def _pictures(shop: Shop, mine: dict) -> None:
    """The logo and the sign-in page's cover, at the address the app draws them from, before anybody signs in."""
    edge = uuid.uuid4().hex
    form = (f'--{edge}\r\nContent-Disposition: form-data; name="file"; filename="walk.png"\r\nContent-Type: image/png\r\n\r\n').encode() \
        + _png() + f"\r\n--{edge}--\r\n".encode()

    def ask(address: str, data: bytes | None = None, **headers: str):
        try:
            with urllib.request.urlopen(urllib.request.Request(shop.base + address, data, headers), timeout=60, context=shop.context) as r:
                return r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()

    signed_in = {"Cookie": f"access_token={shop.token}"}  # a picture is asked for with the browser's cookie
    status, _, body = ask("/api/settings/upload-cover", form, Authorization=f"Bearer {shop.token}", **{"Content-Type": f"multipart/form-data; boundary={edge}"})
    assert status == 200, f"/settings/upload-cover answered {status}: {body[:200]!r}"
    logo = {"settings.logo_url": "data:image/png;base64," + base64.b64encode(_png()).decode()}  # saved with the page «الاسم واللوجو»
    saved = shop("PUT", "/settings/values", {"values": logo})["values"]
    for key, address in (("the cover", json.loads(body)["cover_url"]), ("the logo", saved["settings.logo_url"])):
        status, headers, body = ask(address)
        got = (status, headers.get("Content-Type"), headers.get("X-Content-Type-Options"), body[:4])
        assert got == (200, "image/png", "nosniff", b"\x89PNG"), f"{key} at its own address: {got}"
        gone = ask(address + ".gone", **signed_in)[0], ask(address + ".gone")[0]
        assert gone == (404, 401), f"a picture that isn't there, beside {key}, signed in and not: {gone}"
    folder = address.rpartition("/")[0]
    for at in (folder, folder + "/", "/uploads/", f"{folder}/%2e%2e/%2e%2e/%2e%2e/%2e%2e/mizan/state.json"):
        assert ask(at, **signed_in)[0] == 404, f"{at} answered {ask(at, **signed_in)[0]}"


STEPS: tuple[tuple[str, Callable[[Shop, dict], None]], ...] = (
    ("the main screens open", _pages),
    ("a sale: the invoice, and the stock it takes", sells),
    ("the roll's width and the receipt's words: saved, shown and printed", _receipt),
    ("a message to a customer is offered", _messages),
    ("the site's editor opens", _editor),
    ("the shop's logo and its sign-in cover are drawn", _pictures),
    ("the sample data is removed, the shop's own stays", _samples),
)


def walk(name: str, shop: Shop, mine: dict) -> None:
    failed = []
    for what, step in STEPS:
        try:
            step(shop, mine)
        except (AssertionError, LookupError, OSError, TypeError) as e:
            failed.append(what)
            print(f"  ✘ {what}: {type(e).__name__ + ': ' if not isinstance(e, AssertionError) else ''}{e}", flush=True)
        else:
            print(f"  ✔ {what}", flush=True)
    if failed:
        raise SystemExit(f"{name}: {len(failed)} of {len(STEPS)} steps fail on the installed copy: {'; '.join(failed)}")
