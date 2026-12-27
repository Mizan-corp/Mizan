import uuid

from fastapi import Depends
from fastapi.responses import HTMLResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import get_print_user
from app.platform.tenancy import clock
from app.platform.tenancy.context import bound_tenant_id

from . import _make_pdf, PaperSize, ar_egp, ar_num, fmt_date, get_settings, guard, h, not_found, router, store_of, top_band, wrap


@router.get("/purchase/{po_id}", response_class=HTMLResponse)
async def print_purchase(po_id: uuid.UUID,
                         db: AsyncSession = Depends(get_db), user=Depends(get_print_user)):
    """A purchase order or received invoice: `purchases`, in a branch the user reaches."""
    s = await get_settings(db)
    store = store_of(s)
    row = await db.execute(text("""
        SELECT po.*, sup.name as supplier_name, sup.phone as supplier_phone, sup.address as supplier_address,
               w.name as warehouse_name, u.full_name as created_by_name,
               po.amount_paid, po.received_by_name, po.invoice_image_url
        FROM purchase_orders po
        LEFT JOIN suppliers sup ON sup.id = po.supplier_id
        LEFT JOIN warehouses w ON w.id = po.warehouse_id
        LEFT JOIN users u ON u.id = po.created_by
        WHERE po.id = :id
    """), {"id": po_id})
    po = row.fetchone()
    if not po:
        raise not_found("أمر الشراء")
    po = dict(po._mapping)
    await guard(db, user, ("purchases",), [po.get("warehouse_id")], "ليس لديك صلاحية طباعة المشتريات")
    items_row = await db.execute(text("""
        SELECT poi.*, p.name as product_name, p.unit
        FROM purchase_order_items poi JOIN products p ON p.id = poi.product_id
        WHERE poi.tenant_id = :tid AND poi.po_id = :id ORDER BY poi.id
    """), {"tid": bound_tenant_id(), "id": po_id})
    items = [dict(r._mapping) for r in items_row.fetchall()]
    total = sum(float(i['qty_ordered']) * float(i['unit_cost']) for i in items)
    # A received order with VAT data (ADR-014 D6): its stored value without VAT, its VAT, the total.
    has_vat = any(i.get('tax_code') for i in items)
    vat_html, tax_no = "", ""
    if has_vat:
        from app.platform.settings.vat import format_tax_number

        net = sum(float(i.get('net_amount') or 0) for i in items)
        tax = float(po.get('tax_amount') or 0)
        total = net + tax
        vat_html = (f'<div class="t-line"><span class="t-lbl">الإجمالي قبل الضريبة</span><span class="t-val">{ar_egp(net)}</span></div>'
                    f'<div class="t-line"><span class="t-lbl">ضريبة القيمة المضافة (مدخلات)</span><span class="t-val">{ar_egp(tax)}</span></div>')
        if s.get('tax_number'):
            tax_no = f'<div class="party-detail">رقم التسجيل الضريبي: <span dir="ltr">{h(format_tax_number(s.get("tax_number")))}</span></div>'
    st_map = {"draft": ("مسودة","b-yellow"), "received": ("مستلم","b-green"), "cancelled": ("ملغي","b-red")}
    st_lbl, st_cls = st_map.get(po.get('status',''), (po.get('status',''), 'b-blue'))

    rows_html = ""
    for idx, it in enumerate(items, 1):
        line = float(it['qty_ordered']) * float(it['unit_cost'])
        rows_html += f"""<tr>
          <td style="color:#9ca3af;font-size:9px;text-align:center;white-space:nowrap">{idx}</td>
          <td><div class="td-name">{h(it['product_name'])}</div></td>
          <td style="text-align:center;width:90px;color:#374151">{ar_num(float(it['qty_ordered']), 0)} {h(it.get('unit',''))}</td>
          <td style="text-align:center;width:110px;color:#374151">{ar_egp(float(it['unit_cost']))}</td>
          <td style="text-align:left;white-space:nowrap">{ar_egp(line)}</td>
        </tr>"""

    body = f"""
{top_band(store, "فاتورة مشتريات", po['po_number'], fmt_date(po['created_at']))}
<div class="body">
  <div class="parties">
    <div class="party-card buyer">
      <div class="party-label">المورد</div>
<div class="party-name">{h(po.get('supplier_name')) or '— غير محدد —'}</div>
       <div class="party-detail">{h('  ·  '.join(filter(None,[po.get('supplier_phone',''),po.get('supplier_address','')])))}</div>
    </div>
    <div class="party-card">
      <div class="party-label">الجهة المُشترية</div>
<div class="party-name">{h(store['name'])}</div>
       <div class="party-detail">{h('  ·  '.join(filter(None,[store.get('phone',''),store.get('address','')])))}</div>
       {tax_no}
    </div>
  </div>
  <div class="meta-row">
    <div class="meta-cell"><div class="m-lbl">الحالة</div><div class="m-val"><span class="badge {st_cls}">{h(st_lbl)}</span></div></div>
    <div class="meta-cell"><div class="m-lbl">المخزن</div><div class="m-val">{h(po.get('warehouse_name','—'))}</div></div>
    {f'<div class="meta-cell"><div class="m-lbl">أنشأه</div><div class="m-val">{h(po["created_by_name"])}</div></div>' if po.get('created_by_name') else ''}
  {f'<div class="meta-cell"><div class="m-lbl">المبلغ المدفوع</div><div class="m-val" style="color:#16a34a;font-weight:900">{ar_egp(float(po["amount_paid"] or 0))}</div></div>' if po.get('amount_paid') else ''}
  </div>
  <div class="tbl-label">الأصناف المطلوبة</div>
  <table>
    <thead><tr>
      <th style="width:36px;text-align:center">#</th><th>الصنف</th>
      <th style="text-align:center;width:90px">الكمية</th>
      <th style="text-align:center;width:110px">سعر الوحدة</th>
      <th style="text-align:left;width:120px">الإجمالي</th>
    </tr></thead>
    <tbody>{rows_html}</tbody>
  </table>
  <div class="totals-section"><div class="totals-box">
    {vat_html}
    <div class="t-grand"><span class="t-lbl">إجمالي أمر الشراء</span><span class="t-val">{ar_egp(total)}</span></div>
  </div></div>
  {f'<div class="notes-box"><div class="n-lbl">ملاحظات</div><div class="n-txt">{h(po["notes"])}</div></div>' if po.get('notes') else ''}
</div>
<div class="doc-footer">
  <div class="sig"><div class="sig-name">توقيع المورد</div><div class="sig-line">الاسم والتوقيع</div></div>
  <div class="footer-mid"><div class="stamp-circle">الختم</div><div class="footer-meta">طُبع: {clock.stamp()}</div></div>
  <div class="sig"><div class="sig-name">{h(po.get("received_by_name") or "المستلم")}</div><div class="sig-line">الاسم والتوقيع</div></div>
</div>
{f'<div style="margin:0 36px 16px;padding:12px 16px;background:#f0fdf4;border:1.5px solid #94a3b8;border-radius:10px;display:flex;justify-content:space-between"><span style="font-size:11px;color:#6b7280">المبلغ المدفوع</span><span style="font-size:15px;font-weight:900;color:#16a34a">{ar_egp(float(po["amount_paid"] or 0))}</span></div>' if po.get("amount_paid") else ''}
{f'<div style="margin:0 36px 16px"><img src="{h(po["invoice_image_url"])}" style="max-width:100%;border-radius:8px;border:1px solid #e2e8f0" /><p style="font-size:10px;color:#9ca3af;margin-top:4px">صورة الفاتورة المستلمة</p></div>' if po.get("invoice_image_url") else ''}
"""
    return HTMLResponse(wrap(body, f"فاتورة مشتريات — {po['po_number']}"))


@router.get("/pdf/purchase/{po_id}")
async def pdf_purchase(po_id: uuid.UUID, paper_size: PaperSize = None,
                       db: AsyncSession = Depends(get_db), user=Depends(get_print_user)):
    html_resp = await print_purchase(po_id, db, user)
    return await _make_pdf(html_resp, "فاتورة مشتريات", f"purchase_{po_id}.pdf", db, paper_size)
