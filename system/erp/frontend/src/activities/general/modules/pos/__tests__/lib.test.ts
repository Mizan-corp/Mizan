import { describe, expect, it } from "vitest";
import { D } from "@/lib/format";
import { erpFormat } from "@app/lib/erpStrings";
import "../posStrings";
import {
  CASH_NEEDS_SHIFT, SHIFT_REQUIRED, canApprove, canCancelTx, canOverridePrice, chargingNothing, closeDifference, creditParts, discountOf, gapDiscount, linePrice, lineTotal,
  inCredit, itemCount, nextDayIssue, openingAmount, overLimit, paidParts, paymentGate, posSettings, priceChanged, readDiscount, readQty, soldInFractions, settle, splitScan, stepQty, tooMuch,
} from "../lib";

const holder = (...perms: string[]) => (p: string) => p.split("|").some((x) => perms.includes(x));
const product = { retail_price: "100", wholesale_price: "85" };

describe("posSettings", () => {
  it("falls back to the manifest's defaults and reads saved strings", () => {
    expect(posSettings(undefined)).toMatchObject({ requireActiveShift: true, allowPriceOverride: false, autoPrintReceipt: false, enableQuickNumpad: true });
    expect(posSettings({ require_active_shift: "false", auto_print_receipt: true, enable_quick_numpad: "0", allow_price_override: "true" }))
      .toMatchObject({ requireActiveShift: false, allowPriceOverride: true, autoPrintReceipt: true, enableQuickNumpad: false });
  });
});

it("itemCount counts as people do", () => {
  const say = (locale: "ar" | "en") => [1, 2, 3, 11].map((n) => itemCount(n, (ar, vars) => erpFormat(locale, ar, vars)));
  expect(say("ar")).toEqual(["صنف واحد", "صنفين", "3 أصناف", "11 صنف"]);
  expect(say("en")).toEqual(["1 product", "2 products", "3 products", "11 products"]);
});

it("says what a customer has left with the shop, and never as a debt below zero", () => {
  const say = (locale: "ar" | "en", balance: string) => inCredit(balance, (ar, vars) => erpFormat(locale, ar, vars));
  expect(say("ar", "-190.00")).toMatch(/^ليه عندك 190\.00 /);
  expect(say("en", "-190.00")).toMatch(/^190\.00 .+ in credit$/);
  expect(say("ar", "190.00")).toBeNull();
  expect(say("ar", "0")).toBeNull();
});

describe("a product nobody has priced", () => {
  const line = (name: string, retail_price: string, wholesale_price: string, price?: string) => ({ product: { name, retail_price, wholesale_price }, qty: "1", price });
  const cart = [line("tea", "50.00", "0"), line("new", "0.00", "0.00"), line("bulk", "0", "85.00"), line("typed", "0", "0", "30"), line("gift", "20", "0", "0")];

  it("is told from one put at 0 by hand", () => {
    expect(chargingNothing(cart, "retail", true)).toEqual({ unpriced: ["new", "bulk"], free: ["gift"] });
  });
  it("sells in the mode it is priced for, and a typed price counts only for whoever may type it", () => {
    expect(chargingNothing(cart, "wholesale", true).unpriced).toEqual(["new"]);
    expect(chargingNothing(cart, "retail", false)).toEqual({ unpriced: ["new", "bulk", "typed"], free: [] });
  });
  it("less than half a piastre is nothing, as on the server", () => {
    expect(chargingNothing([line("dust", "0.004", "0"), line("piastre", "0.01", "0")], "retail", false).unpriced).toEqual(["dust"]);
  });
});

describe("quantities", () => {
  const units = posSettings(undefined).fractionalUnits;
  it("the unit decides: weight and length in fractions, pieces whole", () => {
    for (const unit of ["كيلو", "كيلو جرام", "كجم", "متر", "م²", "م2", "لتر", "KG", "m "]) expect(soldInFractions({ unit }, units)).toBe(true);
    for (const unit of ["عدد", "قطعة", "علبة", "كرتونة", "لفة", ""]) expect(soldInFractions({ unit }, units)).toBe(false);
    // What a scale weighs is sold by weight, whatever its unit says.
    expect(soldInFractions({ unit: "عدد", extra: { scale_code: "123" } }, units)).toBe(true);
  });
  it("the shop's own list replaces the default", () => {
    const own = posSettings({ fractional_units: "لفّة ، بكرة" }).fractionalUnits;
    expect(soldInFractions({ unit: "لفه" }, own)).toBe(true);
    expect(soldInFractions({ unit: "متر" }, own)).toBe(false);
  });
  it("reads what is typed, exactly", () => {
    expect(readQty("2.5", true)).toEqual({ qty: "2.5" });
    expect(readQty("٢٫٣٣٥", true)).toEqual({ qty: "2.335" });
    expect(readQty("0.125", true)).toEqual({ qty: "0.125" });
    expect(readQty("12", false)).toEqual({ qty: "12" });
    expect(readQty("3.0", false)).toEqual({ qty: "3" });
    expect(readQty("2.5", false)).toEqual({ issue: "whole" });
    for (const bad of ["", "0", "-1", "abc", "1.2345", "1e3"]) expect(readQty(bad, true)).toEqual({ issue: "invalid" });
  });
  it("half a kilo is half, however it is typed", () => {
    for (const half of ["0,500", "٠,٥٠٠", "٠٬٥٠٠", "0,5"]) {
      expect(readQty(half, true)).toEqual({ qty: "0.5" });
      expect(readQty(half, false)).toEqual({ issue: "whole" }); // was 500 pieces
      expect(readQty(splitScan(`${half}*6221000000015`).times!, true)).toEqual({ qty: "0.5" });
      expect(readDiscount(half, "amount")).toEqual({ discount: { kind: "amount", value: "0.5" } });
    }
  });
  it("steps without binary drift, never down to nothing", () => {
    expect(stepQty("1.005", 1)).toBe("2.005"); // 2.0049999999999994 in floats
    expect(stepQty("2.5", -1)).toBe("1.5");
    expect(stepQty("0.5", -1)).toBe("0.5");
    expect(stepQty("1", -1)).toBe("1");
  });
  it("reads a quantity typed before the code", () => {
    expect(splitScan("2.5*6221000000015")).toEqual({ times: "2.5", code: "6221000000015" });
    expect(splitScan("6221000000015 ")).toEqual({ times: null, code: "6221000000015" });
  });
});

describe("discounts", () => {
  it("reads an amount or a percentage, in either digits", () => {
    expect(readDiscount("5", "amount")).toEqual({ discount: { kind: "amount", value: "5" } });
    expect(readDiscount("١٠٪", "amount")).toEqual({ discount: { kind: "percent", value: "10" } });
    expect(readDiscount("12.5", "percent")).toEqual({ discount: { kind: "percent", value: "12.5" } });
    for (const none of ["", " ", "0", "0%"]) expect(readDiscount(none, "amount")).toEqual({ discount: null });
    for (const bad of ["abc", "-5", "101%", "1.234"]) expect(readDiscount(bad, "amount")).toEqual({ issue: "invalid" });
  });
  it("is rounded to the piastre and never more than the price", () => {
    const line = D("38.50").times("2.335"); // 89.8975
    expect(discountOf({ kind: "percent", value: "10" }, line).toString()).toBe("8.99");
    expect(discountOf({ kind: "percent", value: "100" }, line).toString()).toBe("89.9");
    expect(discountOf({ kind: "amount", value: "500" }, line).toString()).toBe("89.9");
    expect(discountOf(null, line).toString()).toBe("0");
  });
  it("in pounds, isn't above what it comes off", () => {
    const line = D("38.50").times("2.335"); // 89.8975, which is 89.90
    expect(["89.90", "89.91", "9999"].map((value) => tooMuch({ kind: "amount", value }, line))).toEqual([false, true, true]);
    expect(tooMuch({ kind: "percent", value: "100" }, line)).toBe(false);
    expect(tooMuch(null, line)).toBe(false);
  });
  it("holds a line and the whole sale to the role's maximum, as the server does", () => {
    const line = (amount: string, off: string) => ({ name: "Item", amount: D(amount), off: D(off) });
    expect(overLimit([line("100", "10")], D(0), "10")).toBeNull();
    expect(overLimit([line("100", "10.01")], D(0), "10")).toEqual({ name: "Item" });
    expect(overLimit([line("100", "5")], D("5"), "10")).toBeNull();
    expect(overLimit([line("100", "10")], D("0.01"), "10")).toEqual({ name: null });
    expect(overLimit([line("89.8975", "8.99")], D(0), "10")).toBeNull();
  });
});

describe("price override", () => {
  it("needs the setting and the permission", () => {
    expect(canOverridePrice({ allowPriceOverride: true }, holder("sales:override_price"))).toBe(true);
    expect(canOverridePrice({ allowPriceOverride: true }, holder("pos"))).toBe(false);
    expect(canOverridePrice({ allowPriceOverride: false }, holder("sales:override_price"))).toBe(false);
  });
  it("uses the typed price only when allowed", () => {
    const line = { product, qty: "2", discount: { kind: "amount" as const, value: "10" }, price: "90" };
    expect(linePrice(line, "retail", true).toString()).toBe("90");
    expect(linePrice(line, "retail", false).toString()).toBe("100");
    expect(linePrice(line, "wholesale", false).toString()).toBe("85");
    expect(lineTotal(line, "retail", true).toString()).toBe("170");
    expect(priceChanged(line, "retail", true)).toBe(true);
    expect(priceChanged(line, "retail", false)).toBe(false);
    // An empty or bad price falls back to the product's.
    expect(linePrice({ ...line, price: "" }, "retail", true).toString()).toBe("100");
    expect(linePrice({ ...line, price: "-1" }, "retail", true).toString()).toBe("100");
  });
});

describe("paymentGate", () => {
  it("follows require_active_shift", () => {
    expect(paymentGate(undefined, true).canPay).toBe(false);
    expect(paymentGate(true, true)).toEqual({ canPay: true, cashAllowed: true, message: null });
    expect(paymentGate(false, true)).toEqual({ canPay: false, cashAllowed: false, message: SHIFT_REQUIRED });
    expect(paymentGate(false, false)).toEqual({ canPay: true, cashAllowed: false, message: CASH_NEEDS_SHIFT });
  });
});

describe("the drawer", () => {
  it("approvers are supervisors or managers with shifts", () => {
    expect(canApprove(false, holder("supervise"))).toBe(true);
    expect(canApprove(true, holder("shifts"))).toBe(true);
    expect(canApprove(true, holder("pos"))).toBe(false);
    expect(canApprove(false, holder("shifts"))).toBe(false);
  });
  it("cancels only rows entered by hand in an open shift", () => {
    const row = { id: "1", type: "expense", ref_id: null, cancelled_at: null };
    expect(canCancelTx(row, true, true)).toBe(true);
    expect(canCancelTx(row, true, false)).toBe(false);
    expect(canCancelTx(row, false, true)).toBe(false);
    expect(canCancelTx({ ...row, type: "sale", ref_id: "s" }, true, true)).toBe(false);
    expect(canCancelTx({ ...row, type: "revenue_delivery" }, true, true)).toBe(false);
    expect(canCancelTx({ ...row, cancelled_at: "2026-01-01" }, true, true)).toBe(false);
  });
  it("names the difference at closing and bounds what stays", () => {
    expect(closeDifference("", 100)).toBeNull();
    expect(closeDifference("90", "100")).toMatchObject({ label: "عجز" });
    expect(closeDifference("100", "100.00")?.label).toBe("مطابق");
    expect(closeDifference("120", 100)?.value.toString()).toBe("20");
    expect(nextDayIssue("100", "")).toBeNull();
    expect(nextDayIssue("100", "150")).toContain("أكبر");
    expect(nextDayIssue("100", "-1")).not.toBeNull();
    expect(nextDayIssue("100", "50")).toBeNull();
  });
});

describe("cash or credit", () => {
  const total = D("200");
  it("cash starts with the whole total, credit with nothing, and so does each switch", () => {
    // The bug: the total stayed in the hidden cash box, and the sale was on credit and fully paid.
    expect(openingAmount(false, total, true)).toBe("200.00");
    expect(openingAmount(true, total, true)).toBe("");
    expect(openingAmount(false, total, false)).toBe(""); // no shift: no cash
  });

  it("on credit, what is typed is a down payment and the customer owes the rest", () => {
    const parts = (typed: string) => { const p = creditParts(typed, total); return [p.down.toString(), p.owed.toString(), p.paidInFull]; };
    expect(parts("")).toEqual(["0", "200", false]);
    expect(parts("50")).toEqual(["50", "150", false]);
    expect(parts("200")).toEqual(["200", "0", true]);
    expect(parts("250")).toEqual(["250", "0", true]);
    expect(creditParts("", D("0")).paidInFull).toBe(false); // nothing to pay
  });
});

describe("what was received", () => {
  const total = D("200");
  const wallet = (amount: string) => ({ method: "wallet", amount, wallet_id: "w" });
  const says = (typed: string, split: { method: string; amount: string }[] = []) =>
    Object.fromEntries(Object.entries(settle(typed, split, total)).filter(([k, v]) => k === "due" || !v.isZero()).map(([k, v]) => [k, v.toString()]));

  it("nothing typed is the exact total, and more than it is change", () => {
    expect(says("")).toEqual({ due: "200" });
    expect(says("200.00")).toEqual({ due: "200" });
    expect(says("500")).toEqual({ due: "200", change: "300" });
  });

  it("less than the total can't be confirmed, except piastres", () => {
    expect(says("50")).toEqual({ due: "200", short: "150" }); // the bug: recorded as 200
    expect(says("0")).toEqual({ due: "200", short: "200" });
    expect(says("199")).toEqual({ due: "200", short: "1" });
    expect(says("199.01")).toEqual({ due: "199.01", rounding: "0.99" });
    expect(Object.fromEntries(Object.entries(settle("0", [], D("0.5"))).map(([k, v]) => [k, v.toString()]))).toMatchObject({ short: "0.5", rounding: "0" });
  });

  it("a split payment follows the same rule", () => {
    expect(says("50", [wallet("100")])).toEqual({ due: "200", short: "50" });
    expect(says("", [wallet("199.5")])).toEqual({ due: "199.5", rounding: "0.5" });
    expect(says("150", [wallet("100")])).toEqual({ due: "200", change: "50" });
    expect(says("50", [wallet("250")])).toEqual({ due: "200", change: "100", extra: "50" });
  });

  it("the change comes out of the cash, not the wallet", () => {
    expect(paidParts("150", [wallet("100")], D("50"))).toEqual([{ method: "cash", amount: "100.00" }, { ...wallet("100"), amount: "100.00" }]);
    expect(paidParts("50", [wallet("200")], D("50"))).toEqual([{ ...wallet("200"), amount: "200.00" }]);
    expect(paidParts("", [wallet("")], D("0"))).toEqual([]);
    // Cash in the box and again under it is one line.
    expect(paidParts("50", [{ method: "cash", amount: "30" }, wallet("120")], D("0"))).toEqual([{ method: "cash", amount: "80.00" }, { ...wallet("120"), amount: "120.00" }]);
  });

  it("the gap as a discount brings the total to what was received, or a piastre over it", () => {
    expect(gapDiscount(D("150"), D("10"), D("200"), total)).toEqual({ kind: "amount", value: "160.00" });
    // 100 before a VAT of 14%: 50 of the 114 are 43.859… before it.
    expect(gapDiscount(D("50"), D("0"), D("100"), D("114"))).toEqual({ kind: "amount", value: "43.85" });
  });
});
