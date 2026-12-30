// @vitest-environment jsdom
// The reports page in English writes nothing of its own in Arabic: every tab, with the names the server keeps
// in both languages shown in English. The other names here are English, so any Arabic left is the screen's.
import { cleanup, configure, fireEvent, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useI18nStore } from "@/i18n";
import { arabicShown } from "@app/testing/arabicShown";
import { renderWithQuery } from "@app/testing/renderWithQuery";
import { FLOW_LABEL } from "../lib";
import ReportsPage from "../screens/ReportsPage";

const sales = { total_sales: "900.00", goods_sales: "850.00", delivery_sales: "50.00", website_sales: "200.00", website_invoice_count: 2, gross_sales: "1000.00",
  returns_total: "100.00", invoice_count: 11, returns_count: 1, discounts_total: "20.00" };
const buckets = { "0-30": "100.00", "30-60": "0.00", "60-90": "0.00", "90+": "0.00" };
const side = (name: string, count: number) => ({ items: [{ id: name, name, total_debt: "100.00", buckets,
  invoices: [{ invoice: "INV-1", date: "2026-12-01", total: "150.00", remaining: "100.00", bucket: "0-30" }] }], totals: { ...buckets, total: "100.00" }, count, included: true });
const API: Record<string, unknown> = {
  "/stock/warehouses": [{ id: "w1", name: "Main branch" }, { id: "w2", name: "Second branch" }],
  "/reports/sales/daily": { ...sales, date: "2026-12-28" }, "/reports/sales/monthly": { ...sales, year: 2026, month: 12 },
  "/reports/sales/top-products": [{ product_id: "p1", product_name: "Cable", unit: null, qty: 3, revenue: "300.00" }],
  "/reports/sales/by-cashier": [{ ...sales, cashier_id: "u1", cashier_name: "Ahmed" }],
  "/reports/fields/product/size": { field: { key: "size", label: "Size", type: "text" }, rows: [{ value: null, count: 2 }, { value: "L", count: 1 }] },
  "/reports/ledger/daily-items": { date: "2026-12-28", items: [{ product_id: "p1", name: "Cable", unit: null, price: "100.00", qty: 3, total: "300.00", returns: "0" }],
    expenses: [{ note: "مصروف من الدرج", total: "20.00" }] },
  "/reports/ledger/periodic": [{ period: "2026-12", income: "300.00", returns: "0", expenses: "20.00", net: "280.00" }],
  "/reports/profit": { from_date: "2026-12-01", to_date: "2026-12-28", source: "ledger", ledger_start: "2026-12-10", total_revenue: "1000.00", total_returns: "100.00", net_revenue: "900.00",
    total_cogs: "500.00", gross_profit: "400.00", total_expenses: "50.00", other_income: "10.00", net_profit: "360.00", gross_margin: 44.4, net_margin: 40,
    expenses_detail: [{ note: "إيجارات", note_en: "Rent", amount: "50.00" }], uncosted: { products: 2, sales: "30.00" } },
  "/reports/cash-flow": { from_date: "2026-12-01", to_date: "2026-12-28", source: "operations", ledger_start: null, lines: Object.keys(FLOW_LABEL).map((key) => ({ key, in: "5.00", out: "1.00", net: "4.00" })),
    total_in: "5.00", total_out: "1.00", net_cash_flow: "4.00", opening_balance: "10.00", closing_balance: "14.00", sales_by_method: { cash: "5.00", credit: "1.00", wallet: "1.00" },
    accounts: [{ code: "1101", name: "خزنة — الرئيسية", name_en: "Safe — Main", kind: "safe", opening: "10.00", in: "5.00", out: "1.00", closing: "14.00" }] },
  "/reports/aging": { as_of: "2026-12-28", customers: side("Nasr", 1), suppliers: side("Cables Co", 12) },
  "/admin/overview": { period: { from: "2026-12-01", to: "2026-12-28" }, summary: { total_revenue: "900.00", total_profit: "360.00", profit_margin: 40, total_stock_cost: "700.00",
    total_stock_retail: "900.00", total_customer_debt: "100.00", total_supplier_debt: "50.00", total_cash_in_drawers: "20.00", total_safes_balance: "30.00", net_capital: "800.00" }, uncosted: { products: 1, sales: "30.00" },
    branches: [{ id: "w1", name: "Main branch", invoice_count: 11, revenue: "900.00", gross_profit: "360.00", uncosted_sales: "30.00", credit_sales: "0", cash_sales: "900.00" }],
    stock_per_warehouse: [{ id: "w1", name: "Main branch", stock_cost_value: "700.00", stock_retail_value: "900.00", total_units: 4, uncounted: 2 }],
    low_stock: [{ name: "Cable", unit: null, reorder_point: 5, total_qty: 1 }], customer_debts: [{ id: "c", name: "Nasr", phone: null, balance_due: "100.00" }],
    supplier_debts: [], cash_drawers: [{ name: "Main branch", cashier: "Ahmed", initial_amount: "10.00", net_movement: "10.00", expected: "20.00" }] },
};
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: { get: async (path: string) => API[path] ?? {} } }));
vi.mock("@/stores/auth", () => ({ useAuth: (pick: (s: unknown) => unknown) => pick({ user: { id: "u1", is_manager: true }, can: () => true }) }));
vi.mock("@app/lib/workspace", async (original) => ({ ...(await original<object>()), useWorkspaceProfile: () => ({ data: { fields: { product: [{ key: "size", label: "Size" }] } } }) }));

configure({ asyncUtilTimeout: 10_000 });
vi.setConfig({ testTimeout: 30_000 });
const show = (tab: string) => renderWithQuery(<MemoryRouter initialEntries={[`/reports?tab=${tab}`]}><ReportsPage /></MemoryRouter>);

/** Nor any it marks as the shop's own data: there is none here. */
const noArabic = () => { expect(arabicShown()).toEqual([]); expect(document.body.textContent).not.toMatch(/[\u0600-\u06FF]/); };

describe("on a phone", () => {
  const width = vi.spyOn(HTMLElement.prototype, "clientWidth", "get");
  beforeEach(() => { width.mockReturnValue(358); useI18nStore.getState().setLocale("en"); });
  afterEach(() => { cleanup(); width.mockReset(); useI18nStore.getState().setLocale("ar"); });
  const rows = async (list: string) => within(await screen.findByRole("list", { name: list })).getAllByRole("listitem").map((li) => li.textContent!.replace(/[\u2066\u2069]/g, ""));

  it.each([
    ["cashier", "Cashier", /Ahmed.*900\.00.*11.*1,000\.00.*100\.00.*20\.00/],
    ["periodic", "Periodic book", /^December 2026.*280\.00.*300\.00.*20\.00/],
    ["cashflow", "By money account", /Safe — Main.*14\.00.*10\.00.*5\.00.*1\.00/],
    ["aging", "Customer", /Nasr.*100\.00/],
    ["overview", "Branches", /Main branch.*900\.00.*11.*360\.00.*30\.00.*900\.00/],
  ])("%s: each row says its main number, and the rest under it", async (tab, list, says) => {
    show(tab);
    expect((await rows(list))[0]).toMatch(says);
    // What the number is, by the table's own column; and a name is never cut.
    const label = { cashier: "Net", periodic: "Net", cashflow: "End", aging: "Total", overview: "Net sales" }[tab]!;
    const ul = screen.getByRole("list", { name: list });
    expect(ul.previousElementSibling!.textContent).toBe(label);
    if (tab !== "periodic") expect(ul.querySelector("li [dir=auto]")!.className).toContain("line-clamp-3");
    noArabic();
  });

  it("keeps the overview's tables on a computer, in half the page's width too", async () => {
    width.mockReturnValue(520);
    show("overview");
    await screen.findByRole("columnheader", { name: "Products not counted yet" });
  });

  it.each([
    ["cashflow", /^Net flow4\.00EGP.*14\.00EGP.*10\.00EGP.*5\.00EGP.*1\.00EGP$/], ["aging", /^Total100\.00EGP.*100\.00EGP$/], ["overview", /^Net sales900\.00EGP.*360\.00EGPCustomers owe 100\.00EGP · Owed to suppliers 50\.00EGP · .*700\.00EGP.*50\.00EGP$/],
  ])("%s: one summary instead of the tall cards", async (tab, says) => {
    show(tab);
    await screen.findAllByRole("list");
    const summary = document.querySelector("dl")!.parentElement!;
    expect(summary.textContent!.replace(/[\u2066\u2069]/g, "")).toMatch(says);
    expect(summary.nextElementSibling!.className).toContain("max-md:hidden");
    // Each note is one piece in the page's direction: an age ("30 to 60 days") keeps its amount.
    for (const note of summary.querySelectorAll("p > span")) expect([note.getAttribute("dir"), note.className]).toEqual(["ltr", "inline-block"]);
  });

  it("opens what makes up a customer's debt", async () => {
    show("aging");
    fireEvent.click(await screen.findByRole("button", { name: "Nasr" }));
    expect((await rows("Invoices"))[0]).toMatch(/INV-1.*100\.00.*150\.00/);
  });
});

describe("the reports page in English", () => {
  beforeEach(() => useI18nStore.getState().setLocale("en"));
  afterEach(() => { cleanup(); useI18nStore.getState().setLocale("ar"); });

  it.each([
    ["daily", "2 invoices"], ["monthly", "Net sales of the month"], ["top", "Best sellers — revenue"], ["cashier", "Ahmed"], ["fields", "No value"],
    ["items", "Expense from the drawer"], ["periodic", "2026-12"], ["profit", "Rent"], ["cashflow", "Safe — Main"], ["aging", "Nasr"], ["overview", "Net working capital"],
  ])("%s", async (tab, text) => {
    show(tab);
    await screen.findAllByText(text);
    noArabic();
    expect(screen.getByRole("tab", { name: "Day book" })).toBeTruthy(); // "دفتر اليوم" is the home's "Today"
  });

  it("writes the ages in words on the page and on paper, and leaves the CSV's headings", async () => {
    show("aging");
    for (const age of ["Up to 30 days", "30 to 60 days", "60 to 90 days", "Over 90 days"]) await screen.findByRole("columnheader", { name: age });
    const written: string[] = [], files: Blob[] = [];
    vi.spyOn(window, "open").mockReturnValue({ document: { write: (html: string) => written.push(html), close() {} }, focus() {}, print() {} } as unknown as Window);
    fireEvent.click(screen.getByRole("button", { name: "Print" }));
    expect(written.join()).toContain("60 to 90 days");
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: (file: Blob) => { files.push(file); return "blob:x"; }, revokeObjectURL() {} }));
    fireEvent.click(screen.getByRole("button", { name: "CSV" }));
    const csv = await new Promise((done) => { const read = new FileReader(); read.onload = () => done(read.result); read.readAsText(files[0]); });
    expect(csv).toContain("Up to 30 days,30–60,60–90,Over 90,");
  });

  it("opens a debtor's invoices, and counts the debtors", async () => {
    show("aging");
    expect(await screen.findAllByText("1 customer")).toHaveLength(2); // the computer's card and the phone's summary
    fireEvent.click(screen.getByRole("button", { name: "Nasr" }));
    await screen.findByText("INV-1");
    expect(screen.getByText("of 150.00 EGP")).toBeTruthy();
    noArabic();
  });
});
