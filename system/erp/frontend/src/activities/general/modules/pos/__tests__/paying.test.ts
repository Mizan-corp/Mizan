// What the payment panel hands over for each way of paying.
import { describe, expect, it } from "vitest";

import { D } from "@/lib/format";
import { amountsOf, asNotes, CASH, type Choice, notesFor, overAccount, paying } from "../paying";

const him = { balance: "100.00", credit_limit: "500.00" };
const pay = (over: Partial<Choice>, now = "270", more: Partial<Parameters<typeof paying>[2]> = {}) => {
  const p = paying({ ...CASH, ...over }, D(now), { cashAllowed: true, ...more });
  return { ...p, onAccount: p.onAccount.toFixed(2), change: p.change.toFixed(2), short: p.short.toFixed(2), extra: p.extra.toFixed(2), rounding: p.rounding.toFixed(2) };
};

describe("one way", () => {
  it("cash, with nothing typed: the exact amount, and nobody is said to have handed anything over", () => {
    expect(pay({})).toMatchObject({ parts: [{ method: "cash", amount: "270.00" }], change: "0.00", waits: null });
    expect(pay({}).parts[0]).not.toHaveProperty("received");
  });
  it("cash, more than the bill: only the bill is recorded, with what was handed over and the change", () => {
    expect(pay({ received: "300" })).toMatchObject({ parts: [{ method: "cash", amount: "270.00", received: "300.00" }], change: "30.00", waits: null });
  });
  it("cash, less than the bill: waits, and never records more than was typed", () => {
    expect(pay({ received: "200" })).toMatchObject({ parts: [{ amount: "200.00" }], short: "70.00", waits: "short" });
  });
  it("cash, piastres short: rounded off", () => {
    expect(pay({ received: "270" }, "270.50")).toMatchObject({ parts: [{ amount: "270.00" }], rounding: "0.50", short: "0.00", waits: null });
  });
  it("a wallet or a bank account, once it is said which", () => {
    expect(pay({ way: "wallet" }).waits).toBe("wallet");
    expect(pay({ way: "wallet", walletId: "w" })).toMatchObject({ parts: [{ method: "wallet", amount: "270.00", wallet_id: "w" }], waits: null });
    expect(pay({ way: "bank" }).waits).toBe("bank");
    expect(pay({ way: "bank", bankId: "b" })).toMatchObject({ parts: [{ method: "bank", amount: "270.00", safe_id: "b" }], waits: null });
    expect(pay({ way: "bank" }, "270", { unlisted: true })).toMatchObject({ parts: [{ method: "bank", amount: "270.00" }], waits: null });
  });
  it("credit starts with nothing paid, and waits for the customer", () => {
    expect(pay({ way: "credit", received: "300" })).toMatchObject({ parts: [], onAccount: "270.00", waits: "customer" });
    expect(pay({ way: "credit" }, "270", { customer: him })).toMatchObject({ parts: [], onAccount: "270.00", waits: null });
  });
  it("credit over his limit waits; money of his on the account makes room", () => {
    expect(pay({ way: "credit" }, "400.01", { customer: him }).waits).toBe("limit");
    expect(overAccount(him, D("400.01"))?.toFixed(2)).toBe("0.01");
    expect(pay({ way: "credit" }, "400", { customer: him }).waits).toBeNull();
    expect(pay({ way: "credit" }, "540", { customer: { ...him, balance: "-50" } }).waits).toBeNull();
    expect(pay({ way: "credit" }, "9000", { customer: { balance: "0", credit_limit: null } }).waits).toBeNull();
  });
});

it("money held before the bill: piastres short are short", () => {
  expect(pay({ received: "270" }, "270.50", { exact: true })).toMatchObject({ rounding: "0.00", short: "0.50", waits: "short" });
  expect(pay({ way: "split", split: { cash: "100", bank: "170" } }, "270.50", { exact: true })).toMatchObject({ rounding: "0.00", short: "0.50", waits: "short" });
  expect(pay({ received: "300" }, "270.50", { exact: true })).toMatchObject({ change: "29.50", waits: null });
});

describe("split", () => {
  it("waits until it adds up, and nothing typed isn't the exact amount", () => {
    expect(pay({ way: "split" })).toMatchObject({ parts: [], short: "270.00", waits: "short" });
    expect(pay({ way: "split", split: { cash: "200" } })).toMatchObject({ short: "70.00", waits: "short" });
    expect(pay({ way: "split", split: { cash: "200", "wallet:v": "50", cheque: "20" } }).waits).toBe("bank");
    expect(pay({ way: "split", bankId: "b", split: { cash: "200", "wallet:v": "50", cheque: "20" } })).toMatchObject({
      parts: [{ method: "cash", amount: "200.00", received: "200.00" }, { method: "wallet", amount: "50.00", wallet_id: "v" }, { method: "cheque", amount: "20.00", safe_id: "b" }], waits: null });
  });
  it("the change comes out of the cash; a wallet can't pay more than the bill", () => {
    expect(pay({ way: "split", split: { cash: "100", "bank:b": "200" } })).toMatchObject({
      parts: [{ method: "cash", amount: "70.00", received: "100.00" }, { method: "bank", amount: "200.00", safe_id: "b" }], change: "30.00", waits: null });
    expect(pay({ way: "split", split: { "bank:b": "300" } })).toMatchObject({ extra: "30.00", waits: "extra" });
  });
  it("the way pressed by its name holds what the others leave: less once one is typed, and never change", () => {
    const cash = (split: Record<string, string>, now = "270") => { const p = pay({ way: "split", split, fills: "cash" }, now); return [amountsOf({ ...CASH, split, fills: "cash" }, D(now)).cash, p.change, p.waits]; };
    expect(cash({})).toEqual(["270.00", "0.00", null]);
    expect(cash({ "wallet:v": "100" })).toEqual(["170.00", "0.00", null]);
    expect(cash({ "wallet:v": "100" }, "250")).toEqual(["150.00", "0.00", null]); // a discount after
    expect(cash({ "wallet:v": "270" })).toEqual(["", "0.00", null]);
    expect(cash({ "wallet:v": "300" })).toEqual(["", "30.00", "extra"]);
    expect(pay({ way: "split", split: { "wallet:v": "270" }, fills: "cash" }).parts).toEqual([{ method: "wallet", amount: "270.00", wallet_id: "v" }]);
    // Any way, and the change is still of cash that was typed.
    expect(pay({ way: "split", split: { cash: "300", bank: "" }, fills: "bank" })).toMatchObject({ change: "30.00", parts: [{ method: "cash", amount: "270.00", received: "300.00" }] });
  });
  it("the rest on his account: the parts and the account add up to the bill, and there is no change", () => {
    const p = pay({ way: "split", split: { cash: "100" }, rest: true }, "270", { customer: him });
    expect(p).toMatchObject({ parts: [{ method: "cash", amount: "100.00" }], onAccount: "170.00", change: "0.00", waits: null });
    expect(pay({ way: "split", split: { cash: "100" }, rest: true }).waits).toBe("customer");
    expect(pay({ way: "split", split: { cash: "270" }, rest: true }, "270", { customer: him }).waits).toBe("covered");
  });
});

it("cash needs an open shift; nothing else does", () => {
  const shut = { cashAllowed: false, customer: him };
  expect(pay({}, "270", shut).waits).toBe("shift");
  expect(pay({ way: "split", split: { cash: "70", "bank:b": "200" } }, "270", shut).waits).toBe("shift");
  for (const c of [{ way: "bank", bankId: "b" }, { way: "credit" }, { way: "wallet", walletId: "w" }] as Partial<Choice>[]) expect(pay(c, "270", shut).waits).toBeNull();
});

it("a bill of nothing is confirmed with nothing", () => expect(pay({}, "0")).toMatchObject({ parts: [], onAccount: "0.00", waits: null }));

it("the amounts offered are ones a customer hands over", () => {
  expect(notesFor(D("2730"))).toEqual([2750, 2800, 3000]);
  expect(notesFor(D("45"))).toEqual([50, 100, 200]);
  expect(notesFor(D("32.50"))).toEqual([40, 50, 100]);
  expect(notesFor(D("200"))).toEqual([500, 1000]);
  expect(notesFor(D("1000"))).toEqual([]); // five 200s: the exact amount
});

it("the change is said in notes", () => {
  expect(asNotes(D("270"))).toBe("200 + 50 + 20");
  expect(asNotes(D("449.25"))).toBe("2×200 + 2×20 + 5 + 4×1 + 0.25");
  expect(asNotes(D("0"))).toBe("");
});
