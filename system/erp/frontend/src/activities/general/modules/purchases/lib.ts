// Purchases: logic the screens share (statuses, the goods-receipt form, order lines), free of React
// so it is tested on its own.
import { erpFormat } from "@app/lib/erpStrings";
import Decimal from "decimal.js";
import { D } from "@/lib/format";
import { readQuantity, readsTwoWays } from "@app/lib/quantity";
import { readAmount } from "@activities/general/modules/inventory/lib";
import type { POStatus, PurchaseLine, Suggestion } from "./api";

export const STATUS: Record<POStatus, { label: string; tone: "muted" | "success" | "warning" | "danger" | "brand" }> = {
  draft: { label: "مسودة", tone: "brand" },
  partial: { label: "مستلم جزئياً", tone: "warning" },
  received: { label: "مستلم", tone: "success" },
  cancelled: { label: "ملغي", tone: "danger" },
};

/** What can be done with an order in its state (the server decides; this hides what it refuses). */
export function actionsFor(status: POStatus) {
  return {
    edit: status === "draft",
    cancel: status === "draft",
    remove: status === "draft",
    receive: status === "draft" || status === "partial",
    close: status === "partial",
    returnGoods: status === "partial" || status === "received",
  };
}

/** One line of the goods-receipt form: what arrives now of an order line. */
export interface ReceiveRow {
  item_id: string;
  product_name: string;
  unit: string;
  remaining: string;
  qty: string;
  unit_cost: string;
  batch_number: string;
  expiry_date: string;
}

type Say = (ar: string, vars: Record<string, string>) => string;
const inArabic: Say = (ar, vars) => erpFormat("ar", ar, vars);

/** A product's cost as an order's box starts: with none written, the price isn't known yet. */
export const costBox = (cost: string | number | null | undefined) => (D(cost ?? 0).isZero() ? "" : String(D(cost!)));
/** An order's own cost in its box: empty while it isn't known, 0 for what comes for nothing. */
export const orderCost = (cost: string | null) => (cost === null ? "" : String(D(cost)));

/** What a typed price means where it isn't a number to pay, for the line under its box. */
export const priceSays = (typed: string) => (!typed.trim() ? "السعر لسه مش معروف" : readAmount(typed, 2)?.isZero() ? "ببلاش (هدية من المورد)" : null);

/** The form's starting point: every line with something left, all of it arriving at the order's cost. */
export function receiveRows(lines: PurchaseLine[]): ReceiveRow[] {
  return lines
    .filter((l) => D(l.qty_remaining).gt(0))
    .map((l) => ({
      item_id: l.id, product_name: l.product_name, unit: l.unit, remaining: String(D(l.qty_remaining)),
      qty: String(D(l.qty_remaining)), unit_cost: orderCost(l.unit_cost), batch_number: "", expiry_date: "",
    }));
}

/** Something of it arrives, and its price is still an empty box: it waits for one, or asks for it now where no supplier would be owed for it later. */
export const asksPrice = (r: ReceiveRow) => !r.unit_cost.trim() && (readQuantity(r.qty, r.unit)?.gt(0) ?? false);

export const productsInWords = (n: number, tf: Say) =>
  n === 1 ? tf("صنف واحد", {}) : n === 2 ? tf("صنفين", {}) : tf(n % 100 >= 3 && n % 100 <= 10 ? "{n} أصناف" : "{n} صنف", { n: String(n) });

function noPrice(rows: ReceiveRow[], tf: Say): string {
  if (rows.length === 1) return tf("اكتب سعر «{name}»، أو 0 لو ببلاش (هدية من المورد)", { name: rows[0].product_name });
  return tf("{products} من غير سعر. اكتب السعر، أو 0 لو ببلاش (هدية من المورد)", { products: productsInWords(rows.length, tf) });
}

/** Problems that stop the receipt (Arabic), one per line at most, plus "nothing arrives". `later`: a price can be typed after it. */
export function receiveIssues(rows: ReceiveRow[], tf: Say = inArabic, later = false): string[] {
  const out: string[] = [];
  let any = false, asked = false;
  for (const r of rows) {
    const q = r.qty.trim() === "" ? D(0) : readQuantity(r.qty, r.unit);
    if (readsTwoWays(r.qty, r.unit)) { out.push(tf("اختار كمية «{name}»", { name: r.product_name })); continue; }
    if (q === null) { out.push(tf("كمية «{name}» غير صحيحة", { name: r.product_name })); continue; }
    if (q.gt(D(r.remaining))) { out.push(tf("كمية «{name}» أكبر من المتبقي ({left})", { name: r.product_name, left: D(r.remaining).toString() })); continue; }
    if (q.gt(0)) {
      any = true;
      if (asksPrice(r)) {
        if (!asked && !later) out.push(noPrice(rows.filter(asksPrice), tf));
        asked = true;
      } else if (readAmount(r.unit_cost, 2) === null) out.push(tf("تكلفة «{name}» غير صحيحة", { name: r.product_name }));
    }
  }
  if (!any && !out.length) out.push(tf("أدخل كمية صنف واحد على الأقل", {}));
  return out;
}

/** The receipt's lines for the server: every line named by its id (0 for what doesn't arrive now). */
export function receivePayload(rows: ReceiveRow[]) {
  return rows.map((r) => {
    const q = r.qty.trim() === "" ? D(0) : readQuantity(r.qty, r.unit) ?? D(0);
    if (q.lte(0)) return { item_id: r.item_id, qty_received: "0" };
    return {
      item_id: r.item_id,
      qty_received: q.toString(),
      ...(asksPrice(r) ? { price_later: true } : { unit_cost: readAmount(r.unit_cost, 2)?.toString() ?? null }),
      batch_number: r.batch_number.trim() || null,
      expiry_date: r.expiry_date || null,
    };
  });
}

/** The value of what arrives now (before VAT is worked out by the server). */
export function receiveTotal(rows: ReceiveRow[]): Decimal {
  return rows.reduce((sum, r) => {
    const q = readQuantity(r.qty, r.unit) ?? D(0);
    const c = readAmount(r.unit_cost, 2) ?? D(0);
    return sum.plus(q.times(c));
  }, D(0));
}

/** An order line in the order form. */
export interface OrderLine { product_id: string; name: string; name_en?: string | null; unit: string; qty: string; unit_cost: string }

export function orderTotal(lines: OrderLine[]): Decimal {
  return lines.reduce((s, l) => s.plus((readQuantity(l.qty, l.unit) ?? D(0)).times(readAmount(l.unit_cost, 2) ?? D(0))), D(0));
}

export function orderIssues(lines: OrderLine[], tf: Say = inArabic): string[] {
  if (!lines.length) return [tf("أضف صنفاً واحداً على الأقل", {})];
  const out: string[] = [];
  for (const l of lines) {
    const q = readQuantity(l.qty, l.unit);
    if (readsTwoWays(l.qty, l.unit)) out.push(tf("اختار كمية «{name}»", { name: l.name }));
    else if (!q || q.lte(0)) out.push(tf("كمية «{name}» غير صحيحة", { name: l.name }));
    if (l.unit_cost.trim() && readAmount(l.unit_cost, 2) === null) out.push(tf("تكلفة «{name}» غير صحيحة", { name: l.name }));
  }
  return out;
}

/** A purchase suggestion as an order line: what brings the stock back above its reorder point (the
 * product's reorder quantity when it has one). */
export function suggestionLine(s: Suggestion): OrderLine {
  const stock = D(s.total_stock);
  const point = D(s.reorder_point);
  const wanted = D(s.reorder_qty).gt(0) ? D(s.reorder_qty) : Decimal.max(point.times(2).minus(stock), D(1));
  return { product_id: s.id, name: s.name, name_en: s.name_en, unit: s.unit, qty: wanted.toDecimalPlaces(3).toString(), unit_cost: costBox(s.cost_price) };
}

/** A label for each piece received: the products of a receipt (or of an older order received before
 * receipts were kept), each once with all it brought. A part of a unit (2.5 kg) counts as one more. */
export function receivedLabels(lines: { product_id: string; qty: string }[]): { id: string; copies: number }[] {
  const sums = new Map<string, ReturnType<typeof D>>();
  for (const l of lines) sums.set(l.product_id, (sums.get(l.product_id) ?? D(0)).plus(D(l.qty)));
  return [...sums].filter(([, qty]) => qty.gt(0)).map(([id, qty]) => ({ id, copies: Math.ceil(qty.toNumber()) }));
}

/** What the server wrote on a movement of the supplier's account from this order, in the reader's language; anything a
 * person wrote stays as it is. */
export function movementNote(m: { type: string; notes: string | null }, tf: Say): string {
  const said = /^(فاتورة مشتريات — استلام|دفعة عند الاستلام|سعر بضاعة اتستلمت قبل ما يتعرف) (\S+)$/.exec(m.notes ?? "");
  if (said) return tf(`${said[1]} {number}`, { number: said[2] });
  if (m.notes === "مرتجع مشتريات" || m.notes === "الباقي من بضاعة اتستلمت قبل اختيار المورد") return tf(m.notes, {});
  return m.notes ?? tf(m.type === "debit" ? "مستحق للمورد" : "دفعة", {});
}
