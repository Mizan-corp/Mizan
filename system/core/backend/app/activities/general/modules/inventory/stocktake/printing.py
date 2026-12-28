"""An approved stocktake on paper: what was counted, what changed, and two signatures."""
from decimal import Decimal

from app.activities.general.modules.inventory.stocktake.approval import DIFFERENCE, FIRST, GONE, PIECES
from app.platform.printing.roll import sheet_page
from app.platform.printing.routes import ar_num, ar_qty, fmt_dt, h

WORDS = {
    "ar": {"title": "محضر جرد", "no": "رقم", "what": "اللي اتجرد", "by": "عدّ", "ok": "اعتمد", "product": "الصنف", "expected": "المفروض",
           "counted": "العدد", "difference": "الفرق", "cost": "التكلفة", "value": "القيمة", "total": "الإجمالي", "sign_by": "توقيع اللي عدّ",
           "sign_owner": "توقيع صاحب المحل", "same": "مطابق", "nothing": "كل اللي اتجرد قبل كده طلع مطابق.", "egp": "ج.م",
           "all": "كل المحل", "uncounted": "اللي لسه ما اتجردش", "shelf": "رف", DIFFERENCE: "الفرق", GONE: "مفيش منه",
           FIRST: "أول مرة يتجرد (رصيد أول المدة)"},
    "en": {"title": "Stock count record", "no": "No.", "what": "What", "by": "Counted by", "ok": "Approved by", "product": "Product",
           "expected": "Expected", "counted": "Counted", "difference": "Difference", "cost": "Cost", "value": "Value", "total": "Total",
           "sign_by": "Counted by (signature)", "sign_owner": "Owner’s signature", "same": "Matching",
           "nothing": "Everything counted before matched.", "egp": "EGP", "all": "The whole shop", "uncounted": "Never counted before",
           "shelf": "Shelf", DIFFERENCE: "Differences", GONE: "None left", FIRST: "Counted for the first time (opening stock)"},
}
CSS = """body{font:13px/1.6 'IBM Plex Sans Arabic',system-ui,sans-serif;color:#262321;margin:0;padding:24px;background:#fff}
main{max-width:760px;margin:auto}header{display:flex;justify-content:space-between;gap:16px;border-bottom:2px solid #262321;padding-bottom:10px;margin-bottom:12px}
h1{font-size:20px;margin:0}h2{font-size:14px;margin:20px 0 6px}p{margin:0}table{width:100%;border-collapse:collapse}thead{display:table-header-group}
tr{break-inside:avoid}th,td{border:1px solid #C9BFB6;padding:4px 8px;text-align:start}th{font-weight:600}th.n,td.n{white-space:nowrap;text-align:end}
tfoot td{font-weight:600}.sign{display:flex;gap:40px;margin-top:56px;break-inside:avoid}.sign span{flex:1;border-top:1px solid #262321;padding-top:6px}
@media print{body{padding:0}}"""


def _signed(text: str, value: Decimal, sign: bool) -> str:
    return f'<bdi dir="ltr">{"+" if sign and value > 0 else ""}{text}</bdi>'


def record(shop: str, s: dict, review: dict, lang: str) -> str:
    """`s`: the stocktake with its branch, category and people by name."""
    w = WORDS[lang]
    people = ("، " if lang == "ar" else ", ").join(f"<bdi>{h(name)}</bdi>" for name in s["counted_by"])
    closed = fmt_dt(s["closed_at"])  # with the Arabic ص and م
    if lang != "ar":
        closed = closed.replace("ص", "AM").replace("م", "PM")

    def number(value: Decimal | None, sign: bool = False) -> str:
        return "" if value is None else _signed(ar_qty(value), value, sign)

    def money(value: Decimal, sign: bool = False) -> str:
        return f'{_signed(ar_num(value), value, sign)} {w["egp"]}'

    def unit(x: dict) -> str:
        return "" if x["unit"].strip() in PIECES else h(x["unit"])

    def cells(kind: str, x: dict) -> list[str]:
        if kind == FIRST:
            costed = x["unit_cost"] > 0
            return [f'{number(x["on_hand"])} {unit(x)}', money(x["unit_cost"]) if costed else "", money(x["value"]) if costed else ""]
        return [number(x["expected"]), number(x["counted"]), f'{number(x["difference"], True)} {unit(x)}', money(x["value"], True)]

    def table(kind: str) -> str:
        lines = [x for x in review["lines"] if x["status"] == kind]
        if not lines:
            return ""
        heads = ("counted", "cost", "value") if kind == FIRST else ("expected", "counted", "difference", "value")
        rows = "".join(f'<tr><td>{h((lang == "en" and x["name_en"]) or x["name"])}</td>'
                       + "".join(f'<td class="n">{c}</td>' for c in cells(kind, x)) + "</tr>" for x in lines)
        total = money(sum((x["value"] for x in lines), Decimal(0)), kind != FIRST)
        return (f'<h2>{w[kind]}</h2><table><thead><tr><th>{w["product"]}</th>{"".join(f'<th class="n">{w[c]}</th>' for c in heads)}</tr></thead>'
                f'<tbody>{rows}</tbody><tfoot><tr><td colspan="{len(heads)}">{w["total"]} ({len(lines)})</td><td class="n">{total}</td></tr></tfoot></table>')

    what = {"category": h((lang == "en" and s["category_name_en"]) or s["category_name"]),
            "shelf": f'{w["shelf"]} {h(s["shelf"])}'}.get(s["scope"]) or w[s["scope"]]
    tables = table(DIFFERENCE) + table(GONE) + table(FIRST) or f'<p>{w["nothing"]}</p>'
    same = f'<p>{w["same"]}: {review["totals"]["same"]}</p>' if review["totals"]["same"] else ""
    return f"""<!doctype html><html lang="{lang}" dir="{'rtl' if lang == 'ar' else 'ltr'}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{w['title']} {s['number']}</title><style>{CSS}</style>{sheet_page('A4', 12)}</head><body><main>
<header><div><h1>{w['title']}</h1><p>{h(shop)} · {h(s['warehouse_name'])}</p></div><p>{w['no']} {s['number']}<br>{closed}</p></header>
<p>{w['what']}: {what}</p><p>{w['by']}: {people}</p>
<p>{w['ok']}: {h(s['closed_by_name'])}</p>{tables}{same}
<div class="sign"><span>{w['sign_by']}</span><span>{w['sign_owner']}</span></div></main></body></html>"""
