// A sale whose first answer was lost is sent again under its own id, and the server gives back what it recorded the
// first time. When that isn't what the cashier has confirmed now, the till tells them (components/AlreadyRecorded.tsx).
import type Decimal from "decimal.js";

import { D } from "@/lib/format";

export interface PaidBy { method: string; amount: string; wallet_id?: string | null; safe_id?: string | null }
/** POST /sales: the sale, whether it was recorded before, and how it was paid. */
export interface SaleResult {
  id: string; invoice_number: string; status?: string; extra?: Record<string, unknown>;
  customer_id?: string | null; customer_name?: string | null; items?: { product_id: string; qty: string }[];
  already_recorded?: boolean; payments?: PaidBy[];
}
interface Sent {
  customer_id: string | null; items: { product_id: string; qty: string }[];
  is_credit: boolean; payment_method: string; wallet_id: string | null; safe_id?: string | null; paid_amount: string; payments?: PaidBy[];
}
/** What was recorded, and the products confirmed now that aren't in it (ids). */
export interface Before { items: number; paid: PaidBy[]; customer: string | null; missing: string[] }

/** As the server keeps it: the sums of each way, without what is zero. */
function ways(paid: PaidBy[]): string {
  const sums = new Map<string, Decimal>();
  for (const p of paid) {
    const way = `${p.method} ${p.wallet_id ?? p.safe_id ?? ""}`;
    sums.set(way, D(p.amount).plus(sums.get(way) ?? 0));
  }
  return [...sums].filter(([, v]) => !v.isZero()).map(([way, v]) => `${way} ${v.toFixed(2)}`).sort().join("|");
}

const paidNow = (sent: Sent, due: Decimal): PaidBy[] => sent.payments ?? (sent.is_credit
  ? [{ method: "cash", amount: sent.paid_amount }, { method: "credit", amount: due.minus(sent.paid_amount).toString() }]
  : [{ method: sent.payment_method, amount: due.toString(), wallet_id: sent.wallet_id, safe_id: sent.safe_id }]);

/** A transfer that named no account went into the only one there was: that isn't another payment. */
const asNamed = (paid: PaidBy[], sent: PaidBy[]) =>
  paid.map((p) => (p.safe_id && sent.some((s) => s.method === p.method && !s.safe_id) ? { ...p, safe_id: null } : p));

/** What the server had already, when it isn't what was confirmed now; null when it is, or when the sale is new. */
export function recordedBefore(sent: Sent, due: Decimal, got: SaleResult): Before | null {
  if (!got.already_recorded) return null;
  const items = got.items ?? [], paid = got.payments ?? [], now = paidNow(sent, due);
  const had = new Map(items.map((i) => [i.product_id, i.qty]));
  const missing = sent.items.filter((i) => D(i.qty).gt(had.get(i.product_id) ?? 0)).map((i) => i.product_id);
  const same = !missing.length && items.length === sent.items.length && sent.items.every((i) => D(i.qty).eq(had.get(i.product_id) ?? 0))
    && (got.customer_id ?? null) === sent.customer_id && ways(asNamed(paid, now)) === ways(now);
  return same ? null : { items: items.length, paid, customer: got.customer_name ?? null, missing };
}
