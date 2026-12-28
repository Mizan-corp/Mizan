// @vitest-environment jsdom
// What the owner reads about payments: invoices in words, and no online payment while there is none.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import type { Invoice, Owner, PlansResponse, Workspace } from "@app/lib/data";

const state = vi.hoisted(() => ({ online: false }));
vi.mock("@app/lib/data", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@app/lib/data")>()),
  usePlans: () => ({
    data: {
      annual_months_charged: 10, all_activities: "كل الأنشطة", online_payment: state.online, payment_methods: [], test_mode: false,
      plans: [["starter", 449], ["pro", 899], ["enterprise", null]].map(([id, price]) => ({ id, price_monthly_egp: price, price_annual_egp: price && Number(price) * 10, features: [] })),
    } as unknown as PlansResponse,
  }),
}));

import { InvoiceTable, paidFor } from "./Invoices";
import { Plans } from "./Workspace";

afterEach(cleanup);

const invoice: Invoice = {
  ref: "INV-1", workspace_id: "w1", workspace_name: "محل النور", plan: "pro", cycle: "monthly", months: 1, items: [], amount_egp: 899,
  method: "instapay", status: "paid", period_start: "2026-12-28T10:00:00Z", period_end: "2027-01-27T10:00:00Z",
  paid_at: "2026-12-28T10:00:00Z", voided_at: null, created_at: "2026-12-28T10:00:00Z",
};
/** The table and the phone's list hold the same words: read the list. */
const list = (over: Partial<Invoice>) => {
  render(<MemoryRouter><InvoiceTable invoices={[{ ...invoice, ...over }]} /></MemoryRouter>);
  return screen.getByRole("list").textContent!;
};
const receipts = () => screen.queryAllByRole("button", { name: "تنزيل إيصال INV-1" }).length;

describe("the owner's invoices", () => {
  it("say what was paid for and how", () => {
    expect([{}, { months: 2 }, { months: 6 }, { months: 12 }, { months: 0 }, { months: null, cycle: "annual" }].map((o) => paidFor({ ...invoice, ...o })))
      .toEqual(["المحترفين · شهر", "المحترفين · شهران", "المحترفين · 6 أشهر", "المحترفين · سنة", "تجهيز ميزان على يد فريقنا", "المحترفين · سنوي"]);
    const text = list({ items: [{ key: "setup", amount_egp: 0 }] });
    expect(text).toContain("إنستاباي · 28 ديسمبر 2026");
    expect(text).toContain("تجهيز ميزان على يد فريقنا: مجانًا");
    expect(receipts()).toBe(2);
  });

  it("a free period is free, with no receipt", () => {
    const text = list({ months: null, method: "complimentary", amount_egp: 0 });
    expect(text).toContain("المحترفين · فترة مجانية");
    expect(text).toContain("مجانًا");
    expect(text).not.toContain("complimentary");
    expect(receipts()).toBe(0);
  });

  it("a void invoice says so, with no period and no receipt", () => {
    const text = list({ status: "void", voided_at: "2026-12-29T10:00:00Z" });
    expect(text).toContain("ملغاة");
    expect(text).toContain("أُلغيت في 29 ديسمبر 2026، ولا تُحتسب");
    expect(text).not.toContain("يناير");
    expect(receipts()).toBe(0);
  });

  it("setup alone has no plan and no period", () => {
    const text = list({ months: 0, period_end: null, amount_egp: 1500, method: "cash", items: [{ key: "setup", amount_egp: 1500 }] });
    expect(text).toContain("تجهيز ميزان على يد فريقنا");
    expect(text).toContain("نقدًا");
    expect(text).not.toContain("المحترفين");
  });
});

describe("how to pay", () => {
  const w = { id: "w1", name: "محل النور", slug: "alnour", plan: "trial", status: "active" } as Workspace;
  const show = () => render(<MemoryRouter><Plans w={w} me={{ email_verified: true } as Owner} /></MemoryRouter>);

  it("is WhatsApp or a call while there is no online payment", () => {
    state.online = false;
    show();
    expect(screen.getByText("كيف تدفع")).toBeTruthy();
    expect(screen.getAllByRole("link").map((a) => a.getAttribute("href")!.split(/[?]/)[0])).toEqual([
      "https://wa.me/201067790350", "tel:+201067790350", ...Array(3).fill("https://wa.me/201067790350"),
    ]);
    expect(screen.queryByRole("button")).toBeNull(); // nothing that opens a checkout
    expect(document.body.textContent).not.toMatch(/Paymob|بطاقات/);
  });

  it("goes back to the checkout when there is", () => {
    state.online = true;
    show();
    expect(screen.queryByText("كيف تدفع")).toBeNull();
    expect(screen.getAllByRole("button", { name: "اشترك" })).toHaveLength(2); // Enterprise stays by agreement
  });
});
