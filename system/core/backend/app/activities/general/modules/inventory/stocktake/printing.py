"""An approved stocktake on A4, from the shared parts of a sheet (platform/printing/sheet.py): what was
counted, what changed, and two signatures."""
from decimal import Decimal

from app.activities.general.modules.inventory.services.stock import PIECES
from app.activities.general.modules.inventory.stocktake.approval import DIFFERENCE, FIRST, GONE
from app.platform.printing import sheet
from app.platform.printing.sheet import Html, Shop, h

WORDS = {
    "ar": {"title": "محضر جرد", "no": "رقم", "what": "اللي اتجرد", "by": "عدّ", "ok": "اعتمد", "product": "الصنف", "expected": "المفروض",
           "counted": "العدد", "difference": "الفرق", "cost": "التكلفة", "value": "القيمة", "total": "الإجمالي", "sign_by": "توقيع اللي عدّ",
           "sign_owner": "توقيع صاحب المحل", "same": "مطابق", "nothing": "كل اللي اتجرد قبل كده طلع مطابق.",
           "without": "اتعتمد من غير اللي على أجهزة لسه ما خلّصتش", "seen": "آخر اتصال", "unknown": "الجرد بدأ قبل ما السيستم يعرف الأجهزة اللي بتعدّ، فمش معروف لو فيه جهاز ما خلّصش", "late": "وصل بعد الاعتماد وما غيّرش الرصيد", "added": "وصل بعد الاعتماد واتضاف للرصيد",
           "all": "كل المحل", "uncounted": "اللي لسه ما اتجردش", "shelf": "رف", DIFFERENCE: "الفرق", GONE: "مفيش منه",
           "righted": "أول جرد للأصناف دي، فالفرق بيظبط رصيد أول المدة ومش داخل في الأرباح.", "some": "اللي بيظبط رصيد أول المدة مش داخل في الأرباح: دي أول مرة الصنف يتجرد.",
           "mark": "بيظبط رصيد أول المدة", "part": "{n} منهم بيظبطوا رصيد أول المدة", FIRST: "أول مرة يتجرد (رصيد أول المدة)"},
    "en": {"title": "Stock count record", "no": "No.", "what": "What", "by": "Counted by", "ok": "Approved by", "product": "Product",
           "expected": "Expected", "counted": "Counted", "difference": "Difference", "cost": "Cost", "value": "Value", "total": "Total",
           "sign_by": "Counted by (signature)", "sign_owner": "Owner’s signature", "same": "Matching",
           "nothing": "Everything counted before matched.",
           "without": "Approved without phones that hadn’t finished", "seen": "last heard from", "unknown": "Started before phones were known, so it can’t say whether one hadn’t finished", "late": "Arrived after the approval; stock didn’t change", "added": "Arrived after the approval and added to the stock", "all": "The whole shop", "uncounted": "Never counted before",
           "shelf": "Shelf", DIFFERENCE: "Differences", GONE: "None left",
           "righted": "The first count of these products, so the difference corrects the opening stock and isn’t in the profit.", "some": "What corrects the opening stock isn’t in the profit: it is the product’s first count.",
           "mark": "Corrects the opening stock", "part": "{n} of them correct the opening stock", FIRST: "Counted for the first time (opening stock)"},
}
# What a sheet has no part for: a heading over each list of lines, the list's total, and the signatures. These two
# are rows of the list: Chrome keeps a row with the one before it, but not what follows a table with its last row.
CSS = """<style>.part{font-size:13pt;font-weight:700;margin:6mm 0 2mm;break-after:avoid}.why{margin:-1mm 0 2mm;break-after:avoid}
.lines .all,.lines .end{break-before:avoid}.lines .end td{border:0;padding:0}
.lines .all td{border-bottom:0;font-weight:700}.lines .all td.n small{display:inline}</style>"""
MANY = 12  # lines from which they are set closer


def _signed(text: str, value: Decimal, sign: bool) -> Html:
    return Html(f'<bdi class="m" dir="ltr">{"−" if value < 0 else "+" if sign and value > 0 else ""}{text}</bdi>')


def record(shop: Shop, s: dict, review: dict) -> str:
    """`s`: the stocktake with its branch, category and people by name."""
    lang = shop.lang
    w = WORDS[lang]

    def named(ar: str | None, en: str | None) -> str:
        return (lang == "en" and en) or ar or ""

    def number(value: Decimal | None, sign: bool = False) -> str:
        return "" if value is None else _signed(sheet.quantity(abs(value)), value, sign)

    def money(value: Decimal, sign: bool = False) -> str:
        return _signed(f"{abs(value):,.2f}", value, sign)

    def unit(x: dict) -> str:
        return "" if x["unit"].strip() in PIECES else f' <small>{sheet.beside(x["unit"].strip())}</small>'

    def cells(kind: str, x: dict) -> list[str]:
        if kind == FIRST:
            costed = x["unit_cost"] > 0
            return [number(x["on_hand"]) + unit(x), money(x["unit_cost"]) if costed else "", money(x["value"]) if costed else ""]
        return [number(x["expected"]), number(x["counted"]), number(x["difference"], True) + unit(x), money(x["value"], True)]

    def table(kind: str, end: str) -> str:
        found = [x for x in review["lines"] if x["status"] == kind]
        heads = ("counted", "cost", "value") if kind == FIRST else ("expected", "counted", "difference", "value")
        whole = [abs(x["difference"] or 0) == x["to_opening"] > 0 for x in found]
        note = w["righted"] if all(whole) else w["some"] if any(x["to_opening"] for x in found) else ""

        def mark(x: dict, right: bool) -> str:
            if all(whole) or not x["to_opening"]:
                return ""
            return f'<small>{h(w["mark"]) if right else h(w["part"]).format(n=number(x["to_opening"]))}</small>'

        rows = "".join(f'<tr><td class="ix">{at}</td><td class="nm"><b dir="auto">{h(named(x["name"], x["name_en"]))}</b>{mark(x, right)}</td>'
                       + "".join(f'<td class="n">{c}</td>' for c in cells(kind, x)) + "</tr>" for at, (x, right) in enumerate(zip(found, whole, strict=True), 1))
        total = money(sum((x["value"] for x in found), Decimal(0)), kind != FIRST)
        return (f'<h2 class="part">{h(w[kind])}</h2>' + (f'<p class="why">{h(note)}</p>' if note else "") + f'<table class="lines"><thead><tr><th class="ix">#</th><th>{h(w["product"])}</th>'
                + "".join(f'<th class="n">{h(w[c])}</th>' for c in heads) + f"</tr></thead><tbody>{rows}"
                f'<tr class="all"><td></td><td colspan="{len(heads)}">{h(w["total"])}</td><td class="n">{total} <small>{h(sheet.currency(shop))}</small></td></tr>'
                + (f'<tr class="end"><td colspan="{len(heads) + 2}">{end}</td></tr>' if end else "") + "</tbody></table>")

    what = {"category": named(s["category_name"], s["category_name_en"]), "shelf": f'{w["shelf"]} {s["shelf"]}'}.get(s["scope"]) or w[s["scope"]]
    people = Html((", " if lang == "en" else "، ").join(f"<bdi>{h(name)}</bdi>" for name in s["counted_by"]))
    same = f'<p>{h(w["same"])}: {review["totals"]["same"]}</p>' if review["totals"]["same"] else ""
    comma = ", " if lang == "en" else "، "
    phones = comma.join(f'<bdi>{h(p["full_name"])}</bdi> ({h(w["seen"])} {sheet.moment(p["last_seen_at"], lang)})' for p in review["phones"])

    def after(added: bool) -> str:
        return comma.join(f'<bdi>{h(named(x["name"], x["name_en"]))}</bdi> '
                          f'{number(x["difference"], True) if added else number(sum(x["by_person"].values(), Decimal(0)))}{unit(x)}'
                          for x in review["late_lines"] if (x["decision"] == "added") is added)

    said = ("" if review["phones_known"] else f'<p>{h(w["unknown"])}</p>') + "".join(f"<p>{h(w[k])}: {v}</p>" for k, v in (("without", phones), ("late", after(False)), ("added", after(True))) if v)
    end = f'{same}{said}<footer class="foot"><p class="sign">{h(w["sign_by"])}</p><p class="sign">{h(w["sign_owner"])}</p></footer>'
    kinds = [k for k in (DIFFERENCE, GONE, FIRST) if any(x["status"] == k for x in review["lines"])]
    return sheet.page(
        shop, w["title"], str(s["number"]), CSS,
        sheet.heading(shop, w["title"], under=(Html(f'{h(w["no"])} <b>{s["number"]}</b>'), sheet.moment(s["closed_at"], lang))),
        sheet.party(w["what"], what, (s["warehouse_name"],),
                    (w["by"], people, Html(f'{h(w["ok"])}: <bdi>{h(s["closed_by_name"])}</bdi>'))),
        *(table(k, end if k == kinds[-1] else "") for k in kinds), "" if kinds else f'<p>{h(w["nothing"])}</p>{end}',
        many=len(review["lines"]) > MANY, dialog=True)
