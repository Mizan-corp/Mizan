// @vitest-environment jsdom
// The payment rules every till screen shares.
import { act, renderHook } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";

import { D } from "@/lib/format";
import { type Discount, discountOf } from "../lib";
import { usePayment } from "./usePayment";

/** A cart worth `goods`, whose total follows the discount on the whole sale. */
const till = (over: Partial<{ goods: string; maxDiscount: string; cashAllowed: boolean; customerId: string }> = {}) =>
  renderHook(({ customerId }) => {
    const [discount, setDiscount] = useState<Discount | null>(null);
    const goods = D(over.goods ?? "200"), whole = discountOf(discount, goods);
    return usePayment({
      total: goods.minus(whole), sums: { lines: [{ name: "x", amount: goods, off: D(0) }], goods, whole },
      discount, setDiscount, maxDiscount: over.maxDiscount ?? "100", cashAllowed: over.cashAllowed ?? true, customerId,
    });
  }, { initialProps: { customerId: over.customerId ?? "" } });

describe("usePayment", () => {
  it("credit starts with nothing paid, and going back to cash with the whole total", () => {
    const { result, rerender } = till();
    act(() => result.current.payBy(false));
    expect(result.current.request).toMatchObject({ is_credit: false, paid_amount: "200.00", payment_method: "cash" });
    act(() => result.current.payBy(true));
    expect(result.current.request).toMatchObject({ is_credit: true, paid_amount: "0.00", payment_method: "credit" });
    expect(result.current.blocked).toBe(true); // who owes it?
    rerender({ customerId: "c" });
    expect(result.current.blocked).toBe(false);
    act(() => result.current.payBy(false));
    expect(result.current.cashInput).toBe("200.00");
  });

  it("less than the total is blocked, and goes on through credit or a discount", () => {
    const { result } = till({ customerId: "c" });
    act(() => { result.current.payBy(false); });
    act(() => result.current.setCashInput("50"));
    expect(result.current.blocked).toBe(true);

    act(() => result.current.restOnCredit());
    expect(result.current.request).toMatchObject({ is_credit: true, paid_amount: "50.00" });
    expect([result.current.blocked, result.current.onCredit.owed.toString(), result.current.cash.toString()]).toEqual([false, "150", "50"]);

    act(() => result.current.payBy(false));
    act(() => result.current.setCashInput("50"));
    act(() => result.current.takeGapOff());
    expect([result.current.blocked, result.current.due.toString(), result.current.cash.toString()]).toEqual([false, "50", "50"]);
    act(() => result.current.undoGap());
    expect([result.current.blocked, result.current.due.toString()]).toEqual([true, "200"]);
  });

  it("the gap can't be a discount over the role's maximum, or without one", () => {
    const { result } = till({ maxDiscount: "10" });
    act(() => result.current.setCashInput("50"));
    expect([!!result.current.gap, result.current.gapOver]).toEqual([true, true]);
    act(() => result.current.setCashInput("190"));
    expect(result.current.gapOver).toBe(false);
    const none = till({ maxDiscount: "0" }).result;
    act(() => none.current.setCashInput("50"));
    expect(none.current.gap).toBeNull();
  });

  it("the rest of a split payment on credit keeps what each way paid", () => {
    const { result } = till({ customerId: "c" });
    act(() => { result.current.setCashInput("50"); result.current.setSplit([{ method: "wallet", amount: "100", wallet_id: "w" }]); });
    expect(result.current.blocked).toBe(true);
    act(() => result.current.restOnCredit());
    expect(result.current.request.payments).toEqual([
      { method: "cash", amount: "50.00", wallet_id: undefined }, { method: "wallet", amount: "100.00", wallet_id: "w" },
      { method: "credit", amount: "50.00", wallet_id: undefined }]);
    expect([result.current.blocked, result.current.cash.toString()]).toEqual([false, "50"]);
  });

  it("a wallet picked before an amount was typed pays nothing", () => {
    const { result } = till();
    act(() => result.current.setWalletId("w"));
    expect(result.current.request).toMatchObject({ payment_method: "wallet", wallet_id: "w", paid_amount: "200.00" });
    act(() => result.current.setCashInput("200"));
    expect(result.current.request).toMatchObject({ payment_method: "cash", wallet_id: null });
    expect(result.current.cash.toString()).toBe("200");
  });

  // The bug (31 Dec 2026): the till filled the cash box with the 50, the cashier added 50 by a wallet and read «الباقي للعميل: 50.00».
  const wallet = (amount: string) => ({ method: "wallet", amount, wallet_id: "w" });

  it("what the till put in the cash box is what the other ways leave, and never change", () => {
    const { result } = till({ goods: "50" });
    act(() => result.current.payBy(false));
    const add = (...amounts: string[]) => { act(() => result.current.setSplit(amounts.map(wallet))); const p = result.current; return [p.cashInput, p.cash.toString(), p.change.toString(), p.blocked]; };
    expect(add("")).toEqual(["50.00", "50", "0", false]);
    expect(add("20")).toEqual(["30.00", "30", "0", false]);
    expect(add("20", "10")).toEqual(["20.00", "20", "0", false]);
    expect(add("50")).toEqual(["", "0", "0", false]);
    expect(result.current.request).toMatchObject({ paid_amount: "50.00", payments: [{ method: "wallet", amount: "50.00", wallet_id: "w" }] });
    expect(add("60").slice(0, 1)).toEqual([""]);
    expect([result.current.settled.extra.toString(), result.current.blocked]).toEqual(["10", true]);
    expect(add()).toEqual(["50.00", "50", "0", false]); // taken off again
  });

  it("the change is of the cash the cashier typed", () => {
    const { result } = till({ goods: "50" });
    act(() => result.current.payBy(false));
    act(() => result.current.setSplit([wallet("20")]));
    act(() => result.current.setCashInput("100"));
    expect([result.current.change.toString(), result.current.cash.toString()]).toEqual(["70", "30"]);
    act(() => result.current.setSplit([wallet("50")]));
    expect([result.current.cashInput, result.current.change.toString()]).toEqual(["100", "100"]); // he has the 100 in his hand
    act(() => result.current.fillCash());
    expect([result.current.cashInput, result.current.change.toString()]).toEqual(["", "0"]);
    // More cash on a line of its own, typed too.
    act(() => result.current.setSplit([{ method: "cash", amount: "60", wallet_id: "" }]));
    expect([result.current.cashInput, result.current.change.toString()]).toEqual(["", "10"]);
  });

  it("it follows the total, until the cashier types: a discount given after, a line taken off", () => {
    const { result, rerender } = renderHook(({ total }) => usePayment({
      total: D(total), sums: { lines: [], goods: D(total), whole: D(0) }, discount: null, setDiscount: () => {}, maxDiscount: "100", cashAllowed: true, customerId: "",
    }), { initialProps: { total: "50" } });
    act(() => result.current.payBy(false));
    act(() => result.current.setSplit([wallet("20")]));
    rerender({ total: "45" });
    expect([result.current.cashInput, result.current.change.toString()]).toEqual(["25.00", "0"]);
    act(() => result.current.setCashInput((was) => was.slice(0, 2)));
    rerender({ total: "40" });
    expect([result.current.cashInput, result.current.change.toString()]).toEqual(["25", "5"]);
  });

  it("on credit the till puts nothing there, and nothing is change", () => {
    const { result } = till({ goods: "50", customerId: "c" });
    act(() => result.current.payBy(false));
    act(() => result.current.payBy(true));
    act(() => result.current.setSplit([wallet("20")]));
    expect([result.current.cashInput, result.current.change.toString(), result.current.cash.toString(), result.current.onCredit.owed.toString()]).toEqual(["", "0", "0", "30"]);
    act(() => result.current.payBy(false));
    expect([result.current.cashInput, result.current.split]).toEqual(["50.00", []]);
  });

  it("without a shift no cash is taken, typed or not", () => {
    const { result } = till({ cashAllowed: false });
    act(() => result.current.payBy(false));
    expect([result.current.needsShift, result.current.blocked]).toEqual([true, true]);
    act(() => result.current.setWalletId("w"));
    expect(result.current.blocked).toBe(false);
  });
});
