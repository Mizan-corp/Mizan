"""The e-receipt of a sale or a return (the authority's receipt v1.2), made of what Mizan stored (ETA slice R3).

Pure: it reads no database and sends nothing. `make` gives the text to send and its UUID, which is the SHA-256
of the receipt's own content, so once made a receipt never changes: the next one from its till points to it.

Amounts go as stored. What is worked out here is only what the authority wants said another way: a price
before VAT, and every discount as one amount before VAT. Its equations allow half a pound; `problems` checks them.

Numbers are Decimals and are written the same way in the text and in the UUID ("300.00" and "300" are two
different UUIDs). No null is ever sent: the authority hashes one as the word "null", which it says nowhere."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal

PORTAL = {"preprod": "https://preprod.invoicing.eta.gov.eg", "production": "https://invoicing.eta.gov.eg"}
MAX_LINES = 300
BUYER_FROM = Decimal("150000")  # from this total on, the buyer's name and national ID are required
TOLERANCE = Decimal("0.5")

# Our VAT codes (platform/settings/vat.py) -> the authority's subtypes of T1. To confirm with an accountant
# before production: `zero` as "other rates", and a line without VAT (a shop not registered) as "not taxable".
SUBTYPES = {"standard": "V009", "zero": "V010", "exempt": "V003", None: "V004"}

_FIVE = Decimal("0.00001")


@dataclass(frozen=True)
class Seller:
    """The shop, its branch and its till, as registered with the authority."""
    tax_number: str
    trade_name: str
    activity_code: str
    branch_code: str
    governate: str
    region_city: str
    street: str
    building_number: str
    till_serial: str


@dataclass(frozen=True)
class Line:
    """A line of the sale. `priced` is quantity x price before any discount, as the shop prices (with VAT
    in it or not); `net` and `tax` are the line's stored value after every discount, and its VAT."""
    internal_code: str
    name: str
    code_type: str | None  # GS1 or EGS; None: the product has no code yet
    code: str | None
    unit: str | None  # the authority's code; None: the unit isn't matched yet
    qty: Decimal
    priced: Decimal
    net: Decimal
    tax: Decimal
    tax_code: str | None = None
    tax_rate: Decimal = Decimal("0")
    unit_price: Decimal | None = None  # on a return: the one its sale's receipt said


@dataclass(frozen=True)
class Document:
    number: str
    at: datetime
    seller: Seller
    lines: list[Line] = field(default_factory=list)
    prices_include_vat: bool = True
    payment: str = "cash"
    previous_uuid: str = ""  # the receipt made before it on the same till
    corrects_uuid: str = ""  # the refused receipt this one stands in for, at the same place in the chain
    returns_uuid: str | None = None  # on a return: its sale's receipt
    returns_sale_of: datetime | None = None  # on a return of something sold before the shop joined: when
    buyer_name: str = ""
    buyer_id: str = ""


@dataclass(frozen=True)
class Made:
    uuid: str
    body: str  # what is sent, to the letter
    issued_at: str
    total: Decimal


# The authority's codes (sdk.invoicing.eta.gov.eg/codes/payment-methods): V is its only one for a card, O is any other way.
PAYMENTS = {"cash": "C", "card": "V"}


def _five(v: Decimal) -> Decimal:
    return v.quantize(_FIVE, ROUND_HALF_UP)


def clean(value: str, limit: int) -> str:
    """Text the authority takes: its toolkit refuses a double quote (a 15.6" screen), so inches are written ″."""
    said = re.sub(r"[\x00-\x1f\x7f\u2028\u2029]+", " ", value).replace('"', "″").replace("\\", "/")
    return " ".join(said.split())[:limit].strip()


def _utc(at: datetime) -> str:
    return at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _is_national_id(value: str) -> bool:
    return bool(re.fullmatch(r"[0-9]{14}", value))


def _line(line: Line, prices_include_vat: bool) -> dict:
    before_vat = line.priced / (1 + line.tax_rate / 100) if prices_include_vat else line.priced
    unit_price = line.unit_price if line.unit_price is not None else _five(before_vat / line.qty)
    # Without a discount the value before it is the stored net: the piastre fractions lost in rounding would
    # otherwise show as a discount the shop never gave, and add up over a long receipt.
    discounted = line.priced > (line.net + line.tax if prices_include_vat else line.net)
    total_sale = _five(line.qty * unit_price) if discounted else line.net
    discount = max(total_sale - line.net, Decimal("0"))
    out = {
        "internalCode": clean(line.internal_code, 50), "description": clean(line.name, 500), "itemType": line.code_type, "itemCode": line.code,
        "unitType": line.unit, "quantity": line.qty, "unitPrice": unit_price, "netSale": line.net, "totalSale": total_sale, "total": line.net + line.tax,
    }
    if discount:
        out["commercialDiscountData"] = [{"amount": discount, "description": "خصم"}]
    out["taxableItems"] = [{"taxType": "T1", "amount": line.tax, "subType": SUBTYPES[line.tax_code], "rate": line.tax_rate}]
    return out


def _content(doc: Document) -> dict:
    s, lines = doc.seller, [_line(x, doc.prices_include_vat) for x in doc.lines]
    header = {"dateTimeIssued": _utc(doc.at), "receiptNumber": doc.number, "uuid": "",
              "previousUUID": doc.previous_uuid}
    if doc.corrects_uuid:
        header["referenceOldUUID"] = doc.corrects_uuid
    kind = "s"
    if doc.returns_uuid is not None:
        kind, header["referenceUUID"] = "r", doc.returns_uuid
    header["currency"] = "EGP"
    if doc.returns_sale_of is not None:  # "return without reference", for the reason "sold before joining"
        kind, header["documentUseReason"], header["salesIssuedDateTime"] = "RWR", "B", _utc(doc.returns_sale_of)
    buyer = {"type": "P"}
    if _is_national_id(doc.buyer_id):
        buyer["id"] = doc.buyer_id
    if doc.buyer_name:
        buyer["name"] = clean(doc.buyer_name, 100)
    discount = sum((d["amount"] for x in lines for d in x.get("commercialDiscountData", ())), Decimal("0"))
    return {
        "header": header,
        "documentType": {"receiptType": kind, "typeVersion": "1.2"},
        "seller": {
            "rin": s.tax_number, "companyTradeName": clean(s.trade_name, 200), "branchCode": s.branch_code,
            "branchAddress": {"country": "EG", "governate": clean(s.governate, 100), "regionCity": clean(s.region_city, 100),
                              "street": clean(s.street, 200), "buildingNumber": clean(s.building_number, 100)},
            "deviceSerialNumber": s.till_serial, "activityCode": s.activity_code,
        },
        "buyer": buyer,
        "itemData": lines,
        "totalSales": sum((x["totalSale"] for x in lines), Decimal("0")),
        **({"totalCommercialDiscount": discount} if discount else {}),
        "netAmount": sum((x["netSale"] for x in lines), Decimal("0")),
        "totalAmount": sum((x["total"] for x in lines), Decimal("0")),
        "taxTotals": [{"taxType": "T1", "amount": sum((x.tax for x in doc.lines), Decimal("0"))}],
        "paymentMethod": PAYMENTS.get(doc.payment, "O"),
    }


def _hashed(value) -> str:
    """The authority's one-line form of a document: names in capitals, everything in quotes, a list's name
    before the list and again before each of its members."""
    if isinstance(value, dict):
        return "".join(f'"{k.upper()}"' + ("".join(f'"{k.upper()}"' + _hashed(x) for x in v) if isinstance(v, list) else _hashed(v))
                       for k, v in value.items())
    return f'"{format(value, "f") if isinstance(value, Decimal) else value}"'


def _written(value) -> str:
    """JSON with each number to the letter as it was hashed."""
    if isinstance(value, dict):
        return "{" + ",".join(f"{json.dumps(k)}:{_written(v)}" for k, v in value.items()) + "}"
    if isinstance(value, list):
        return "[" + ",".join(map(_written, value)) + "]"
    return format(value, "f") if isinstance(value, Decimal) else json.dumps(value, ensure_ascii=False)


def problems(doc: Document) -> list[str]:
    """Why it can't be made yet; empty when it can. The sale stands either way."""
    found = []
    if not doc.lines:
        return ["no_lines"]
    if len(doc.lines) > MAX_LINES:
        found.append("too_many_lines")
    if any(not x.code or not x.code_type for x in doc.lines):
        found.append("no_code")
    if any(not x.unit for x in doc.lines):
        found.append("no_unit")
    if any(x.qty <= 0 or x.net < 0 for x in doc.lines):
        return [*found, "not_positive"]
    made = _content(doc)
    if made["totalAmount"] >= BUYER_FROM and not (_is_national_id(doc.buyer_id) and doc.buyer_name):
        found.append("no_buyer")
    if not _adds_up(made):
        found.append("does_not_add_up")
    return found


def _adds_up(made: dict) -> bool:
    """The authority's own equations, so a receipt it would refuse isn't sent: one refused refuses its batch."""
    lines = made["itemData"]
    given = [sum((d["amount"] for d in x.get("commercialDiscountData", ())), Decimal("0")) for x in lines]
    tax = made["taxTotals"][0]["amount"]
    off = [x["totalSale"] - x["quantity"] * x["unitPrice"] for x in lines]
    off += [x["netSale"] - (x["totalSale"] - d) for x, d in zip(lines, given, strict=True)]
    off += [x["taxableItems"][0]["amount"] - x["netSale"] * x["taxableItems"][0]["rate"] / 100 for x in lines]
    off += [made["totalSales"] - sum(given) - made["netAmount"], made["netAmount"] + tax - made["totalAmount"]]
    return all(abs(x) <= TOLERANCE for x in off)


def make(doc: Document) -> Made:
    """The receipt, frozen. Only for a document with no `problems`."""
    if found := problems(doc):
        raise ValueError(f"{doc.number}: {', '.join(found)}")
    content = _content(doc)
    content["header"]["uuid"] = uuid = hashlib.sha256(_hashed(content).encode()).hexdigest()
    return Made(uuid, _written(content), content["header"]["dateTimeIssued"], content["totalAmount"])


def qr(made: Made, tax_number: str, environment: str) -> str:
    """What the QR on the printed receipt says: its page on the authority's site, its total and the shop."""
    return f"{PORTAL[environment]}/receipts/search/{made.uuid}/share/{made.issued_at}#Total:{made.total:f},IssuerRIN:{tax_number}"
