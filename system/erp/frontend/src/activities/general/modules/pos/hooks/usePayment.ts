// How a sale is being paid: in cash, in parts, all of it on a wallet, or on credit. The rules for any till
// screen, whatever it looks like: the amounts are worked out in lib.ts, and the server checks them again
// (sales/services/sales.py).
import type Decimal from "decimal.js";
import { useState } from "react";

import { D } from "@/lib/format";
import { creditParts, type Discount, gapDiscount, openingAmount, overLimit, paidParts, type PaidPart, settle } from "../lib";

export interface SplitPart extends PaidPart { wallet_id: string }

interface Sale {
  total: Decimal;
  /** The lines at their prices with their own discounts, their sum after those, and the discount on the whole sale. */
  sums: { lines: { name: string; amount: Decimal; off: Decimal }[]; goods: Decimal; whole: Decimal };
  discount: Discount | null;
  setDiscount: (d: Discount | null) => void;
  /** The most the cashier's role may take off, in percent. */
  maxDiscount: string;
  /** Cash needs an open shift. */
  cashAllowed: boolean;
  customerId: string;
}

export function usePayment({ total, sums, discount, setDiscount, maxDiscount, cashAllowed, customerId }: Sale) {
  const [isCredit, setIsCredit] = useState(false);
  const [cashInput, setCashInput] = useState("");
  const [split, setSplit] = useState<SplitPart[]>([]);
  const [walletId, setWalletId] = useState("");
  // A gap made a discount while paying, and the discount before it, to undo.
  const [gapTaken, setGapTaken] = useState<{ was: Discount | null } | null>(null);

  const received = split.reduce((s, p) => s.plus(D(p.amount || "0")), D(cashInput || "0"));
  const onCredit = creditParts(received.toFixed(2), total);
  const settled = settle(cashInput, split, total);
  // The wallet that pays for all of it: it can be picked only while no amount is typed.
  const wholeWallet = cashInput || split.length ? "" : walletId;
  const parts = !split.length ? [] : isCredit
    ? [...paidParts(cashInput, split, D(0)), { method: "credit", amount: onCredit.owed.toFixed(2) }]
    : paidParts(cashInput, split, settled.change);
  /** What goes in the drawer. */
  const cash = split.length
    ? parts.reduce((s, p) => (p.method === "cash" ? s.plus(p.amount) : s), D(0))
    : isCredit ? onCredit.down : wholeWallet ? D(0) : settled.due;
  const needsShift = !cashAllowed && cash.gt(0);

  // The whole gap as a discount, if the cashier's role may give one.
  const gap = settled.short.gt(0) && D(maxDiscount).gt(0) ? gapDiscount(settled.short, sums.whole, sums.goods.minus(sums.whole), total) : null;
  const gapOver = !!gap && !!overLimit(sums.lines, D(gap.value), maxDiscount);

  return {
    isCredit, setIsCredit, cashInput, setCashInput, split, setSplit, walletId, setWalletId,
    onCredit, settled, wholeWallet, cash, needsShift, gap, gapOver, gapTaken,
    remaining: total.minus(received),
    due: isCredit ? total : settled.due,
    change: isCredit ? D(0) : settled.change,
    /** Why it can't be confirmed is on the screen: no customer, less or more than the total, cash without a shift. */
    blocked: needsShift || (isCredit ? !customerId || onCredit.paidInFull : settled.short.gt(0) || settled.extra.gt(0)),
    /** Cash or credit: neither keeps what was typed or split for the other. */
    payBy(credit: boolean) {
      setIsCredit(credit);
      setCashInput(openingAmount(credit, total, cashAllowed));
      setSplit([]);
      setGapTaken(null);
    },
    /** What was received stays paid; the rest goes on a customer's account. */
    restOnCredit: () => setIsCredit(true),
    /** What was received becomes the whole price. */
    takeGapOff() {
      setGapTaken({ was: discount });
      setDiscount(gap);
    },
    undoGap() {
      if (gapTaken) setDiscount(gapTaken.was);
      setGapTaken(null);
    },
    clear() {
      setIsCredit(false); setCashInput(""); setSplit([]); setWalletId(""); setGapTaken(null);
    },
    /** The payment as POST /sales takes it. `paid_amount` is what was handed over, the change included. */
    request: {
      is_credit: isCredit,
      payment_method: isCredit ? "credit" : parts.length ? "cash" : wholeWallet ? "wallet" : "cash",
      wallet_id: !isCredit && wholeWallet ? wholeWallet : null,
      paid_amount: (isCredit ? onCredit.down : cashInput || split.length ? received : total).toFixed(2),
      payments: parts.length
        ? parts.map((p) => ({ method: p.method, amount: p.amount, wallet_id: p.method === "wallet" && p.wallet_id ? p.wallet_id : undefined }))
        : undefined,
    },
  };
}
