"""What selling records in the audit trail (app/platform/audit/actions.py)."""
from app.platform.audit.actions import BELOW_PRICE, CANCELLED, DISCOUNT, MONEY, PEOPLE, SALES, SOLD_SHORT, STOCK, Action, Detail, Look, Record
from app.platform.permissions.roles import ROLE_LABELS, ROLE_LABELS_EN

KIND = SALES
_BEFORE = Look("فلوس اتكتب إنها مدفوعة قبل ميزان", "money written down as paid before Mizan")
_BELOW = """jsonb_path_exists(d, '$.other_prices[*] ? (@.to.double() < @.from.double())')"""
_DRAWER = {"drawer": ("درج الكاشير", "The cash drawer")}
RECORDS = {
    "sale": Record("sales", "invoice_number", saved=("invoice_number", "draft_number")),
    "quotation": Record("sales", "invoice_number", saved=("quotation", "invoice_number")),
    "sold_short": Record("products", saved=("product",), page="/inventory/adjustments?count={id}&branch={branch}",
                         open_ar="عدّ الصنف", open_en="Count it", needs=("inventory",)),
    "held_payment": Record("held_payments", "label"),  # what its module called it: «مقدم صيانة MNT-…»
}
DETAILS = {
    "net_total": Detail("الصافي", "Net total", money=True),
    "discount": Detail("الخصم", "Discount", money=True),
    "discount_amount": Detail("خصم الفاتورة", "Discount on the invoice", money=True),
    "other_prices": Detail("السعر", "Price", money=True, lines=""),
    "amount": Detail("المبلغ", "Amount", money=True),
    "return": Detail("المرتجع", "Return"),
    "paid_into": Detail("الفلوس دخلت", "The money went into", words=_DRAWER),
    "paid_from": Detail("طلعت من", "It came out of", words=_DRAWER),
    "paid_on": Detail("اتدفعت يوم", "Paid on"),
    "first_place": Detail("المكان اللي دخلته", "Where it went in", words={"had_it": ("كان فيه المبلغ، واتختار غيره", "had the amount, and another was chosen")}),
    "out_of": Detail("الفلوس طلعت من", "The money came out of"),  # a return of a bill paid in shares
    "paid_out": Detail("اترد للعميل", "Paid back to the customer", money=True),  # what left that place: the rest came off his account
    "off_account": Detail("اتخصم من حساب العميل", "Taken off the customer’s account", money=True),
    "own_drawer": Detail("درجه", "Their drawer", words={"had_it": ("كان فيه المبلغ، واتختار غيره", "had the amount, and another place was chosen")}),
    "sold_by": Detail("البائع", "Sold by"),
    "missing": Detail("الناقص", "Missing", number=True, listed=("ناقص {n}", "{n} short")),
    "invoice": Detail("الفاتورة", "Invoice"),
    "cashier": Detail("الكاشير", "Cashier"),
    "sold_at": Detail("وقت البيع", "Sold at"),
    "order": Detail("طلب الموقع", "Website order"),
    "customer_id": Detail("العميل", "Customer", private=True),
    "notes": Detail("الملاحظات", "Notes", private=True),
    "balance_before": Detail("المسجل قبل البيع", "In stock before the sale", number=True),
    "sold_qty": Detail("اتباع", "Sold", number=True),
}


def detail_of(key: str) -> Detail | None:
    """A role's highest discount, by the role's code."""
    if key not in ROLE_LABELS:
        return None
    return Detail(f"أقصى خصم % ({ROLE_LABELS[key]})", f"Highest discount % ({ROLE_LABELS_EN[key]})")


def _other_price(ar: str, en: str) -> Action:
    return Action(f"سعر تاني[ لـ «{{product}}»] في {ar}[ {{record}}]", f"[“{{product}}”|Goods] at another price in {en}[ {{record}}]",
                  shows="other_prices", look=BELOW_PRICE, when=_BELOW)


AUDITED = {
    **{f"sale.{step}:other_prices": _other_price("مسودة الفاتورة", "the draft sale") for step in ("create_draft", "update_draft")},
    **{f"quotation.{step}:other_prices": _other_price("عرض السعر", "the quotation") for step in ("create", "update")},
    "sale.create:other_prices": Action("بيع[ «{product}»] بسعر تاني في فاتورة[ {record}]", "[“{product}”|Goods] at another price in invoice[ {record}]",
                                       shows="other_prices", look=BELOW_PRICE, when=_BELOW),
    "sale.create:discount": Action("خصم على فاتورة[ {record}]", "Discount on invoice[ {record}]", shows="discount", look=DISCOUNT),
    "sale.create": Action("فاتورة بيع[ {record}]", "Made invoice[ {record}]", shows="net_total", routine=True),
    "sale.create_draft": Action("مسودة فاتورة جديدة[ {record}]", "New draft sale[ {record}]", shows="net_total", routine=True),
    "sale.update_draft": Action("تعديل مسودة[ {record}]", "Changed the draft sale[ {record}]", shows="net_total", changes=True, routine=True),
    "sale.confirm_draft:discount": Action("خصم على فاتورة[ {record}]", "Discount on invoice[ {record}]", shows="discount", look=DISCOUNT),
    "sale.confirm_draft": Action("تأكيد مسودة الفاتورة[ {record}]", "Confirmed the draft sale[ {record}]", shows="net_total", routine=True),
    "sale.delete": Action("حذف مسودة الفاتورة[ {record}]", "Deleted the draft sale[ {record}]", shows="net_total"),
    **{f"sale.{step}:paid_from": Action(f"{ar} لفاتورة[ {{record}}]، والفلوس طلعت من مكان غير اللي دخلته", f"Returned {en} of invoice[ {{record}}], paid from another place",
                                        shows=("paid_into", "paid_from"), kind=MONEY)
       for step, ar, en in (("return", "مرتجع كامل", "all"), ("partial_return", "مرتجع جزء", "part"))},
    **{f"sale.{step}:out_of": Action(f"{ar} لفاتورة[ {{record}}]، والفلوس طلعت من مكان اختاره", f"Returned {en} of invoice[ {{record}}], paid from a place they chose",
                                     shows=("out_of", "paid_out"), kind=MONEY)
       for step, ar, en in (("return", "مرتجع كامل", "all"), ("partial_return", "مرتجع جزء", "part"))},
    "sale.return": Action("مرتجع كامل لفاتورة[ {record}]", "Returned all of invoice[ {record}]", shows="amount"),
    "sale.partial_return": Action("مرتجع جزء من فاتورة[ {record}]", "Returned part of invoice[ {record}]", shows="amount"),
    "sold_short.record": Action("بيع[ «{record}»| صنف] من غير نت، والمخزون ما كفّاش", "Sold [“{record}”|a product] offline with too little in stock",
                                shows="missing", look=SOLD_SHORT),
    "sale.cancel": Action("إلغاء فاتورة[ {record}]", "Cancelled invoice[ {record}]", shows="net_total", reason="note", look=CANCELLED),
    # Money taken before there is a bill (services/held.py), for the records of any module.
    "held_payment.take": Action("استلام فلوس قبل الفاتورة[: {record}]", "Took money before the invoice[: {record}]", shows="amount", kind=MONEY, routine=True),
    "held_payment.before": Action("كتابة فلوس مدفوعة قبل ميزان[: {record}]", "Wrote down money paid before Mizan[: {record}]", shows="amount", kind=MONEY, look=_BEFORE),
    "held_payment.before_off": Action("شيل فلوس كانت مكتوبة مدفوعة قبل ميزان[: {record}]", "Took off money written as paid before Mizan[: {record}]", shows="amount", reason="note", kind=MONEY, look=_BEFORE),
    "held_payment.correct": Action("تصحيح فلوس مدفوعة قبل الفاتورة[: {record}]", "Corrected money taken before the invoice[: {record}]", shows="amount", reason="note", kind=MONEY),
    "held_payment.give_back:paid_from": Action("رد فلوس مدفوعة قبل الفاتورة[: {record}]، من مكان غير اللي دخلته", "Gave back money taken before the invoice[: {record}], from another place",
                                               shows=("paid_into", "paid_from"), reason="note", kind=MONEY),
    "held_payment.give_back": Action("رد فلوس مدفوعة قبل الفاتورة[: {record}]", "Gave back money taken before the invoice[: {record}]", shows="amount", reason="note", kind=MONEY),
    "held_payment.put_on_account": Action("تحويل فلوس مدفوعة قبل الفاتورة لحساب العميل[: {record}]", "Moved money taken before the invoice to the customer’s account[: {record}]", shows="amount", kind=MONEY),
    "quotation.create": Action("عرض سعر جديد[ {record}]", "New quotation[ {record}]", shows="net_total", routine=True),
    "quotation.update": Action("تعديل عرض السعر[ {record}]", "Changed the quotation[ {record}]", shows="net_total", changes=True, routine=True),
    "quotation.confirm:discount": Action("خصم على فاتورة[ {record}]", "Discount on invoice[ {record}]", shows="discount", look=DISCOUNT),
    "quotation.confirm": Action("تحويل عرض السعر[ {record}] لفاتورة", "Turned the quotation[ {record}] into a sale", shows="net_total", routine=True),
    "quotation.delete": Action("حذف عرض السعر[ {record}]", "Deleted the quotation[ {record}]", shows="net_total"),
    "product.inventory_discrepancy": Action("بيع أكتر من الرصيد[ من «{product_name}»]", "Sold more than the stock[ of “{product_name}”]", shows="sold_qty", kind=STOCK),
    "role.discount_limits": Action("تغيير أقصى خصم للأدوار", "Changed the roles’ highest discount", changes=True, kind=PEOPLE),
}
