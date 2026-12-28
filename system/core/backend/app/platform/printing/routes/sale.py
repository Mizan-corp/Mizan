import uuid

from fastapi import Depends
from fastapi.responses import HTMLResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import get_print_user
from app.platform.tenancy import clock
from app.platform.tenancy.context import bound_tenant_id

from . import _make_pdf, PaperSize, ar_egp, ar_qty, fmt_date, fmt_dt, get_settings, guard, h, not_found, router, store_of, top_band, wrap

# Who prints a sale: the counter (pos), sales, and the accountant opening an entry's document.
SALE_PERMS = ("sales", "pos", "accounting:view")


async def _field_labels(db: AsyncSession) -> tuple[dict, dict]:
    """Labels of the workspace's sale-line and sale fields (ADR-006 phase 4): what to print."""
    from app.framework.fields import fields_for
    from app.framework.hooks import workspace_activity

    activity = await workspace_activity(db)
    return ({f["key"]: f for f in await fields_for(db, "sale_line", activity)},
            {f["key"]: f for f in await fields_for(db, "sale", activity)})


def _extra_text(extra, fields: dict, yes: str = "نعم") -> str:
    """'Batch: B1 · Expiry: 2027-07-30' from a record's extra values, in field order."""
    if isinstance(extra, str):
        import json

        extra = json.loads(extra or "{}")
    parts = []
    for key, field in fields.items():
        value = (extra or {}).get(key)
        if value in (None, "", False):
            continue
        shown = yes if value is True else (fmt_date(value) if field.get("type") == "date" else value)
        parts.append(f"{h(field.get('label') or key)}: {h(str(shown))}")
    return " · ".join(parts)


def _sub(text_: str) -> str:
    return f'<div style="font-size:8.5px;color:#6b7280;margin-top:1px">{text_}</div>' if text_ else ""


def _vat_rows(sale: dict, items: list[dict]) -> str:
    """The stored VAT of a document (ADR-014 D6), never worked out again: the value before VAT, the
    VAT and the total, as rows of the totals table. Empty when the document has no VAT data (the
    workspace wasn't VAT-registered when it was issued)."""
    if not any(i.get("tax_code") for i in items):
        return ""
    tax = float(sale.get("tax_amount") or 0)
    total = float(sale.get("net_total") or 0)
    cell = "padding:4px 12px;font-size:10px;border-bottom:1px solid #e8e8e8;white-space:nowrap"
    return (f'<tr><td style="{cell};color:#555">الإجمالي قبل الضريبة</td><td style="{cell};font-weight:700;text-align:left">{ar_egp(total - tax)}</td></tr>'
            f'<tr><td style="{cell};color:#555">ضريبة القيمة المضافة</td><td style="{cell};font-weight:700;text-align:left">{ar_egp(tax)}</td></tr>')


def _delivery_row(sale: dict) -> str:
    """A website order's delivery fee, on a row of its own among the totals (it is no product line)."""
    fee = float(sale.get("delivery_fee") or 0)
    cell = "padding:4px 12px;font-size:10px;border-bottom:1px solid #e8e8e8;white-space:nowrap"
    return (f'<tr><td style="{cell};color:#555">التوصيل</td><td style="{cell};font-weight:700;text-align:left">{ar_egp(fee)}</td></tr>'
            if fee else "")


def _tax_number_line(sale_items: list[dict], s: dict) -> str:
    from app.platform.settings.vat import format_tax_number

    if not any(i.get("tax_code") for i in sale_items) or not s.get("tax_number"):
        return ""
    return f'<div class="party-detail">رقم التسجيل الضريبي: <span dir="ltr">{h(format_tax_number(s.get("tax_number")))}</span></div>'


def _line_tax(it: dict) -> str:
    if not it.get("tax_code"):
        return ""
    rate = float(it.get("tax_rate") or 0)
    label = {"zero": "صفر", "exempt": "معفى"}.get(it["tax_code"], f"{rate:g}%")
    return _sub(f"ض.ق.م {h(label)}: {ar_egp(float(it.get('tax_amount') or 0))}")


# The lines table of a sale, a quotation and a return: a cell per heading on every line, so a total
# never prints under «الخصم». `_line_rows` fills the headings in this order.
_LINE_HEAD = """<thead><tr>
      <th style="text-align:center;white-space:nowrap">#</th>
      <th style="width:100%">اسم الصنف</th>
      <th style="text-align:center;white-space:nowrap">سعر الوحدة</th>
      <th style="text-align:center;white-space:nowrap">الكمية</th>
      <th style="text-align:center;white-space:nowrap">الوحدة</th>
      <th style="text-align:center;white-space:nowrap">الخصم</th>
      <th style="text-align:left;white-space:nowrap">الإجمالي</th>
    </tr></thead>"""


def _line_rows(items: list[dict], line_fields: dict) -> str:
    rows = ""
    for idx, it in enumerate(items, 1):
        disc = float(it.get('discount') or 0)
        line = float(it['qty']) * float(it['unit_price']) - disc
        rows += f"""<tr>
          <td style="color:#9ca3af;font-size:9px;text-align:center;white-space:nowrap">{idx}</td>
          <td><div class="td-name">{h(it['product_name'])}</div>{_sub(_extra_text(it.get('extra'), line_fields))}{_line_tax(it)}</td>
          <td style="text-align:center;white-space:nowrap;color:#374151">{ar_egp(float(it['unit_price']))}</td>
          <td style="text-align:center;white-space:nowrap;color:#374151">{ar_qty(it['qty'])}</td>
          <td style="text-align:center;white-space:nowrap;color:#6b7280">{h(it.get('unit',''))}</td>
          {f'<td style="text-align:center;white-space:nowrap;color:#dc2626">({ar_egp(disc)})</td>' if disc else '<td style="text-align:center;color:#9ca3af">—</td>'}
          <td style="text-align:left;white-space:nowrap">{ar_egp(line)}</td>
        </tr>"""
    return rows


@router.get("/sale/{sale_id}", response_class=HTMLResponse)
async def print_sale(sale_id: uuid.UUID,
                     db: AsyncSession = Depends(get_db), user=Depends(get_print_user)):
    s = await get_settings(db)
    store = store_of(s)

    row = await db.execute(text("""
        SELECT sa.*, COALESCE(c.name, o.customer_name) as customer_name, COALESCE(c.phone, o.customer_phone) as customer_phone,
               COALESCE(c.address, o.delivery_address) as customer_address,
               w.name as warehouse_name, u.full_name as created_by_name,
               cashier.full_name as cashier_name
        FROM sales sa
        LEFT JOIN customers c ON c.id = sa.customer_id
        LEFT JOIN storefront_orders o ON o.id = COALESCE(sa.order_id, (SELECT r.order_id FROM sales r WHERE r.id = sa.return_of))
        LEFT JOIN warehouses w ON w.id = sa.warehouse_id
        LEFT JOIN users u ON u.id = sa.created_by
        LEFT JOIN users cashier ON cashier.id = sa.cashier_id
        WHERE sa.id = :id
    """), {"id": sale_id})
    sale = row.fetchone()
    if not sale:
        raise not_found("الفاتورة")
    sale = dict(sale._mapping)
    await guard(db, user, SALE_PERMS, [sale.get("warehouse_id")], "ليس لديك صلاحية طباعة الفواتير")

    items_row = await db.execute(text("""
        SELECT si.*, p.name as product_name, p.unit
        FROM sale_items si JOIN products p ON p.id = si.product_id
        WHERE si.tenant_id = :tid AND si.sale_id = :id ORDER BY si.id
    """), {"tid": bound_tenant_id(), "id": sale_id})
    items = [dict(r._mapping) for r in items_row.fetchall()]
    line_fields, sale_fields = await _field_labels(db)
    sale_extra = _extra_text(sale.get("extra"), sale_fields)

    is_q = sale['status'] == 'quotation'
    is_return = sale['status'] == 'returned'

    if is_return:
        doc_label = "مستند مرتجع"
        orig_inv = None
        if sale.get('return_of'):
            # A return document names the sale it returns (ADR-014 D4).
            orig_inv = h((await db.execute(text("SELECT invoice_number FROM sales WHERE id = :id"),
                                           {"id": sale['return_of']})).scalar() or "")
        elif str(sale['invoice_number']).startswith("RET-"):
            for ln in (sale.get('notes') or '').split(','):
                if 'مرتجع جزئي من' in ln:
                    orig_inv = h(ln.split('مرتجع جزئي من')[-1].strip())
                    break
        else:
            orig_inv = h(sale['invoice_number'])

        subtotal = sum(float(i['qty']) * float(i['unit_price']) - float(i.get('discount',0)) for i in items)
        # A return document's net total includes its share of the invoice discount.
        total = float(sale['net_total']) if sale.get('return_of') else subtotal

        rows_html = _line_rows(items, line_fields)

        customer_name = h(sale.get('customer_name')) or 'عميل نقدي'
        customer_detail = h('  ·  '.join(filter(None, [sale.get('customer_phone',''), sale.get('customer_address','')])))

        pmt_html = ""
        if sale.get('is_credit') or sale.get('payment_method') == 'credit':
            net = float(sale.get('net_total', 0))
            paid = float(sale.get('paid_amount', 0))
            returned = float(sale.get('returns_total') or 0)
            pmt_html = f"""
            <div style="margin-top:8px;border:1px solid #e2e8f0;border-radius:6px;padding:8px 12px;background:#f8fafc">
              <div style="font-size:9px;font-weight:700;color:#475569;margin-bottom:4px">ملخص الدفع</div>
              <table style="width:100%;border-collapse:collapse;font-size:10px">
                <tr><td style="padding:2px 0;color:#555">طريقة الدفع</td><td style="font-weight:700;text-align:left">آجل</td></tr>
                <tr><td style="padding:2px 0;color:#555">المدفوع</td><td style="font-weight:700;text-align:left;color:#16a34a">{ar_egp(paid)}</td></tr>
                <tr><td style="padding:2px 0;color:#555">المتبقي</td><td style="font-weight:700;text-align:left;color:#dc2626">{ar_egp(max(0, net - returned - paid))}</td></tr>
              </table>
            </div>"""

        emp = h(sale.get('created_by_name') or sale.get('cashier_name') or '—')
        now = clock.stamp('%d/%m/%Y  %I:%M %p').replace('AM', 'ص').replace('PM', 'م')
        header_meta = f"""
        <div style="font-size:9px;color:#6b7280;text-align:left;margin-bottom:6px;line-height:1.6">
          التاريخ: {fmt_dt(sale['created_at'])} &nbsp;|&nbsp; الموظف: {emp}
          {f'&nbsp;|&nbsp; الفاتورة الأصلية: {orig_inv}' if orig_inv else ''}
        </div>"""

        body = f"""
{top_band(store, doc_label, sale['invoice_number'], fmt_date(sale['created_at']))}
<div class="body">
  {header_meta}
  <table style="width:100%;border-collapse:collapse;margin-bottom:6px">
    <tr>
      <td style="width:100%;padding:6px 10px;border:1px solid #ccc;border-right:2px solid #111;vertical-align:top">
        <div class="party-label">العميل</div>
        <div class="party-name">{customer_name}</div>
        {f'<div class="party-detail">{customer_detail}</div>' if customer_detail else ''}
        {_tax_number_line(items, s)}
      </td>
    </tr>
  </table>
  <div class="tbl-label">الأصناف المرتجعة</div>
  <table>
    {_LINE_HEAD}
    <tbody>{rows_html}</tbody>
  </table>
  {pmt_html}
  <div class="totals-section" style="margin-top:6px">
    <table style="border-collapse:collapse;border:1px solid #ccc;width:auto">
      {_delivery_row(sale)}
      {_vat_rows(sale, items)}
      <tr style="background:#111">
        <td style="padding:6px 12px;font-size:10px;font-weight:600;color:rgba(255,255,255,.7);white-space:nowrap">إجمالي المرتجع</td>
        <td style="padding:6px 12px;font-size:13px;font-weight:900;color:#fff;white-space:nowrap;text-align:left">{ar_egp(total)}</td>
      </tr>
    </table>
  </div>
  <div class="sale-footer_info"><table style="width:100%;border-collapse:collapse;font-size:inherit"><tr><td style="text-align:right;white-space:nowrap;padding:2pt 0">طُبع: {now}</td><td style="text-align:left;white-space:nowrap;padding:2pt 0">{'  '.join(h(c.get('name','')) + ': ' + h(c.get('phone','')) for c in store.get('contacts',[]) if c.get('phone'))}</td></tr></table></div>
</div>"""
        return HTMLResponse(wrap(body, f"{doc_label} — {sale['invoice_number']}"))

    has_vat = any(i.get("tax_code") for i in items)
    doc_label = "عرض سعر" if is_q else ("فاتورة ضريبية" if has_vat else "فاتورة مبيعات")
    st_map = {"confirmed": ("مؤكدة","b-green"), "quotation": ("عرض سعر","b-yellow"),
              "returned": ("مرتجعة","b-red"), "cancelled": ("ملغاة","b-red")}
    st_lbl, st_cls = st_map.get(sale['status'], (sale['status'], "b-blue"))

    subtotal = sum(float(i['qty']) * float(i['unit_price']) - float(i.get('discount',0)) for i in items)
    disc = float(sale.get('discount_amount', 0))
    rounding = float(sale.get('rounding_amount') or 0)  # part of the discount
    given = round(disc - rounding, 2)
    # What the document says it costs (with VAT added on top when prices exclude it).
    total = float(sale.get('net_total') or 0) if items else subtotal - disc

    rows_html = _line_rows(items, line_fields)

    customer_name = h(sale.get('customer_name')) or 'عميل نقدي'
    customer_detail = h('  ·  '.join(filter(None, [sale.get('customer_phone',''), sale.get('customer_address','')])))

    body = f"""
{top_band(store, doc_label, sale['invoice_number'], fmt_date(sale['created_at']))}
<div class="body">
  <table style="width:100%;border-collapse:collapse;margin-bottom:6px">
    <tr>
      <td style="width:42%;padding:6px 10px;border:1px solid #ccc;border-right:2px solid #111;vertical-align:top">
        <div class="party-label">{'عرض سعر لـ' if is_q else 'فاتورة إلى'}</div>
        <div class="party-name">{customer_name}</div>
        {f'<div class="party-detail">{customer_detail}</div>' if customer_detail else ''}
        {f'<div class="party-detail">{sale_extra}</div>' if sale_extra else ''}
      </td>
      <td style="width:42%;padding:6px 10px;border:1px solid #ccc;border-right:none;vertical-align:top">
        <div class="party-label">صادرة من</div>
        <div class="party-name">{h(sale.get('warehouse_name','—'))}</div>
        <div class="party-detail">{h(store['name'])}</div>
        {_tax_number_line(items, s)}
      </td>
      <td style="width:16%;padding:6px 10px;border:1px solid #ccc;border-right:none;vertical-align:middle;text-align:center">
        <div class="party-label">الحالة</div>
        <div style="margin-top:3px"><span class="badge {st_cls}">{h(st_lbl)}</span></div>
      </td>
    </tr>
  </table>
  <div class="tbl-label">بيان الأصناف</div>
  <table>
    {_LINE_HEAD}
    <tbody>{rows_html}</tbody>
  </table>
  {f'<div class="notes-box"><div class="n-lbl">ملاحظات</div><div class="n-txt">{h(sale["notes"])}</div></div>' if sale.get('notes') else ''}
  <div class="totals-section" style="margin-top:6px">
    <table style="border-collapse:collapse;border:1px solid #ccc;width:auto">
      <tr>
        <td style="padding:4px 12px;font-size:10px;border-bottom:1px solid #e8e8e8;color:#555;white-space:nowrap">المجموع الفرعي</td>
        <td style="padding:4px 12px;font-size:10px;border-bottom:1px solid #e8e8e8;font-weight:700;white-space:nowrap;min-width:90px;text-align:left">{ar_egp(subtotal)}</td>
      </tr>
      {f'<tr><td style="padding:4px 12px;font-size:10px;border-bottom:1px solid #e8e8e8;color:#555;white-space:nowrap">الخصم{f" ({round(given/subtotal*100, 1):.1f}%)" if subtotal > 0 else ""}</td><td style="padding:4px 12px;font-size:10px;border-bottom:1px solid #e8e8e8;font-weight:700;white-space:nowrap;color:#dc2626;text-align:left">({ar_egp(given)})</td></tr>' if given > 0 else ''}
      {f'<tr><td style="padding:4px 12px;font-size:10px;border-bottom:1px solid #e8e8e8;color:#555;white-space:nowrap">خصم تقريب</td><td style="padding:4px 12px;font-size:10px;border-bottom:1px solid #e8e8e8;font-weight:700;white-space:nowrap;color:#dc2626;text-align:left">({ar_egp(rounding)})</td></tr>' if rounding else ''}
      {_delivery_row(sale)}
      {_vat_rows(sale, items)}
      <tr style="background:#111">
        <td style="padding:6px 12px;font-size:10px;font-weight:600;color:rgba(255,255,255,.7);white-space:nowrap">{'الإجمالي شامل الضريبة' if has_vat else 'الإجمالي'}</td>
        <td style="padding:6px 12px;font-size:13px;font-weight:900;color:#fff;white-space:nowrap;text-align:left">{ar_egp(total)}</td>
      </tr>
    </table>
  </div>
  <div class="sale-footer-info"><table style="width:100%;border-collapse:collapse;font-size:inherit"><tr><td style="text-align:right;white-space:nowrap;padding:2pt 0">{(h(sale.get('created_by_name','')) + ' · ' if sale.get('created_by_name') else '') + fmt_dt(sale['created_at'])}</td><td style="text-align:left;white-space:nowrap;padding:2pt 0">{'  '.join(h(c.get('name','')) + ': ' + h(c.get('phone','')) for c in store.get('contacts',[]) if c.get('phone'))}</td></tr></table></div>
</div>"""
    return HTMLResponse(wrap(body, f"{doc_label} — {sale['invoice_number']}"))


@router.get("/pdf/sale/{sale_id}")
async def pdf_sale(sale_id: uuid.UUID, paper_size: PaperSize = None,
                   db: AsyncSession = Depends(get_db), user=Depends(get_print_user)):
    html_resp = await print_sale(sale_id, db, user)
    return await _make_pdf(html_resp, "فاتورة مبيعات", f"sale_{sale_id}.pdf", db, paper_size)
