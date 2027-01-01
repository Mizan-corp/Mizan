// The sales screen's rules, kept apart from the screen so they are tested: a document's status in
// words, which actions a user may take on it (their effective permissions, as the server checks
// them), the body of a quotation's confirmation and of a draft's or quotation's edit.
import { D } from "@/lib/format";
import { erpFormat } from "@app/lib/erpStrings";
import { readAmount } from "../inventory/lib";
import type { Destination, SaleRow } from "./api";

export type Can = (perm: string) => boolean;

export const PERM = {
  /** Making and confirming drafts: the sales screen or the POS. */
  draft: "sales|pos",
  /** Making, editing and confirming quotations. */
  quotation: "quotations|sales",
  cancel: "sales:cancel",
  return: "sales:return",
  /** Sending the customer a WhatsApp message about it. */
  message: "sales",
  /** The Excel export of the sales (the reports module's). */
  export: "reports",
  overridePrice: "sales:override_price",
} as const;

export const fullyReturned = (s: Pick<SaleRow, "status" | "returns_total" | "net_total">): boolean =>
  s.status === "confirmed" && D(s.returns_total ?? 0).gt(0) && D(s.returns_total ?? 0).gte(D(s.net_total ?? 0));

/** What the till gives the customer a receipt for: a sale or its return (a quotation prints on A4). */
export const hasReceipt = (s: Pick<SaleRow, "status">): boolean => s.status === "confirmed" || s.status === "returned";

type Settled = Pick<SaleRow, "status" | "returns_total" | "net_total" | "is_credit"> & { paid_amount?: string | number | null };

/** What the customer still owes on a sale made on credit; nothing on any other document. */
export function owedOn(s: Settled): string {
  if (s.status !== "confirmed" || !s.is_credit) return "0.00";
  const left = D(s.net_total ?? 0).minus(s.returns_total ?? 0).minus(s.paid_amount ?? 0);
  return (left.gt(0) ? left : D(0)).toFixed(2);
}

/** A document's state. How it was paid is paymentLabel's: «آجل» is a way of paying, «متبقي» and «مدفوع» what came of it. */
export function statusLabel(s: Settled & { payment_method?: string | null }): string {
  if (s.status === "cancelled") return "ملغاة";
  if (s.status === "quotation") return "عرض سعر";
  if (s.status === "draft") return "مسودة";
  if (s.status === "returned") return "مستند مرتجع";
  if (fullyReturned(s)) return "مرتجعة بالكامل";
  if (D(s.returns_total ?? 0).gt(0)) return "مرتجعة جزئياً";
  if (D(owedOn(s)).gt(0)) return "متبقي";
  // Paid on delivery: the courier may still have the money, so it isn't called paid.
  return s.payment_method === "cod" ? "مكتملة" : "مدفوع";
}

/** How a document was paid; a quotation isn't paid until it is confirmed. */
export function paymentLabel(s: Pick<SaleRow, "payment_method" | "is_credit"> & { status?: string }): string {
  if (s.status === "quotation") return "—";
  if (s.is_credit) return "آجل";
  switch (s.payment_method) {
    case "cash": return "كاش";
    case "wallet": return "محفظة";
    case "bank": return "تحويل بنكي";
    case "card": return "كارت";
    case "cheque": return "شيك";
    case "credit": return "آجل";
    case "cod": return "عند الاستلام";
    case "held": return "مدفوع قبل كده";
    default: return "—";
  }
}

export interface SaleActions {
  confirm: boolean;
  edit: boolean;
  remove: boolean;
  cancel: boolean;
  returnSale: boolean;
  message: boolean;
}

/** What the user may do with a document: shown only when the server would allow it. */
export function saleActions(s: Pick<SaleRow, "status" | "returns_total" | "net_total" | "order_id" | "is_demo">, can: Can): SaleActions {
  const open = s.status === "draft" ? can(PERM.draft) : s.status === "quotation" ? can(PERM.quotation) : false;
  const confirmed = s.status === "confirmed";
  return {
    confirm: open,
    edit: open,
    remove: open,
    // A website order's invoice is cancelled by taking the order back, on the website's orders.
    cancel: confirmed && !s.order_id && D(s.returns_total ?? 0).isZero() && can(PERM.cancel),
    returnSale: confirmed && !fullyReturned(s) && can(PERM.return),
    // Nobody is written to from sample data: its number may be somebody's.
    message: !s.is_demo && (confirmed || s.status === "quotation") && can(PERM.message),
  };
}

/** The body of POST /sales/{id}/confirm-quotation. `source` is PaySourceSelect's value
 * ("safe:<id>" or "wallet:<id>") when the money goes into a safe or a wallet. */
export function confirmBody(destination: Destination | "source", source = ""): {
  destination: Destination; safe_id?: string; wallet_id?: string;
} {
  if (destination !== "source") return { destination };
  const [kind, id] = source.split(":");
  if (kind === "safe" && id) return { destination: "safe", safe_id: id };
  if (kind === "wallet" && id) return { destination: "wallet", wallet_id: id };
  throw new Error("اختر الخزنة أو المحفظة");
}

export interface EditLine {
  product_id: string;
  product_name: string;
  qty: string;
  /** The price shown; sent only when the user may sell at another price, or it is typed each time (`price_from`). */
  unit_price: string;
  discount: string;
  /** A service whose price is where it starts from. */
  price_from?: boolean;
}

/** What can't be read or doesn't fit in a line: its quantity, price or discount. */
export function lineIssue(l: EditLine, say = (ar: string, vars: Record<string, string>) => erpFormat("ar", ar, vars)): string | null {
  const name = l.product_name;
  const q = readAmount(l.qty), p = readAmount(l.unit_price, 2), d = l.discount.trim() ? readAmount(l.discount, 2) : D(0);
  if (!q?.gt(0)) return say("كمية «{name}» غير صحيحة", { name });
  if (!p) return say("سعر «{name}» غير صحيح", { name });
  if (!d) return say("خصم «{name}» غير صحيح", { name });
  if (d.gt(q.times(p))) return say("خصم «{name}» أكبر من قيمة البند", { name });
  return null;
}

/** The document's value before VAT is worked out (the server recomputes it on saving). */
export function editTotal(lines: EditLine[], discount: string): string {
  const read = (v: string) => readAmount(v) ?? D(0);
  return lines.reduce((s, l) => s.plus(read(l.qty).times(read(l.unit_price))).minus(read(l.discount)), D(0)).minus(read(discount)).toFixed(2);
}

/** The body of PUT /sales/{id}. Without the right to another price, lines go without one and
 * the server prices them at the product's price now. */
export function editBody(form: { lines: EditLine[]; discount: string; notes: string; customer_id: string }, overridePrice: boolean) {
  return {
    items: form.lines.map((l) => ({
      product_id: l.product_id,
      qty: readAmount(l.qty)!.toString(),
      discount: readAmount(l.discount, 2)?.toString() ?? "0",
      ...(overridePrice || l.price_from ? { unit_price: readAmount(l.unit_price, 2)!.toString() } : {}),
    })),
    discount_amount: readAmount(form.discount, 2)?.toString() ?? "0",
    notes: form.notes.trim() || null,
    customer_id: form.customer_id || null,
  };
}

/** The quantities typed for a partial return, those above zero. */
export function returnItems(qty: Record<string, string>): { line_id: string; qty: string }[] {
  return Object.entries(qty).flatMap(([line_id, typed]) => {
    const q = readAmount(typed);
    return q?.gt(0) ? [{ line_id, qty: q.toString() }] : [];
  });
}

export const pagesOf = (total: number, pageSize: number): number => Math.max(1, Math.ceil(total / pageSize));
