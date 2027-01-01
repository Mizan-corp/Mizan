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
    stock_surplus: { amount: "4.00", without_cost: 0 }, late_cost: { amount: "120.00", months: [{ month: "2026-10", amount: "50.00" }, { month: "2026-11", amount: "70.00" }] },
    expenses_detail: [{ note: "عجز الورديات", note_en: "Shift shortages", amount: "50.00", opens: "shift_shortage", without_cost: 0 }, { note: "إيجارات", note_en: "Rent", amount: "30.00", opens: null, without_cost: 0 }, { note: "بضاعة ضاعت في النقل", note_en: "Goods lost in transfer", amount: "20.00", opens: "transfer_loss", without_cost: 2 }], uncosted: { products: 2, sales: "30.00" } },
  "/reports/profit/stock": { total: 2, total_value: "15.00", page: 1, pages: 1, items: [
    { id: "m1", at: "2026-12-20T10:00:00Z", counted_at: "2026-12-22T10:00:00Z", product_id: "p1", name: "كابل", name_en: "Cable", unit: "قطعة", branch: "Main branch", kind: "adjustment_out", ref_type: "transfer_lost", qty: "-3.000", value: "15.00",
      note: "ضاع أو اتكسر في التحويل", by_name: "Ahmed", transfer_id: "t1", transfer_number: "TR-7", stocktake_id: null, stocktake_number: null },
    { id: "m2", at: "2026-12-19T10:00:00Z", product_id: "p2", name: "Case", name_en: null, unit: "قطعة", branch: "Main branch", kind: "damage", ref_type: null, qty: "-1.000", value: null,
      note: "dropped", by_name: null, transfer_id: null, transfer_number: null, stocktake_id: null, stocktake_number: null }] },
  "/reports/profit/shifts": { total: 8, total_value: "95.00", page: 1, pages: 1, items: [
    { id: "s1", shift_id: "s", kind: "closed", at: "2026-12-19T18:00:00Z", value: "120.00", ref: null, branch: "Main branch", cashier: "Karim", started_at: "2026-12-19T08:00:00Z", closed_at: "2026-12-19T18:00:00Z" },
    { id: "s2", shift_id: "s", kind: "late_sale", at: "2026-12-20T10:00:00Z", value: "20.00", ref: "INV-9", branch: "Main branch", cashier: "Karim", started_at: "2026-12-19T08:00:00Z", closed_at: "2026-12-19T18:00:00Z" },
    { id: "s3", shift_id: "s", kind: "never_taken", at: "2026-12-21T10:00:00Z", value: "-80.00", ref: "Hany", branch: "Main branch", cashier: "Karim", started_at: "2026-12-19T08:00:00Z", closed_at: "2026-12-19T18:00:00Z" },
    { id: "s4", shift_id: null, kind: "owed", at: "2026-12-22T00:00:00Z", value: "10.00", ref: "Samir", branch: null, cashier: null, started_at: null, closed_at: null },
    { id: "s7", shift_id: "s", kind: "held", at: "2026-12-22T10:00:00Z", value: "60.00", ref: "Nada", branch: "Main branch", cashier: "Karim", started_at: "2026-12-19T08:00:00Z", closed_at: "2026-12-19T18:00:00Z" },
    { id: "s8", shift_id: "s", kind: "held", at: "2026-12-22T11:00:00Z", value: "5.00", ref: null, branch: "Main branch", cashier: "Karim", started_at: "2026-12-19T08:00:00Z", closed_at: "2026-12-19T18:00:00Z" },
    { id: "s5", shift_id: null, kind: "salary", at: "2026-12-22T00:00:00Z", value: "-70.00", ref: "2026-11", branch: "Main branch", cashier: null, started_at: null, closed_at: null },
    { id: "s6", shift_id: null, kind: "salary", at: "2026-12-22T00:00:00Z", value: "30.00", ref: "2026-10", branch: "Main branch", cashier: null, started_at: null, closed_at: null }] },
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
    for (const note of summary.querySelectorAll("p > span")) { expect(note.getAttribute("dir")).toBe("ltr"); expect(note.className).toContain("inline-block"); }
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
    ["items", "Expense from the drawer"], ["periodic", /December 2026/], ["profit", "Rent"], ["cashflow", "Safe — Main"], ["aging", "Nasr"], ["overview", "Net working capital"],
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

  it("opens the closed months behind a cost that came after them", async () => {
    show("profit");
    fireEvent.click(await screen.findByRole("button", { name: "Cost of goods sold in closed months" }));
    const dialog = await screen.findByRole("dialog");
    const lines = within(dialog).getAllByRole("listitem").map((li) => li.textContent!.replace(/[\u2066\u2069]/g, ""));
    expect(lines).toEqual([expect.stringMatching(/^October 2026.*50\.00/), expect.stringMatching(/^November 2026.*70\.00/)]);
    expect(dialog.textContent).toMatch(/Total.*120\.00/);
    noArabic();
  });

  it("opens the movements behind what the stock lost, and says what has no cost", async () => {
    show("profit");
    expect(await screen.findByText("Products with no cost: 2")).toBeTruthy();
    for (const words of ["Expenses and losses", "Plus stock found: 4.00 EGP", "Plus other income: 6.00 EGP"]) expect(screen.getByText(words)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Goods lost in transfer" }));
    expect((await screen.findByRole("link", { name: "Transfer TR-7" })).getAttribute("href")).toContain("/inventory/transfers/t1");
    expect([screen.getByText("No cost"), screen.getByText("dropped"), screen.getByText("Damaged")]).toHaveLength(3);
    expect(screen.getAllByText(/^Its month was closed, so it counts on the day its cost was written: .*2026/)).toHaveLength(1);
    expect(screen.getByRole("dialog").textContent!.replace(/[\u2066-\u2069]/g, "")).toMatch(/The books have -20\.00 EGP and these movements -15\.00 EGP/);
    noArabic();
  });

  it("opens the shifts behind their shortage, and says what changed each", async () => {
    show("profit");
    fireEvent.click(await screen.findByRole("button", { name: "Shift shortages" }));
    await screen.findByText(/Drawer short when counted/);
    const said = screen.getByRole("dialog").textContent!.replace(/[\u2066-\u2069]/g, "");
    for (const words of ["Karim’s shift", "Invoice INV-9 arrived after the shift closed", "A payment from Hany was never taken", "Given back to Samir from the shortage deduction", "Recorded as with Nada, then counted as a shortage",
      "Recorded as with somebody on the team, then counted as a shortage",
      "Salaries of November 2026", "Shortage deducted from the salaries", "Salaries of October 2026", "Given back in the salaries from the shortage deduction"]) expect(said).toContain(words);
    expect(said).toMatch(/Shortage deducted from the salaries · Main branch · 22 Dec 2026(?!,)/);
    expect(said).toMatch(/The books have -50\.00 EGP and these shifts -95\.00 EGP/);
    noArabic();
  });

  // [what the server adds to the line, what the list shows]: a cost is below zero, as in the report.
  it.each([
    ["shift_shortage", "Shift shortages", "expense", [["40.00", "-40.00"], ["30.00", "-30.00"], ["-80.00", "80.00"], ["-10.00", "10.00"]], "-20.00", "20.00"],
    ["shift_shortage", "Shift shortages", "expense", [["40.00", "-40.00"], ["-10.00", "10.00"]], "30.00", "-30.00"],
    ["loss", "Inventory shortage and damage", "expense", [["15.00", "-15.00"], ["5.00", "-5.00"]], "20.00", "-20.00"],
    ["transfer_loss", "Goods lost in transfer", "expense", [["15.00", "-15.00"]], "15.00", "-15.00"],
    ["surplus", "Stock found over the record", "income", [["15.00", "15.00"], ["-5.00", "-5.00"]], "10.00", "10.00"],
  ])("what is behind a line ends with the line's own number: %s", async (opens, label, side, items, total, shown) => {
    const path = opens === "shift_shortage" ? "/reports/profit/shifts" : "/reports/profit/stock";
    const was = { ...API };
    const [row] = (API[path] as { items: object[] }).items;
    API[path] = { total: items.length, total_value: total, page: 1, pages: 1, items: items.map(([value], i) => ({ ...row, id: `x${i}`, value })) };
    API["/reports/profit"] = { ...(API["/reports/profit"] as object), other_income: "10.00", stock_surplus: side === "income" ? { amount: total, without_cost: 0 } : null,
      expenses_detail: side === "expense" ? [{ note: "عجز", note_en: label, amount: total, opens, without_cost: 0 }] : [] };
    try {
      show("profit");
      const open = await screen.findByRole("button", { name: label });
      const plain = (el: Element) => el.textContent!.replace(/[\u2066-\u2069]/g, "");
      expect(plain(open.closest("tr")!.lastElementChild!)).toBe(`${shown} EGP`);
      fireEvent.click(open);
      const dialog = await screen.findByRole("dialog");
      await within(dialog).findByText("Total");
      const amounts = [...dialog.querySelectorAll("p.num, span.num")].map(plain);
      expect(amounts).toEqual([...items.map(([, seen]) => `${seen} EGP`), `${shown} EGP`]);
      expect(within(dialog).queryByRole("status")).toBeNull(); // the books and the list are one number
    } finally {
      Object.assign(API, was);
    }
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
