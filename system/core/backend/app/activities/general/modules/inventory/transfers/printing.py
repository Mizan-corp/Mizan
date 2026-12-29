"""The note that goes with goods sent to another branch, on A4 or on the till's roll, from the shared parts of
both (platform/printing/sheet.py, receipt.py): what was sent and what arrived, who took it, and three
signatures. No prices: a driver carries it."""
from decimal import Decimal

from app.activities.general.modules.inventory.stocktake.approval import PIECES
from app.platform.printing import receipt, sheet
from app.platform.printing.sheet import Html, Shop, code, h

WORDS = {
    "ar": {"title": "إذن تحويل بضاعة", "from": "من", "to": "إلى", "with": "مع", "product": "الصنف", "sent": "اتبعت", "arrived": "وصل",
           "batch": "تشغيلة", "sender": "اللي بعت", "carrier": "اللي استلمها للتوصيل", "receiver": "اللي استلم في الفرع",
           "cancelled": "اتلغى", "request": "طلب رقم"},
    "en": {"title": "Transfer note", "from": "From", "to": "To", "with": "Carried by", "product": "Product", "sent": "Sent", "arrived": "Arrived",
           "batch": "Batch", "sender": "Sent by", "carrier": "Carried by", "receiver": "Received at the branch by",
           "cancelled": "Cancelled", "request": "Request"},
}
_SHEET = """<style>.lines .hand{border-inline-start:.2mm solid #b5b5b5;width:26mm}.lines>*>tr>.n:not(.hand){padding-inline-end:3mm}
.signs{display:flex;gap:6mm;padding-top:10mm;break-inside:avoid}
.signs .sign{flex:1;width:auto;margin-top:16mm}.signs .sign b{display:block;font-weight:600}.note{margin-top:5mm;white-space:pre-line}</style>"""
_ROLL = """.sent{width:100%;border-collapse:collapse;margin:2mm 0}.sent th,.sent td{padding:1.2mm 0;text-align:center;vertical-align:top}
.sent th:first-child,.sent td:first-child{text-align:start;font-weight:600}.sent thead,.sent tbody{border-bottom:.3mm solid #000}.sent small{display:block;font-size:8.5pt;font-weight:400}
.sent td+td+td,.sent th+th+th{border-inline-start:.3mm solid #000;width:16mm}.sent td+td,.sent th+th{width:16mm;padding-inline:1mm}
.sign{border-top:.3mm solid #000;margin-top:13mm;padding-top:1mm;text-align:center;font-size:9pt}"""
MANY = 12  # lines from which they are set closer


def note(shop: Shop, t: dict, width: str | None) -> str:
    """`t`: the transfer as overview.one gives it. `width`: of the roll, or None for A4."""
    w, en = WORDS[shop.lang], shop.lang == "en"
    received = any(x["arrived"] or x["extra"] for x in t["lines"]) or t["ended"]

    def name(x: dict) -> Html:
        lot = f'<small>{h(w["batch"])} {code(x["batch_number"])}</small>' if x["batch_number"] else ""
        return Html(f'<b dir="auto">{h((en and x["name_en"]) or x["name"])}</b>{lot}')

    def qty(value: Decimal, x: dict) -> Html:
        unit = "" if x["unit"].strip() in PIECES else f' <small>{h(x["unit"])}</small>'
        return Html(f'<bdi class="m">{sheet.quantity(value)}</bdi>{unit}')

    # Nobody received it yet: the column is left for a pen.
    lines = [(name(x), qty(x["sent"], x), qty(x["arrived"] + x["extra"], x) if received else "") for x in t["lines"]]
    carrier = t["carrier"] or ""
    # Everyone who received some of it, once each; who sent it is one of them when the same person did both.
    by = (", " if en else "، ").join(dict.fromkeys(e["by"] for e in t["events"] if e["kind"] in ("received", "part", "short", "moved") and e["by"]))
    signs = [(w["sender"], t["sent_by"]), *([(w["carrier"], carrier)] if carrier else []), (w["receiver"], by)]
    void = w["cancelled"] if t["status"] == "cancelled" else ""
    asked = Html(f'{h(w["request"])} {code(t["request_number"])}') if t["request_number"] else ""
    if width:
        rows = "".join(f"<tr><td>{a}</td><td>{b}</td><td>{c}</td></tr>" for a, b, c in lines)
        facts = [Html(f'{h(w[k])}: <b dir="auto">{h(v)}</b>') for k, v in (("from", t["from_place"]["name"]), ("to", t["to_place"]["name"]), ("with", carrier)) if v]
        return receipt.page(
            shop, w["title"], t["number"], receipt.heading(shop),
            receipt.about(w["title"], t["number"], (receipt.moment(t["sent_at"], shop.lang), *facts, asked), void),
            Html(f'<table class="sent"><thead><tr><th>{h(w["product"])}</th><th>{h(w["sent"])}</th><th>{h(w["arrived"])}</th></tr></thead><tbody>{rows}</tbody></table>'),
            f'<p dir="auto">{h(t["note"])}</p>' if t["note"] else "",
            "".join(f'<p class="sign">{h(label)}{f": <bdi>{h(who)}</bdi>" if who else ""}</p>' for label, who in signs),
            receipt.foot(None, t["number"], width), width=width, css=_ROLL)
    rows = "".join(f'<tr><td class="ix">{at}</td><td class="nm">{a}</td><td class="n">{b}</td><td class="n hand">{c}</td></tr>' for at, (a, b, c) in enumerate(lines, 1))
    return sheet.page(
        shop, w["title"], t["number"], _SHEET,
        sheet.heading(shop, w["title"], t["number"], under=(sheet.moment(t["sent_at"], shop.lang), asked), void=void),
        sheet.party(w["from"], t["from_place"]["name"], state=(w["to"], t["to_place"]["name"], Html(f'{h(w["with"])} <bdi>{h(carrier)}</bdi>') if carrier else "")),
        f'<table class="lines"><thead><tr><th class="ix">#</th><th>{h(w["product"])}</th><th class="n">{h(w["sent"])}</th><th class="n hand">{h(w["arrived"])}</th></tr></thead>'
        f"<tbody>{rows}</tbody></table>",
        f'<p class="note" dir="auto">{h(t["note"])}</p>' if t["note"] else "",
        '<div class="signs">' + "".join(f'<p class="sign">{h(label)}<b dir="auto">{h(who) or "&nbsp;"}</b></p>' for label, who in signs) + "</div>",
        many=len(lines) > MANY, dialog=True)
