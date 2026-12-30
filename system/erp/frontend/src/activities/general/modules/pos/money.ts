// Money typed at the till, in every box the same way.
import type Decimal from "decimal.js";
import { latinDigits, readAmount } from "@/lib/format";
import { UNREAD_AMOUNT } from "@app/lib/amount";
import "@app/lib/amountStrings";

export const UNREAD = UNREAD_AMOUNT;

/** «33,5», «٣٣٫٥» and «33.» are amounts. What isn't one is `unread`, never a part of it; an empty box is neither. */
export function readMoney(text: string): { amount: Decimal | null; unread: boolean } {
  const amount = readAmount(text, 2);
  return { amount, unread: !!text.trim() && !amount };
}

/** An amount as the sums take it: "" when the box is empty, or can't be read. */
export const readAs = (text: string): string => readMoney(text).amount?.toString() ?? "";

/** What is in the payment panel's box while an amount is typed: it shows Latin digits, and is read as in every other box.
 * null: it can't be an amount, so the key does nothing. */
export function amountTyped(raw: string): { text: string; value: string } | null {
  const text = latinDigits(raw).replace(/٫/g, ".").replace(/٬/g, ",").replace(/\s/g, "").replace(/^[.,]/, "0$&");
  return readMoney(text).unread ? null : { text, value: readAs(text) };
}

/** What stops a form. `now`: said while it is typed; the rest once the button is pressed. */
export interface Issue { text: string; now?: boolean }

/** `missing` is said of an empty box, and of 0 when the amount must be above it. */
export function moneyIssue(text: string, missing?: string, aboveZero = false): Issue | null {
  const { amount, unread } = readMoney(text);
  if (unread) return { text: UNREAD, now: true };
  return missing && (!amount || (aboveZero && amount.isZero())) ? { text: missing } : null;
}
