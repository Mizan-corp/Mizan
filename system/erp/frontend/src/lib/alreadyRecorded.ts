// A sale whose first answer was lost is sent again under its own id, and the server gives back what it recorded the
// first time. When that isn't what the cashier has confirmed now, or what waited on the device, the till tells them
// (pos/components/AlreadyRecorded.tsx).
import type Decimal from "decimal.js";

import { ApiError } from "@/lib/api";
import { D } from "@/lib/format";

export interface PaidBy { method: string; amount: string; wallet_id?: string | null; safe_id?: string | null; /** The account's. */ name?: string | null }
/** POST /sales: the sale, whether it was recorded before, and how it was paid. */
export interface SaleResult {
  id: string; invoice_number: string; status?: string; extra?: Record<string, unknown>;
  customer_id?: string | null; customer_name?: string | null; items?: { product_id: string; qty: string }[];
  already_recorded?: boolean; payments?: PaidBy[]; returns_total?: string | null;
}
export interface Sent {
  customer_id: string | null; items: { product_id: string; qty: string }[];
  is_credit: boolean; payment_method: string; wallet_id: string | null; safe_id?: string | null; paid_amount: string; payments?: PaidBy[];
}
/** What was recorded, and the products confirmed now that aren't in it (ids). `gone`: what became of it before the till had its
 * answer; `returned`: for how much. */
export interface Before { items: number; paid: PaidBy[]; customer: string | null; missing: string[]; gone?: "cancelled" | "returned"; returned?: string }

/** The sale recorded under this id, when the server refused what was confirmed now for having other lines or another total;
 * null for any other answer. */
export function recordedOtherwise(e: unknown): SaleResult | null {
  const was = e instanceof ApiError && e.status === 409 ? (e.body as { recorded?: SaleResult } | undefined)?.recorded : undefined;
  return was ? { ...was, already_recorded: true } : null;
}

/** As the server keeps it: the sums of each way, without what is zero. */
function ways(paid: PaidBy[]): string {
  const sums = new Map<string, Decimal>();
  for (const p of paid) {
    const way = `${p.method} ${p.wallet_id ?? p.safe_id ?? ""}`;
    sums.set(way, D(p.amount).plus(sums.get(way) ?? 0));
  }
  return [...sums].filter(([, v]) => !v.isZero()).map(([way, v]) => `${way} ${v.toFixed(2)}`).sort().join("|");
}

export const paidNow = (sent: Sent, due: Decimal): PaidBy[] => sent.payments ?? (sent.is_credit
  ? [{ method: "cash", amount: sent.paid_amount }, { method: "credit", amount: due.minus(sent.paid_amount).toString() }]
  : [{ method: sent.payment_method, amount: due.toString(), wallet_id: sent.wallet_id, safe_id: sent.safe_id }]);

/** A transfer that named no account went into the only one there was: that isn't another payment. */
const asNamed = (paid: PaidBy[], sent: PaidBy[]) =>
  paid.map((p) => (p.safe_id && sent.some((s) => s.method === p.method && !s.safe_id) ? { ...p, safe_id: null } : p));

/** Of each product, whatever lines it is on. */
function quantities(items: { product_id: string; qty: string }[]): Map<string, Decimal> {
  const sums = new Map<string, Decimal>();
  for (const i of items) sums.set(i.product_id, D(i.qty).plus(sums.get(i.product_id) ?? 0));
  return sums;
}

/** What the server had already, when it isn't what was confirmed now; null when it is, or when the sale is new. */
export function recordedBefore(sent: Sent, due: Decimal, got: SaleResult): Before | null {
  if (!got.already_recorded) return null;
  const items = got.items ?? [], paid = got.payments ?? [], now = paidNow(sent, due);
  const had = quantities(items), wanted = quantities(sent.items);
  const missing = [...wanted].filter(([id, n]) => n.gt(had.get(id) ?? 0)).map(([id]) => id);
  const same = !missing.length && [...had].every(([id, n]) => n.eq(wanted.get(id) ?? 0))
    && (got.customer_id ?? null) === sent.customer_id && ways(asNamed(paid, now)) === ways(now);
  const gone = got.status === "cancelled" ? "cancelled" : D(got.returns_total ?? 0).gt(0) ? "returned" : undefined;
  return same && !gone ? null : { items: items.length, paid, customer: got.customer_name ?? null, missing, ...(gone && { gone, returned: got.returns_total ?? "0" }) };
}
