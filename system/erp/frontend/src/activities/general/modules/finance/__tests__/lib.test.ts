import { describe, expect, it } from "vitest";
import { expenseActions, expenseStatus, pageCount, recurrenceBody } from "../lib";

describe("expenseActions", () => {
  it("lets only a draft be decided or edited in full", () => {
    expect(expenseActions({ status: "draft" })).toEqual({ edit: "full", approve: true, reject: true, remove: true, cancel: false });
  });
  it("keeps a decided expense to its notes", () => {
    expect(expenseActions({ status: "approved", payment_method: "cash" })).toEqual({ edit: "notes", approve: false, reject: false, remove: false, cancel: true });
    expect(expenseActions({ status: "rejected" })).toMatchObject({ edit: "notes", approve: false, remove: true, cancel: false });
    expect(expenseActions({ status: "cancelled" })).toMatchObject({ edit: "notes", remove: false, cancel: false });
  });
  it("leaves the payroll's expense to the payroll screen", () => {
    expect(expenseActions({ status: "approved", payment_method: "payroll" }).cancel).toBe(false);
  });
});

describe("expenseStatus", () => {
  it("says salaries are paid only once they left a safe or a wallet", () => {
    const salaries = { status: "approved", amount: "3000.00", payment_method: "payroll", safe_id: null, wallet_id: null } as const;
    expect(expenseStatus(salaries).label).toBe("معتمد، لسه ما اتصرفش");
    expect(expenseStatus({ ...salaries, safe_id: "s1" }).label).toBe("معتمد ومصروف");
    expect(expenseStatus({ ...salaries, amount: "0.00" }).label).toBe("معتمد"); // all of it was taken in advance
    expect(expenseStatus({ ...salaries, status: "cancelled" }).label).toBe("ملغى"); // reopened: no money came back
    expect(expenseStatus({ status: "approved", payment_method: "cash" }).label).toBe("معتمد ومصروف");
    expect(expenseStatus({ status: "cancelled", payment_method: "cash" }).label).toBe("ملغى (أُعيد المبلغ)");
  });
});

describe("recurrenceBody", () => {
  it("sends the interval and end only when the expense recurs", () => {
    expect(recurrenceBody({ is_recurring: true, recurring_interval: "weekly", recurring_end_date: "" }))
      .toEqual({ is_recurring: true, recurring_interval: "weekly", recurring_end_date: null });
    expect(recurrenceBody({ is_recurring: false, recurring_interval: "monthly", recurring_end_date: "2026-12-31" }))
      .toEqual({ is_recurring: false, recurring_interval: null, recurring_end_date: null });
  });
});

describe("pageCount", () => {
  it("has at least one page", () => {
    expect(pageCount(0, 25)).toBe(1);
    expect(pageCount(25, 25)).toBe(1);
    expect(pageCount(26, 25)).toBe(2);
  });
});
