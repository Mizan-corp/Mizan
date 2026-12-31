"""An employee's payslip, on A4 or on the till's roll, from the shared parts of both (platform/printing/sheet.py,
receipt.py): what they earned and what was taken off, a line each with its reason, the net, and two signatures.

It prints the month's figures as they were stored, and never works them out again. The lines always add up to the net:
what the pay couldn't cover, what someone changed by hand in the month's payroll, and, in a month from before all its
figures were kept, what is missing between them and the net, are lines of their own."""
import re
from dataclasses import dataclass
from decimal import Decimal

from app.activities.general.modules.hr.services import full_salary
from app.activities.general.modules.hr.services.payroll_engine import leave_over_limit
from app.activities.general.modules.hr.services.shift_words import shift_of
from app.platform.printing import receipt, sheet
from app.platform.printing.amount_words import in_words
from app.platform.printing.sheet import Html, Shop, amount, code, h, quantity, text

WORDS = {
    "ar": {"title": "إيصال المرتب", "for": "الموظف", "code": "الكود", "monthly": "المرتب الشهري", "item": "البند", "earned": "المستحق",
           "off": "المخصوم", "net": "الصافي", "payer": "اللي سلّم المرتب", "receiver": "اللي استلمه", "open": "لسه ما اتعتمدش",
           "approved": "اتعتمد", "paid": "اتصرف",
           "base": "المرتب", "overtime": "وقت إضافي", "extra_days": "أيام زيادة", "bonus": "مكافأة", "drawer": "فرق الدرج",
           "late": "تأخير وانصراف بدري", "deduction": "خصم", "advance": "سلفة", "carried": "باقي السلف، بيتخصم الشهر الجاي",
           "bonus_changed": "تعديل على المكافآت", "deduction_changed": "تعديل على الخصم", "changed": "تعديل من الإدارة",
           "uncovered": "خصم المرتب ما غطّاهوش", "rest": "فرق عن الصافي المتسجل", "rest_why": "تفاصيل الشهر ده مش محفوظة كلها", "from_month": "باقي سلفة من مرتب {month}",
           "shortage": "عجز وردية {shift}", "back": "راجع من عجز وردية {shift}", "part": "جزء من {of}", "not_deducted": "التأخير والانصراف بدري {time} الشهر ده، وما اتخصمش عنهم حاجة."},
    "en": {"title": "Payslip", "for": "Employee", "code": "Code", "monthly": "Monthly salary", "item": "Item", "earned": "Earned",
           "off": "Deducted", "net": "Net pay", "payer": "Paid by", "receiver": "Received by", "open": "Not approved yet",
           "approved": "Approved", "paid": "Paid",
           "base": "Salary", "overtime": "Overtime", "extra_days": "Extra days", "bonus": "Bonus", "drawer": "Drawer difference",
           "late": "Lateness and early leave", "deduction": "Deduction", "advance": "Advance", "carried": "Rest of the advances, deducted next month",
           "bonus_changed": "Change to the bonuses", "deduction_changed": "Change to the deductions", "changed": "Changed by management",
           "uncovered": "Deductions the pay couldn't cover", "rest": "Difference from the net on record", "rest_why": "Not all of this month's details were kept", "from_month": "Rest of an advance from {month}'s pay",
           "shortage": "Shortage, shift of {shift}", "back": "Given back: shortage, shift of {shift}", "part": "Part of {of}", "not_deducted": "Lateness and early leave this month: {time}. Nothing was deducted for it."},
}
_SHEET = """<style>.month{font-size:14pt;color:#111}.lines .n{width:34mm;padding-START:4mm}.lines td.n{font-weight:700}[dir=rtl] .lines .n:last-child{width:1%}[dir=rtl] .made tr:not(.grand) .m{width:var(--wide)}.note{margin-top:4mm;color:#4d4d4d;font-size:9.5pt}
.signs{display:flex;gap:6mm;padding-top:10mm;break-inside:avoid}
.signs .sign{flex:1;width:auto;margin-top:16mm}.signs .sign b{display:block;font-weight:600}
.dense .lines>*>tr>td.n{padding-START:4mm}.dense .sum{margin-top:3mm}.dense .signs{padding-top:1mm}.dense .signs .sign{margin-top:12mm}</style>"""
_ROLL = """.pay{list-style:none;border:solid #000;border-width:.3mm 0;margin:2mm 0 1.5mm;padding:1mm 0}.pay li{padding:1.1mm 0}
.pay p{display:flex;justify-content:space-between;align-items:baseline;gap:3mm}.pay b{font-weight:600}.pay small{display:block;font-size:8.5pt}
.sign{border-top:.3mm solid #000;margin-top:13mm;padding-top:1mm;text-align:center;font-size:9pt}"""
# What Mizan itself writes on a record, to say it in the paper's language: a month's rest of an advance
# (payroll.CARRIED_NOTE) and the difference in a till's shift (pos/service.py). Anything else is somebody's own words.
_CARRIED = re.compile(r"^سلفة مرحّلة من رواتب شهر (\d{4}-\d\d) ")
MANY = 6  # lines from which they are set closer: ten still fit one page


@dataclass(frozen=True)
class Item:
    """A line: what it is, why, and how much. `off`: taken off the pay."""
    name: str
    why: str  # text, or Html
    value: Decimal
    off: bool = False


def cents(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(Decimal("0.01"))


def month_name(month: str, lang: str) -> str:
    return f"{(sheet.EN_MONTHS if lang == 'en' else sheet.AR_MONTHS)[int(month[5:7]) - 1]} {month[:4]}"


def _count(n, one: str, two: str, few: str, many: str) -> str:
    """How many, as Arabic counts them."""
    return one if n == 1 else two if n == 2 else f"{quantity(n)} {few if 3 <= n <= 10 and n == int(n) else many}"


def days_of(n: int, lang: str) -> str:
    return f"{n} day{'' if n == 1 else 's'}" if lang == "en" else _count(n, "يوم واحد", "يومين", "أيام", "يوم")


def day_counts(pay: dict) -> dict[str, int]:
    """How many of the month's days were attended, how many a paid leave, and how many a leave beyond those, as the salary counted them."""
    return {"attended": int(pay["actual_working_days"] or 0), "leave": int(pay["vacation_days"] or 0), "over": leave_over_limit(pay.get("daily_breakdown"))}


def days_said(counts: list[dict[str, int]], lang: str) -> list[str]:
    """The same in words, of one or of everybody together: on the payslip and on every report."""
    attended, leave, over = (sum(n[key] for n in counts) for key in ("attended", "leave", "over"))
    if lang == "en":
        said = (f"{days_of(attended, lang)} attended", leave and f"leave {days_of(leave, lang)}", over and f"{days_of(over, lang)} over the leave limit")
    else:
        said = (f"{days_of(attended, lang)} حضور", leave and f"إجازة {days_of(leave, lang)}",
                over and ("يوم" if over == 1 else days_of(over, lang)) + " فوق حد الإجازات")
    return [x for x in said if x]


def hours_of(n, lang: str) -> str:
    n = Decimal(str(n))
    return f"{quantity(n)} hour{'' if n == 1 else 's'}" if lang == "en" else _count(n, "ساعة واحدة", "ساعتين", "ساعات", "ساعة")


def minutes_of(n: int, lang: str) -> str:
    return f"{n:,} minute{'' if n == 1 else 's'}" if lang == "en" else _count(n, "دقيقة واحدة", "دقيقتين", "دقايق", "دقيقة")


def _record(r: dict, lang: str) -> Item:
    """An advance, a deduction or a bonus, as it was recorded: its day, and what was written with it."""
    w, note = WORDS[lang], (r["note"] or "").strip()
    name, why = w[r["kind"]], [sheet.day(r["date"], lang)]
    if carried := _CARRIED.match(note):
        name, why = w["from_month"].format(month=month_name(carried[1], lang)), []
    elif of := r.get("shift"):  # a shift's shortage (shortages.py)
        name, note = w["shortage" if r["kind"] == "deduction" else "back"].format(shift=shift_of(of["on"], of["at"], of["branch"], lang)), ""
        why = [w["part"].format(of=f"{cents(of['of']):,}")] if r["kind"] == "deduction" and cents(of["of"]) != cents(r["amount"]) else []
    if note and not carried:
        why.append(Html(f'<bdi dir="auto">{h(note)}</bdi>'))
    return Item(name, Html(" · ".join(text(x) for x in why)), cents(r["amount"]), r["kind"] != "bonus")


def _by_hand(what: str, value: Decimal, off: bool, note: str, lang: str) -> Item:
    """What someone changed in the month's payroll, with the note they wrote for the slip. Without one it says only that."""
    return Item(WORDS[lang][what], Html(f'<bdi dir="auto">{h(note)}</bdi>'), value, off) if note else Item(WORDS[lang]["changed"], "", value, off)


def _records(kind: str, total: Decimal, records: list[dict], kept: bool, note: str, lang: str) -> list[Item]:
    """The records behind a stored total. `kept`: they are what it was calculated from, so a difference in the bonuses or
    the deductions was typed by hand. Otherwise records that don't add up to the total aren't its own: it stands alone."""
    items, off = [_record(r, lang) for r in records if r["kind"] == kind], kind != "bonus"
    rest = total - sum((i.value for i in items), Decimal(0))
    if not rest:
        return items
    if kept and kind != "advance":
        return [*items, _by_hand(f"{kind}_changed", rest, off, note, lang)]
    return [Item(WORDS[lang][kind], "", total, off)] if total else []


def lines(pay: dict, records: list[dict], note: str, lang: str, *, kept: bool = True, sums: dict[str, str] | None = None) -> list[Item]:
    """What makes the net, earnings first. `sums`: how a line was worked out, after its reason."""
    w, days, sums = WORDS[lang], pay.get("daily_breakdown") or [], sums or {}

    def why_of(key: str, why: str) -> str:
        return Html(" · ".join(text(x) for x in (why, sums.get(key)) if x))

    if paid := full_salary.worked(days):
        why = full_salary.words(paid, lang)
    else:
        why = days_said([day_counts(pay)], lang)
        if pay["total_hours"] and not any(d.get("no_shift") for d in days):
            why.insert(1, hours_of(pay["total_hours"], lang))
        why = " · ".join(why)
    late = sum(int(pay.get(k) or 0) for k in ("lateness_minutes", "early_leave_minutes", "missing_scan_minutes"))
    variance = cents(pay.get("drawer_variance"))
    # Before v97 the part of the salary earned wasn't stored: the salary is, and what is missing shows below.
    base = pay["base_pay"] if pay.get("base_pay") is not None else pay["base_salary"]
    items = [Item(w["base"], why_of("base", why), cents(base)),
             Item(w["overtime"], why_of("overtime", hours_of(pay["overtime_hours"] or 0, lang)), cents(pay["overtime_pay"])),
             Item(w["extra_days"], why_of("extra_days", days_of(pay["bonus_days"] or 0, lang)), cents(pay["bonus_payment"])),
             *_records("bonus", cents(pay["bonus"]), records, kept, note, lang),
             _by_hand("drawer", max(variance, Decimal(0)), False, note, lang),
             Item(w["late"], why_of("late", minutes_of(late, lang) if late else ""), cents(pay["lateness_deduction"]), True),
             *_records("deduction", cents(pay["deductions"]), records, kept, note, lang),
             _by_hand("drawer", max(-variance, Decimal(0)), True, note, lang),
             *_records("advance", cents(pay["advances"]), records, kept, note, lang),
             Item(w["carried"], "", -cents(pay.get("advances_carried")), True)]
    items = [items[0], *(i for i in items[1:] if i.value)]
    net = cents(pay["net_salary"])
    if rest := net - sum(-i.value if i.off else i.value for i in items):
        items.append(Item(w["uncovered"], "", -rest, True) if rest > 0 and not net else Item(w["rest"], w["rest_why"], abs(rest), rest < 0))
    return items


def not_deducted(pay: dict, lang: str) -> str:
    """The time missing from the shifts, when it was paid: no rule says to deduct it."""
    late = int(pay.get("lateness_minutes") or 0) + int(pay.get("early_leave_minutes") or 0)
    credited = any(d.get("credited_hours") for d in pay.get("daily_breakdown") or [])
    return WORDS[lang]["not_deducted"].format(time=minutes_of(late, lang)) if late and credited and not cents(pay["lateness_deduction"]) else ""


def who(employee: dict, lang: str) -> list[str]:
    """What they do and their code, under the name."""
    return [employee.get("position") or "", Html(f'{h(WORDS[lang]["code"])} {code(employee["emp_code"])}') if employee.get("emp_code") else ""]


def said_of(approved, paid, lang: str) -> str:
    """When the month was paid, or approved; "" for one that isn't yet."""
    w = WORDS[lang]
    return f"{w['paid']} {sheet.day(paid, lang)}" if paid else f"{w['approved']} {sheet.day(approved, lang)}" if approved else ""


def table(shop: Shop, items: list[Item], net: Decimal, after: str = "") -> str:
    """The lines on a sheet, and at their end the sums, the net and `after`."""
    lang, w, some = shop.lang, WORDS[shop.lang], any(i.off for i in items)  # nothing taken off: no column for it

    def taken(i: Item) -> str:
        return f'<td class="n">{amount(i.value) if i.off else ""}</td>' if some else ""

    rows = [f'<tr><td class="ix">{at}</td><td class="nm"><b>{h(i.name)}</b>{f"<small>{text(i.why)}</small>" if i.why else ""}</td>'
            f'<td class="n">{"" if i.off else amount(i.value)}</td>{taken(i)}</tr>' for at, i in enumerate(items, 1)]
    sums = totals(items, lang)
    # The sums' figures are as wide as the longest: in Arabic they end at the page's edge, as the net does.
    wide = max((sum(1 if x.isdigit() or x == "-" else 0.45 for x in f"{value:,.2f}") for _, value in sums), default=0)
    # The net and the signatures never stand on a page without a line, as in sheet.lines.
    rows[-1:] = ['</tbody><tbody class="last">', *rows[-1:], f'<tr><td class="end" colspan="{3 + some}"><div class="made" style="--wide:{wide:.2f}ch">'
                 f'{sheet.sums(shop, sums, w["net"], net)}</div>{after}</td></tr>']
    return (f'<table class="lines"><thead><tr><th class="ix">#</th><th>{h(w["item"])}</th><th class="n">{h(w["earned"])}</th>'
            f'{f"""<th class="n">{h(w["off"])}</th>""" if some else ""}</tr></thead><tbody>{"".join(rows)}</tbody></table>')


def totals(items: list[Item], lang: str) -> list[tuple[str, Decimal]]:
    earned, off = (sum((i.value for i in items if i.off is side), Decimal(0)) for side in (False, True))
    return [(WORDS[lang]["earned"], earned), (WORDS[lang]["off"], -off)] if off else []


def slip(shop: Shop, employee: dict, month: str, pay: dict, records: list[dict], *, kept: bool = True, note: str = "", approved=None,
         paid=None, width: str | None = None) -> str:
    """`pay`: the month's entry as it is stored, or the engine's result; `records`: the advances, deductions and bonuses in
    it, with their `kind`, and `kept`, whether they are what it was calculated from; `note`: written for the slip when it was
    changed by hand; `approved` and `paid`: when the month was. `width`: of the roll, or None for A4."""
    lang, w = shop.lang, WORDS[shop.lang]
    items, net = lines(pay, records, (note or "").strip(), lang, kept=kept), cents(pay["net_salary"])
    named, said, works, late_said = month_name(month, lang), said_of(approved, paid, lang), who(employee, lang), not_deducted(pay, lang)
    void = "" if said else w["open"]
    signs = [(w["payer"], ""), (w["receiver"], employee["name"])]
    file = f"{employee['name']} · {named}"
    if width:
        rows = "".join(f'<li><p><b>{h(i.name)}</b>{amount(-i.value if i.off else i.value)}</p>{f"<small>{text(i.why)}</small>" if i.why else ""}</li>' for i in items)
        monthly = Html(f'{h(w["monthly"])}: {amount(pay["base_salary"])}')
        return receipt.page(
            shop, w["title"], file, receipt.heading(shop),
            receipt.about(w["title"], under=(Html(f"<b>{h(named)}</b>"), Html(f'<b dir="auto">{h(employee["name"])}</b>'), *works, monthly, said), void=void),
            f'<ul class="pay">{rows}</ul>', receipt.sums(shop, totals(items, lang), w["net"], net),
            "".join(f"<p>{h(x)}</p>" for x in (in_words(net, lang, shop.currency), late_said) if x),
            "".join(f'<p class="sign">{h(label)}{f": <bdi>{h(name)}</bdi>" if name else ""}</p>' for label, name in signs), width=width, css=_ROLL)
    signed = "".join(f'<p class="sign">{h(label)}<b dir="auto">{h(name) or "&nbsp;"}</b></p>' for label, name in signs)
    monthly = Html(f'{amount(pay["base_salary"])} <small>{h(sheet.currency(shop))}</small>')
    return sheet.page(
        shop, w["title"], file, sheet.style(shop, _SHEET),
        sheet.heading(shop, w["title"], under=(Html(f'<b class="month">{h(named)}</b>'), said), void=void),
        sheet.party(w["for"], employee["name"], (Html(" · ".join(text(x) for x in works if x)),), state=(w["monthly"], monthly, "")),
        table(shop, items, net, f'{f"""<p class="note">{h(late_said)}</p>""" if late_said else ""}<div class="signs">{signed}</div>'),
        many=len(items) > MANY, dialog=True)
