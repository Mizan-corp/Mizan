// How a bill is paid, from what was pressed and typed: for the payment panel, whoever's bill it is. The sums
// are lib.ts's, as on today's till, and the server checks them again (sales/services/sales.py).
import Decimal from "decimal.js";

import { D } from "@/lib/format";
import { goesToBank } from "./banks";
import { creditParts, paidParts, settle } from "./lib";

/** «split:<id>» of a wallet, or of one of the other ways. */
export const walletRow = (id: string) => `wallet:${id}`;
export const bankRow = (id: string) => `bank:${id}`;

export interface Choice {
  way: "cash" | "wallet" | "bank" | "credit" | "split";
  /** Cash handed over, as typed. Empty is the exact amount. */
  received: string;
  walletId: string;
  /** The bank account of a transfer, or of a split's cheque. */
  bankId: string;
  /** Split: the amounts typed, by way («cash», «cheque», «wallet:<id>», «bank:<id>», and «bank» while the accounts aren't known). */
  split: Record<string, string>;
  /** Split: the way that takes what the others leave, by a press on its name. Its amount isn't in `split`: `amountsOf` works it out. */
  fills?: string;
  /** Split: what the amounts leave goes on the customer's account. */
  rest: boolean;
}

export const CASH: Choice = { way: "cash", received: "", walletId: "", bankId: "", split: {}, fills: "", rest: false };

export interface Part { method: "cash" | "wallet" | "bank" | "cheque"; amount: string; wallet_id?: string; safe_id?: string; received?: string }

/** Why it can't be confirmed yet. Each is said, or solved, on the panel. */
export type Waits = "wallet" | "bank" | "customer" | "short" | "extra" | "covered" | "shift" | "limit";

export interface Paying {
  parts: Part[];
  onAccount: Decimal;
  change: Decimal;
  /** Piastres let go: the parts are this much less than the bill (ROUNDING_BELOW). */
  rounding: Decimal;
  short: Decimal;
  extra: Decimal;
  waits: Waits | null;
}

interface Who { balance: string; credit_limit?: string | null }

/** What is given back of the cash handed over. */
export const changeOf = (parts: Part[]): Decimal => parts.reduce((s, p) => s.plus(p.received ?? p.amount).minus(p.amount), D(0));

/** By how much this puts him over his limit, which the server refuses; null when it doesn't. */
export function overAccount(who: Who | null | undefined, onAccount: Decimal): Decimal | null {
  if (!who?.credit_limit || onAccount.lte(0)) return null;
  const over = D(who.balance).plus(onAccount).minus(who.credit_limit);
  return over.gt(0) ? over : null;
}

/** A split's amounts as they stand: the way pressed by its name holds what the others leave, whatever is typed in them after. */
export function amountsOf({ split, fills }: Choice, now: Decimal): Record<string, string> {
  if (!fills) return split;
  const left = Object.entries(split).reduce((s, [way, amount]) => (way === fills ? s : s.minus(amount || "0")), now);
  return { ...split, [fills]: left.gt(0) ? left.toFixed(2) : "" };
}

/** `unlisted`: the bank accounts aren't known here yet, so a transfer that names none isn't stopped.
 * `exact`: no piastres are let go, short is short (money held before the bill). */
export function paying(c: Choice, now: Decimal, { customer, cashAllowed, unlisted = false, exact = false }: { customer?: Who | null; cashAllowed: boolean; unlisted?: boolean; exact?: boolean }): Paying {
  const none = D(0);
  const all = (method: Part["method"], more: Partial<Part> = {}): Part[] => (now.gt(0) ? [{ method, amount: now.toFixed(2), ...more }] : []);
  let out: Omit<Paying, "waits"> = { parts: [], onAccount: none, change: none, rounding: none, short: none, extra: none };
  let waits: Waits | null = null;

  if (c.way === "credit") {
    out.onAccount = now;
  } else if (c.way === "wallet") {
    out.parts = all("wallet", { wallet_id: c.walletId });
    if (!c.walletId) waits = "wallet";
  } else if (c.way === "bank") {
    out.parts = all("bank", c.bankId ? { safe_id: c.bankId } : {});
    if (!c.bankId && !unlisted) waits = "bank";
  } else {
    const split = amountsOf(c, now);
    const typed = c.way === "cash" ? c.received : split.cash ?? "";
    const others = c.way === "cash" ? [] : Object.entries(split).filter(([way, amount]) => way !== "cash" && D(amount || "0").gt(0))
      .map(([way, amount]) => (way.startsWith("wallet:") ? { method: "wallet", amount, wallet_id: way.slice(7) }
        : way.startsWith("bank:") ? { method: "bank", amount, safe_id: way.slice(5) }
        : { method: way, amount, ...(way === "cheque" && c.bankId && { safe_id: c.bankId }) }));
    const s = settle(typed, others, now);
    const got = others.reduce((sum, p) => sum.plus(p.amount), D(typed || "0"));
    if (c.way === "split" && c.rest) {
      const account = creditParts(got.toFixed(2), now);
      out = { ...out, parts: paidParts(typed, others, none) as Part[], onAccount: account.owed, extra: Decimal.max(none, got.minus(now)) };
      if (account.paidInFull) waits = "covered";
    } else if (c.way === "split" && got.isZero()) {
      out.short = now; // nothing typed in a split is nothing paid, not the exact amount
    } else {
      out = {
        ...out, change: s.change, rounding: exact ? none : s.rounding, short: exact ? s.short.plus(s.rounding) : s.short, extra: s.extra,
        parts: (typed || others.length ? paidParts(typed, others, s.change) : all("cash")) as Part[],
      };
    }
    if (typed) out.parts = out.parts.map((p) => (p.method === "cash" ? { ...p, received: D(typed).toFixed(2) } : p));
    if (out.short.gt(0)) waits = "short";
    else if (out.extra.gt(0) && !waits) waits = "extra";
  }

  if (!waits && !unlisted && out.parts.some((p) => goesToBank(p.method) && !p.safe_id)) waits = "bank";
  if (!waits && out.onAccount.gt(0) && !customer) waits = "customer";
  if (!waits && overAccount(customer, out.onAccount)) waits = "limit";
  if (!cashAllowed && out.parts.some((p) => p.method === "cash")) waits = "shift";
  return { ...out, waits };
}

/** Amounts a customer is likely to hand over for this total, from the notes in use. */
export function notesFor(total: Decimal): number[] {
  const out = new Set<number>();
  for (const note of [...(total.lt(100) ? [10] : []), 50, 100, 200, 500, 1000]) {
    const v = total.div(note).ceil().times(note);
    if (v.gt(total)) out.add(v.toNumber());
  }
  return [...out].sort((a, b) => a - b).slice(0, 3);
}

/** The change as notes, the way it is counted out of the drawer: «200 + 50 + 2×10». What no note makes is last. */
export function asNotes(change: Decimal): string {
  let left = change;
  const out: string[] = [];
  for (const note of [200, 100, 50, 20, 10, 5, 1]) {
    const k = left.div(note).floor();
    if (k.gt(0)) out.push(k.gt(1) ? `${k}×${note}` : `${note}`);
    left = left.minus(k.times(note));
  }
  if (left.gt(0)) out.push(left.toFixed(2));
  return out.join(" + ");
}
