"""What batches record in the audit trail (app/platform/audit/actions.py)."""
from app.platform.audit.actions import STOCK, Action, Detail, Record

KIND = STOCK
RECORDS = {"batch": Record("products", saved=("product",), page="/products?open={id}", open_ar="افتح الصنف", open_en="Open the product", needs=("inventory",))}
DETAILS = {
    "batch_number": Detail("رقم التشغيلة", "Batch number"),
    "expiry_date": Detail("تاريخ الصلاحية", "Expiry date"),
    "qty": Detail("الكمية", "Quantity", number=True),
}
AUDITED = {
    "batch.date": Action("كتابة تاريخ صلاحية[ «{record}»| دوا]", "Wrote the expiry date of [“{record}”|a medicine]", shows=("batch_number", "expiry_date", "qty")),
}
