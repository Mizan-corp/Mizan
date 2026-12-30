import uuid
from decimal import Decimal

from fastapi import Depends, HTTPException
from fastapi.responses import HTMLResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import get_print_user
from app.activities.general.modules.pos.service import compute_summary
from app.framework.sheets import METHODS
from app.platform.permissions.access import can
from app.platform.tenancy.context import bound_tenant_id

from . import _make_pdf, PaperSize, ar_egp, ar_qty, fmt_date, fmt_dt, get_settings, allow, guard, h, not_found, router, store_of, top_band, wrap


def _way(p: dict) -> str:
    """How money of the shift came in: the wallet, or the way and the safe or bank account named. Cash that went into a safe
    is said so: it isn't in this drawer."""
    if p["wallet_name"]:
        return p["wallet_name"]
    if p["safe_name"] and p["method"] == "cash":
        return f"كاش دخل خزنة تانية — {p['safe_name']}"
    name = METHODS.get(p["method"], p["method"])
    return f"{name} — {p['safe_name']}" if p["safe_name"] else name


def _held_table(summary: dict) -> str:
    """Money taken before there was a bill for it, and given back: each payment with its reason, apart from the sales."""
    if not summary["held_lines"]:
        return ""
    cell = "padding:4px 6px;font-size:10px;border-bottom:1px solid #eee;border-left:1px solid #ccc"
    money = f"{cell};font-weight:700;text-align:left;white-space:nowrap"
    rows = []
    for r in summary["held_lines"]:
        wrong, amount = r["kind"] == "corrected", ar_egp(float(r["amount"]))
        said = (r["label"], r["name"], f"اتسجّلت {float(r['amount']):,.2f} واتصحّحت" if wrong else None, r["reason"])
        way = _way(r)
        rows.append(f'''<tr><td style="{cell}">{" — ".join(h(x) for x in said if x)}</td><td style="{cell};white-space:nowrap">{h(way)}</td>
          <td style="{money};color:#166534">{amount if r["kind"] == "taken" else ""}</td><td style="{money};color:#991b1b">{amount if r["kind"] == "back" else ""}</td></tr>''')
    head = "".join(f'<th style="padding:5px 6px;color:#fff;font-size:9px;text-align:{align};border-left:1px solid #333;white-space:nowrap{wide}">{name}</th>' for name, align, wide in (
        ("فلوس قبل الفاتورة (مش مبيعات)", "right", ";width:100%"), ("الطريقة", "right", ""), ("اتاخد", "left", ""), ("اترجع", "left", "")))
    return f'''<table style="width:100%;border-collapse:collapse;border:1px solid #ccc;margin-top:10px"><thead><tr style="background:#111">{head}</tr></thead>
      <tbody>{"".join(rows)}</tbody><tfoot><tr style="border-top:2px solid #111;background:#f5f5f5"><td colspan="2" style="{cell};font-weight:800">المجموع</td>
      <td style="{money};color:#166534">{ar_egp(float(summary["held_taken_total"]))}</td><td style="{money};color:#991b1b">{ar_egp(float(summary["held_back_total"]))}</td></tr></tfoot></table>'''


@router.get("/shift/{shift_id}", response_class=HTMLResponse)
async def print_shift_summary(shift_id: uuid.UUID,
                               db: AsyncSession = Depends(get_db), user=Depends(get_print_user)):
    """A shift's hand-over sheet: the cashier's own shift, or any shift for a manager or a holder of
    `supervise` (as the shift summary), in a branch the user reaches."""
    allow(user, ("shifts", "shifts:own", "pos", "supervise"))
    s = await get_settings(db)
    store = store_of(s)

    shift_row = (await db.execute(text("""
        SELECT sh.*, u.full_name as cashier_name, w.name as wh_name,
               m.full_name as receiver_name, a.full_name as approved_by
        FROM shifts sh
        LEFT JOIN users u ON u.id = sh.cashier_id
        LEFT JOIN users m ON m.id = sh.closed_by
        LEFT JOIN users a ON a.id = sh.deposit_received_by
        LEFT JOIN warehouses w ON w.id = sh.warehouse_id
        WHERE sh.id = :id
    """), {"id": shift_id})).fetchone()
    if shift_row is None:
        raise not_found("الوردية")
    shift = dict(shift_row._mapping)
    await guard(db, user, [shift.get("warehouse_id")], "الوردية")
    if shift["cashier_id"] != user.id and not (user.is_manager or can(user, "supervise")):
        raise HTTPException(status_code=403, detail="لا يمكنك طباعة وردية موظف آخر")

    summary = await compute_summary(db, shift_id)

    handover_row = await db.execute(text("""
        SELECT metadata FROM archived_documents
        WHERE tenant_id = :tid AND doc_type = 'shift_handover'
        AND ref_id = :sid
        ORDER BY created_at DESC LIMIT 1
    """), {"tid": bound_tenant_id(), "sid": shift_id})
    handover = handover_row.fetchone()
    if summary["rest"]:  # who took the cash, not who pressed the button; nobody, and the line is left to sign
        shift["receiver_name"] = {"person": summary["rest"]["name"], "safe": shift["approved_by"]}.get(summary["rest"]["to"])
    if handover and handover[0]:
        import json as _j
        meta = handover[0] if isinstance(handover[0], dict) else _j.loads(handover[0])
        if meta.get("to_user_name"):
            shift["receiver_name"] = meta["to_user_name"]

    tx_rows = await db.execute(text("""
        SELECT dt.type, dt.amount, dt.note, dt.payment_method,
               pw.name as wallet_name, dt.created_at
        FROM drawer_transactions dt
        LEFT JOIN payment_wallets pw ON pw.id = dt.wallet_id
        WHERE dt.tenant_id = :tid AND dt.shift_id = :sid AND dt.type IN ('deposit','expense','withdrawal') AND dt.cancelled_at IS NULL
          AND dt.held_payment_id IS NULL
        ORDER BY dt.created_at
    """), {"tid": bound_tenant_id(), "sid": shift_id})
    txns = [dict(r._mapping) for r in tx_rows.fetchall()]

    sales_rows = await db.execute(text("""
        SELECT s.id, s.invoice_number, s.created_at, s.payment_method, s.is_credit, pw.name as wallet_name,
               COALESCE(s.discount_amount, 0) as discount_amount, s.rounding_amount, s.delivery_fee,
               COALESCE(s.net_total, 0) as net_total,
               (SELECT COUNT(DISTINCT (sp.method, sp.wallet_id, sp.safe_id)) FROM sale_payments sp
                 WHERE sp.tenant_id = s.tenant_id AND sp.sale_id = s.id) as ways,
               (SELECT MIN(sf.name) FROM sale_payments sp JOIN safes sf ON sf.id = sp.safe_id
                 WHERE sp.tenant_id = s.tenant_id AND sp.sale_id = s.id) as safe_name,
               (SELECT SUM(sp.amount) FROM sale_payments sp WHERE sp.tenant_id = s.tenant_id AND sp.sale_id = s.id AND sp.method = 'held') as paid_before
        FROM sales s
        LEFT JOIN payment_wallets pw ON pw.id = s.wallet_id
        WHERE s.tenant_id = :tid AND s.shift_id = :sid AND s.status = 'confirmed'
        ORDER BY s.created_at
    """), {"tid": bound_tenant_id(), "sid": shift_id})
    sales = [dict(r._mapping) for r in sales_rows.fetchall()]

    if sales:
        sale_ids = [s["id"] for s in sales]
        items_rows = await db.execute(text("""
            SELECT si.sale_id, p.name as product_name, p.unit, si.qty, si.unit_price,
                   (si.qty * si.unit_price - si.discount) as line_total
            FROM sale_items si LEFT JOIN products p ON p.id = si.product_id
            WHERE si.tenant_id = :tid AND si.sale_id = ANY(:sale_ids)
            ORDER BY si.id
        """), {"tid": bound_tenant_id(), "sale_ids": sale_ids})
        items_by_sale: dict = {}
        for r in items_rows.fetchall():
            d = dict(r._mapping)
            sid = str(d["sale_id"])
            items_by_sale.setdefault(sid, []).append(d)
        for s2 in sales:
            s2["items"] = items_by_sale.get(str(s2["id"]), [])

    ret_rows = await db.execute(text("""
        -- An invoice marked returned (before returns were documents of their own) kept only what was left of it.
        SELECT s.invoice_number, s.created_at,
               CASE WHEN s.return_of IS NULL THEN COALESCE(SUM(si.qty * si.unit_price - si.discount), 0) - COALESCE(s.discount_amount, 0)
                    ELSE COALESCE(s.net_total, 0) END as total
        FROM sales s LEFT JOIN sale_items si ON si.sale_id = s.id
        WHERE s.tenant_id = :tid AND s.shift_id = :sid AND s.status = 'returned'
        GROUP BY s.id ORDER BY s.created_at
    """), {"tid": bound_tenant_id(), "sid": shift_id})
    returns = [dict(r._mapping) for r in ret_rows.fetchall()]

    wallet_totals: dict = {}
    for p in summary["payment_breakdown"]:
        if p["method"] != "cash" and p["wallet_name"]:
            wn = p["wallet_name"]
            wallet_totals[wn] = wallet_totals.get(wn, 0) + float(p["total"])
    for t in txns:
        if t["payment_method"] == "wallet" and t["wallet_name"]:
            wn = t["wallet_name"]
            wallet_totals[wn] = wallet_totals.get(wn, 0) + (float(t["amount"]) if t["type"] == "deposit" else -float(t["amount"]))

    # Money taken before there is a bill: its cash is in the drawer's figure, its wallets are added here.
    held_cash = {"taken": 0.0, "back": 0.0}
    for w in summary["held_breakdown"]:
        if w["wallet_name"]:
            wallet_totals[w["wallet_name"]] = wallet_totals.get(w["wallet_name"], 0) + float(w["taken"] - w["back"])
        elif w["method"] == "cash" and not w["safe_name"]:
            held_cash = {"taken": float(w["taken"]), "back": float(w["back"])}

    cash_in = float(summary.get("cash_in_drawer", 0))
    total_all = cash_in + sum(wallet_totals.values())
    # Out of the drawer and of the total under it, which stays the drawer and the wallets: a line says so.
    elsewhere, apart = {_way(p | {"wallet_name": None}): p["amount"] for p in summary["elsewhere"]}, summary["elsewhere_total"]
    left_out = "" if not elsewhere else f"""
      <div style="font-size:9px;color:#444">{f"الدرج والمحافظ بس، من غير {ar_egp(apart)} دخلت حسابات وخزن تانية" if apart > 0 else "الدرج والمحافظ بس، من غير الحسابات والخزن التانية"}</div>"""
    TX_AR = {"deposit": "دواخل", "expense": "خوارج", "withdrawal": "سحب"}

    def outside(title: str, totals: dict) -> str:
        """Money of the shift that isn't in its drawer, by where it is."""
        rows = "".join(f"""
        <tr><td style="padding:3px 10px;font-size:10px;border-bottom:1px solid #eee">{h(name)}</td>
        <td style="padding:3px 10px;text-align:left;font-weight:700;font-size:10px;border-bottom:1px solid #eee;white-space:nowrap">{ar_egp(v)}</td></tr>
    """ for name, v in totals.items())
        return f"""<table style="border-collapse:collapse;border:1px solid #ccc;font-size:10px;width:100%"><thead><tr><th colspan="2" style="padding:4px 8px;text-align:right;border-bottom:1.5px solid #111;background:#f5f5f5;color:#111;font-size:9px">{title}</th></tr></thead><tbody>{rows}</tbody></table>""" if totals else ""

    # The drawer's own movements, by the names the database keeps (return_): with the opening balance and the money held
    # before a bill they come to cash_in_drawer.
    drawer = dict((await db.execute(text("""
        SELECT type, SUM(amount) FROM drawer_transactions
        WHERE tenant_id = :tid AND shift_id = :sid AND cancelled_at IS NULL AND COALESCE(payment_method, 'cash') <> 'wallet'
          AND held_payment_id IS NULL
        GROUP BY type
    """), {"tid": bound_tenant_id(), "sid": shift_id})).tuples().all())

    def money(amount) -> str:
        """In an amounts column. The mark keeps the minus on the left of its number, in a page written from the right."""
        return "" if amount is None else ("\u200e" if amount < 0 else "") + ar_egp(amount)

    def row(when, name, note="", kind="sale", **amounts):
        """`amounts`: total, expense or ret, each summed under its column."""
        return {"time": when, "name": h(name), "qty": "", "unit": "", "price": "", "note": h(note), "row_type": kind, **amounts}

    flat_rows = []
    for s2 in sales:
        items, number, when = s2.get("items", []), s2["invoice_number"], s2["created_at"]
        note = ("آجل" if s2["is_credit"] else "أكثر من طريقة" if s2["ways"] > 1
                else _way(s2 | {"method": s2["payment_method"]}) if s2["safe_name"] or s2["wallet_name"]
                else METHODS[s2["payment_method"]] if s2["payment_method"] in ("bank", "card", "cheque") else "")
        for it in items:
            flat_rows.append(row(when, it["product_name"] or "—", note, total=it["line_total"]) | {
                "qty": ar_qty(it["qty"]), "unit": h(it["unit"]), "price": ar_egp(it["unit_price"])})
        # What is on the invoice and on none of its lines, so the page adds up to what the customers were charged.
        goods = sum((it["line_total"] for it in items), Decimal("0")) - s2["discount_amount"]
        added = s2["net_total"] - goods - s2["delivery_fee"]
        for name, amount in ((f"خصم على الفاتورة {number}", s2["rounding_amount"] - s2["discount_amount"]),
                             (f"تقريب {number}", -s2["rounding_amount"]), (f"توصيل {number}", s2["delivery_fee"]),
                             (f"ضريبة القيمة المضافة {number}", max(added, Decimal("0")))):
            if amount:
                flat_rows.append(row(when, name, note, total=amount))
        if s2["paid_before"]:
            flat_rows.append(row(when, f"مدفوع قبل كده من {number}: {ar_egp(s2['paid_before'])}", "مش فلوس جديدة"))
    for r2 in returns:
        flat_rows.append(row(r2["created_at"], r2["invoice_number"], "مرتجع", "return", ret=r2["total"]))
    for t2 in txns:
        is_exp = t2["type"] in ("expense", "withdrawal")
        flat_rows.append(row(t2["created_at"], t2.get("note") or TX_AR.get(t2["type"], t2["type"]), t2.get("wallet_name") or METHODS["cash"],
                             "expense" if is_exp else "deposit", **{"expense" if is_exp else "total": t2["amount"]}))
    flat_rows.sort(key=lambda x: x["time"])
    column = {k: sum((r.get(k, Decimal("0")) for r in flat_rows), Decimal("0")) for k in ("total", "expense", "ret")}

    def row_style(rt):
        if rt == "return":
            return "background:#fff5f5"
        if rt == "expense":
            return "background:#fffbf0"
        if rt == "deposit":
            return "background:#f0fff4"
        return ""

    # A line for what every shift has, and for the others when they happened.
    drawer_html = "".join(f"""
        <tr><td style="padding:3px 8px;border-bottom:1px solid #eee;font-size:10px">{name}</td>
        <td style="padding:3px 8px;text-align:left;font-weight:700;color:{color};border-bottom:1px solid #eee;font-size:10px">{value}</td></tr>
    """ for name, value, color in (
        ("الرصيد الافتتاحي", ar_egp(shift["initial_amount"]), "#111"),
        *((name, ar_egp(drawer.get(kind, 0)), "#166534") for name, kind, always in (("مبيعات نقدي", "sale", True), ("دواخل", "deposit", False))
          if always or drawer.get(kind)),
        *((("اتاخد قبل الفاتورة", ar_egp(held_cash["taken"]), "#166534"),) if held_cash["taken"] else ()),
        *((name, f"({ar_egp(drawer.get(kind, 0))})", "#991b1b")
          for name, kind, always in (("مرتجعات", "return_", True), ("مصروفات", "expense", True), ("سحب", "withdrawal", False),
                                     ("توريد إلى خزنة", "revenue_delivery", False)) if always or drawer.get(kind)),
        *((("اترجع من المدفوع قبل الفاتورة", f"({ar_egp(held_cash['back'])})", "#991b1b"),) if held_cash["back"] else ())))

    # How the drawer was left, for a shift whose closing asked (pos/rest.py).
    rest, rest_html = summary["rest"], ""
    if rest:
        said = f"الباقي، {'مع' if rest['to'] == 'person' else 'في'} {h(rest['name'])}" if rest["to"] else "الباقي، ما اتقالش راح فين"
        rest_html = "".join(f"""
        <tr><td style="padding:3px 8px;border-top:1px solid #eee;font-size:10px">{name}</td>
        <td style="padding:3px 8px;text-align:left;font-weight:700;border-top:1px solid #eee;font-size:10px;white-space:nowrap">{ar_egp(value)}</td></tr>
        """ for name, value in (("المعدود", summary["closing_balance"]), ("اتساب في الدرج", rest["left"]), *(((said, rest["amount"]),) if rest["amount"] else ())))

    B = "border-left:1px solid #ccc"
    flat_rows_html = "".join(f"""
        <tr style="{row_style(r['row_type'])};border-bottom:1px solid #e8e8e8">
          <td style="padding:4px 6px;font-size:10px;word-break:break-word;{B}">{r['name']}</td>
          <td style="padding:4px 4px;text-align:center;font-size:10px;white-space:nowrap;{B}">{r['qty']}</td>
          <td style="padding:4px 4px;text-align:center;font-size:9px;color:#666;white-space:nowrap;{B}">{r['unit']}</td>
          <td style="padding:4px 6px;text-align:left;font-size:10px;white-space:nowrap;{B}">{r['price']}</td>
          <td style="padding:4px 6px;text-align:left;font-weight:700;font-size:10px;white-space:nowrap;color:#166534;{B}">{money(r.get('total'))}</td>
          <td style="padding:4px 6px;text-align:left;font-weight:700;font-size:10px;white-space:nowrap;color:#991b1b;{B}">{money(r.get('expense'))}</td>
          <td style="padding:4px 6px;text-align:left;font-weight:700;font-size:10px;white-space:nowrap;color:#dc2626;{B}">{money(r.get('ret'))}</td>
          <td style="padding:4px 4px;font-size:8px;color:#888;text-align:center;white-space:nowrap">{r['note']}</td>
        </tr>
    """ for r in flat_rows)

    held_html = _held_table(summary)

    body = f"""
{top_band(store, "تسليم عهدة الوردية", "", fmt_date(shift.get('started_at')))}
<div class="body">

  <table style="width:100%;border-collapse:collapse;border:1px solid #ccc;margin-bottom:8px">
    <tr>
      <td colspan="2" style="padding:6px 10px;text-align:center;border-bottom:1px solid #ccc;font-size:13px;font-weight:900;color:#111">{h(shift.get('wh_name','—'))}</td>
    </tr>
    <tr>
      <td style="padding:5px 10px;border-left:1px solid #ccc;border-bottom:1px solid #ccc;width:50%">
        <div style="font-size:8px;color:#999;margin-bottom:2px">فتح الوردية</div>
        <div style="font-size:10px;font-weight:700">{fmt_dt(shift.get('started_at'))}</div>
      </td>
      <td style="padding:5px 10px;border-bottom:1px solid #ccc">
        <div style="font-size:8px;color:#999;margin-bottom:2px">إغلاق الوردية</div>
        <div style="font-size:10px;font-weight:700">{"مفتوحة" if not shift.get('closed_at') else fmt_dt(shift.get('closed_at'))}</div>
      </td>
    </tr>
    <tr>
      <td style="padding:5px 10px;border-left:1px solid #ccc">
        <div style="font-size:8px;color:#999;margin-bottom:2px">من (الكاشير)</div>
        <div style="font-size:10px;font-weight:700">{h(shift.get('cashier_name','—'))}</div>
      </td>
      <td style="padding:5px 10px">
        <div style="font-size:8px;color:#999;margin-bottom:2px">إلى (المستلم)</div>
        <div style="font-size:10px;font-weight:700">{h(shift.get('receiver_name') or '_________________')}</div>
      </td>
    </tr>
  </table>

  <table style="width:100%;border-collapse:collapse;border:1px solid #ccc">
    <thead>
      <tr style="background:#111">
        <th style="padding:5px 6px;color:#fff;font-size:9px;text-align:right;border-left:1px solid #333;width:100%">اسم الصنف / البيان</th>
        <th style="padding:5px 4px;color:#fff;font-size:9px;text-align:center;border-left:1px solid #333;white-space:nowrap">الكمية</th>
        <th style="padding:5px 4px;color:#fff;font-size:9px;text-align:center;border-left:1px solid #333;white-space:nowrap">الوحدة</th>
        <th style="padding:5px 6px;color:#fff;font-size:9px;text-align:left;border-left:1px solid #333;white-space:nowrap">السعر</th>
        <th style="padding:5px 6px;color:#fff;font-size:9px;text-align:left;border-left:1px solid #333;white-space:nowrap">الإجمالي</th>
        <th style="padding:5px 6px;color:#fff;font-size:9px;text-align:left;border-left:1px solid #333;white-space:nowrap">الخوارج</th>
        <th style="padding:5px 6px;color:#fff;font-size:9px;text-align:left;border-left:1px solid #333;white-space:nowrap">المرتجعات</th>
        <th style="padding:5px 4px;color:#fff;font-size:9px;text-align:right;white-space:nowrap">ملاحظات</th>
      </tr>
    </thead>
    <tbody>
      {flat_rows_html}
    </tbody>
    <tfoot>
      <tr style="border-top:2px solid #111;background:#f5f5f5">
        <td colspan="4" style="padding:5px 6px;font-weight:800;font-size:10px;border-left:1px solid #ccc">المجموع</td>
        <td style="padding:5px 6px;font-weight:900;font-size:11px;color:#166534;white-space:nowrap;border-left:1px solid #ccc">{money(column['total'])}</td>
        <td style="padding:5px 6px;font-weight:900;font-size:11px;color:#991b1b;white-space:nowrap;border-left:1px solid #ccc">{money(column['expense'])}</td>
        <td style="padding:5px 6px;font-weight:900;font-size:11px;color:#dc2626;white-space:nowrap;border-left:1px solid #ccc">{money(column['ret'])}</td>
        <td></td>
      </tr>
    </tfoot>
  </table>

  {held_html}
  <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:10px;page-break-inside:avoid;break-inside:avoid">
    <table style="border-collapse:collapse;border:1px solid #ccc;font-size:10px">
      <thead><tr><th colspan="2" style="padding:4px 8px;text-align:right;border-bottom:1.5px solid #111;background:#f5f5f5;color:#111;font-size:9px">ملخص النقدي</th></tr></thead>
      <tbody>
        {drawer_html}
        <tr><td style="padding:5px 8px;font-weight:800;font-size:11px">صافي النقدي</td><td style="padding:5px 8px;text-align:left;font-weight:900;font-size:14px;white-space:nowrap">{ar_egp(cash_in)}</td></tr>
        {rest_html}
      </tbody>
    </table>
    <div style="display:flex;flex-direction:column;gap:6px">
      {outside("المحافظ الإلكترونية", wallet_totals)}{outside("حسابات وخزن تانية (مش في الدرج)", elsewhere)}
      <div style="border:2px solid #111;padding:10px 14px;display:flex;justify-content:space-between;align-items:center;margin-top:auto">
        <span style="font-size:11px;font-weight:700">الإجمالي الكلي</span>
        <span style="font-size:20px;font-weight:900">{ar_egp(total_all)}</span>
      </div>{left_out}
    </div>
  </div>

</div>"""
    return HTMLResponse(wrap(body, "تسليم عهدة الوردية"))


@router.get("/pdf/shift/{shift_id}")
async def pdf_shift(shift_id: uuid.UUID, paper_size: PaperSize = None,
                    db: AsyncSession = Depends(get_db), user=Depends(get_print_user)):
    html_resp = await print_shift_summary(shift_id, db, user)
    return await _make_pdf(html_resp, "تسليم عهدة الوردية", f"shift_{shift_id}.pdf", db, paper_size)
