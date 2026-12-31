// @vitest-environment jsdom
// The accounting screens in English write nothing of their own in Arabic: every page and report, an opened
// entry and the entry form. Accounts show their English name; the other names here are English.
import { cleanup, configure, fireEvent, screen, within } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import { useI18nStore } from "@/i18n";
import { arabicShown } from "@app/testing/arabicShown";
import { renderWithQuery } from "@app/testing/renderWithQuery";
import { lineIssues, monthLabel, printHtml, SOURCE_LABEL, sourceLabel, type AccountInfo, type LineForm } from "../lib";
import type { Draft } from "../api";
import { DraftForm } from "../components/DraftForm";
import AccountsPage from "../screens/AccountsPage";
import JournalPage from "../screens/JournalPage";
import OpeningPage from "../screens/OpeningPage";
import PeriodsPage from "../screens/PeriodsPage";
import ReportsPage from "../screens/ReportsPage";

const ref = { id: "a1", code: "1101", name: "الخزينة", name_en: "Cash", type: "asset" };
const group = { ...ref, id: "g1", code: "11", name: "أصول متداولة", name_en: "Current assets" };
const account = { ...ref, parent_id: "g1", is_group: false, role: null, active: true, money_kind: "safe", children: [], level: 1 };
const sums = { opening_debit: 0, opening_credit: 0, debit: 10, credit: 10, closing_debit: 10, closing_credit: 10 };
const section = { lines: [{ ...ref, amount: 100 }], total: 100 };
const entry = { id: "e1", number: "JV-1", date: "2026-12-20", source_type: "manual", source_id: "d1", event: "post", memo: "Rent", warehouse_id: "w1", reverses_id: null, created_by: "u1",
  created_at: "2026-12-20T10:00:00Z", amount: 100, reversed: false, reversed_by: null };
const row = { account_id: "a1", account_code: "1101", account_name: "الخزينة", account_name_en: "Cash", debit: 10, credit: 0, party_type: "customer", party_id: "c1", party_name: "Nasr", warehouse_id: "w1" };
const lines = { opening_balance: 0, lines: [{ ...row, entry_id: "e1", number: "JV-1", date: "2026-12-20", source_type: "sale", source_id: "s", event: "reverse", memo: "Note", balance: 10 }],
  page: 1, page_size: 100, count: 300, total_debit: 10, total_credit: 0, closing_balance: 10 };
const month = (name: string, more = {}) => ({ month: name, status: "closed", closed_at: "2026-12-01T10:00:00Z", closed_by_name: "Ahmed", reopened_at: null, reopened_by_name: null, reopen_reason: null,
  current: false, can_close: false, can_reopen: false, ...more });
const code = [{ tax_code: "standard", label: "خاضع للضريبة (14%)", taxable: 100, tax: 14, documents: 1 }, { tax_code: "zero", label: "خاضع بنسبة صفر", taxable: 1, tax: 0, documents: 1 },
  { tax_code: "exempt", label: "معفى من الضريبة", taxable: 1, tax: 0, documents: 1 }];
const API: Record<string, unknown> = {
  "/stock/warehouses": [{ id: "w1", name: "Main branch" }], "/accounting/settings": { fiscal_year_start: 1, start_date: null, opening_entry: null, first_entry_date: null, year_end_closings: [] },
  "/accounting/accounts": [{ ...group, parent_id: null, is_group: true, role: null, active: true, money_kind: null, children: [account] }],
  "/financial-categories": [{ id: "c1", name: "Rent", type: "expense", account_id: "a1" }, { id: "c2", name: "Tips", type: "income", account_id: null }],
  "/accounting/entries": { items: [entry, { ...entry, id: "e2", number: "JV-2", source_type: "opening", reversed: true }, { ...entry, id: "e3", event: "reverse" }], total: 90, page: 1, page_size: 25 },
  "/accounting/entries/e1": { ...entry, reversed_by_entry: null, reverses_entry: { id: "e0", number: "JV-0", date: "2026-12-01" }, created_by_name: "Ahmed", source_ref: "Rent", lines: [{ ...row, id: "l1" }, { ...row, id: "l2", debit: 0, credit: 10, party_type: null, party_name: null }] },
  "/accounting/drafts": { items: [{ id: "d1", date: "2026-12-20", memo: "Rent", status: "draft", lines: 2, line_count: 2, total_debit: 10, total_credit: 5, balanced: false, updated_at: "2026-12-20T10:00:00Z", created_at: "2026-12-20T10:00:00Z" }], total: 1, page: 1, page_size: 200 },
  "/accounting/trial-balance": { from: null, to: null, accounts: [{ ...account, opening: 0, closing: 10, ...sums }], totals: sums, balanced: false },
  "/accounting/income-statement": { revenue: section, sales_returns: section, net_sales: 0, cogs: section, gross_profit: 0, operating_expenses: section, operating_profit: 0,
    other_income: section, other_expenses: section, net_profit: -100 },
  "/accounting/balance-sheet": { as_of: "2026-12-28", fiscal_year_start: "2026-01-01", assets: { accounts: [{ ...account, amount: 100 }], total: 100 }, liabilities: { accounts: [], total: 0 },
    equity: { accounts: [], accounts_total: 0, prior_years_profit: 5, current_year_profit: 95, profit_to_date: 100, total: 100 }, total_liabilities_and_equity: 100, difference: 0, balanced: true },
  "/accounting/general-ledger/a1": { ...lines, account: { ...ref, is_group: false }, normal_side: "debit" },
  "/accounting/parties": [{ id: "c1", name: "Nasr" }],
  "/accounting/party-statement/customer/c1": { ...lines, party: { id: "c1", name: "Nasr", type: "customer" }, operational_balance: 10 },
  "/accounting/reconciliation": { ok: false, checked_at: "2026-12-28T10:00:00Z", items: [{ key: "customers", label: "العملاء", label_en: "Customers", ledger: 10, operational: 12, difference: -2, ok: false },
    { key: "inventory", label: "المخزون", label_en: "Inventory", ledger: 60, operational: 60, difference: 0, ok: true, below_zero: 2 }],
    differences: [{ key: "customers", label: "العملاء", label_en: "Customers", ledger: 10, operational: 12, difference: -2, ok: false }], parties: [{ party_type: "customer", party_id: "c1", name: "Nasr", ledger: 10, operational: 12, difference: -2 }] },
  "/accounting/vat-report": { from: "2026-12-01", to: "2026-12-31", vat_registered: false, tax_number: "123", output: { sales: 14, returns: 0, other: 0, total: 14 }, input: { purchases: 0, returns: 0, expenses: 0, other: 0, total: 0 },
    net_payable: 14, by_month: ["2026-11", "2026-12"].map((m) => ({ month: m, output: 14, input: 0, net: 14 })), by_code: { sales: code, sale_returns: [], purchases: code, purchase_returns: [], expenses: { taxable: 1, tax: 0, documents: 1 } } },
  "/accounting/periods": { current_month: "2026-12", fiscal_year_start: 1, months: [month("2026-12", { status: "open", current: true }), month("2026-11", { status: "open", can_close: true, closed_at: null, reopened_at: "2026-12-02T10:00:00Z", reopen_reason: "A late bill" }), month("2026-10", { can_reopen: true })],
    years: [{ year: 2026, from: "2026-01-01", to: "2026-12-31", over: false, open_months: ["2026-12"], closing_entry: null }, { year: 2025, from: "2025-01-01", to: "2025-12-31", over: true, open_months: [], closing_entry: null },
      { year: 2024, from: "2024-01-01", to: "2024-12-31", over: true, open_months: [], closing_entry: { id: "e9", number: "JV-9", date: "2024-12-31" } }] },
  "/accounting/opening/preview": { date: "2026-12-28", lines: [{ section: "customers", label: "أرصدة العملاء", label_en: "Customer balances", account: { ...ref }, operational: 10, ledger: 0, debit: 10, credit: 0 },
    { section: "employees", label: "سلف الموظف — Rania", label_en: "Employee's advances — Rania", account: { ...ref }, operational: 5, ledger: 0, debit: 5, credit: 0 },
    { section: "salaries", label: "مرتب لسه ماتصرفش — Rania", label_en: "Salary not paid yet — Rania", account: { ...ref }, operational: 7, ledger: 0, debit: 0, credit: 7 },
    { section: "equity", label: "رصيد أول المدة", label_en: "Opening balance", account: null, operational: 0, ledger: 0, debit: 0, credit: 8 }], total_debit: 15, total_credit: 15, balanced: true,
    sections: { customers: { count: 1, debit: 10, credit: 0 }, employees: { count: 1, debit: 5, credit: 0 }, salaries: { count: 1, debit: 0, credit: 7 } }, skipped_no_cost: [{ product_id: "p", name: "Cable", code: "C1", qty: 2 }],
    notes: [], can_post: true, blockers: [], opening_entry: null, settings: {},
    taken_out: { count: 3, total: 90, rows: [{ shift_id: "s1", branch: "Main", closed_at: "2026-12-27T20:00:00Z", who: "Rania", received: true, amount: 70 },
      { shift_id: "s2", branch: "Main", closed_at: "2026-12-26T20:00:00Z", who: "Ahmed", received: false, amount: 20 }] } },
};
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: { get: async (path: string) => API[path] ?? {} } }));
vi.mock("@/stores/auth", () => ({ useAuth: Object.assign((pick: (s: unknown) => unknown) => pick(STATE), { getState: () => STATE }) }));
const STATE = { user: { id: "u1", is_manager: true }, tenant: null, can: () => true };

configure({ asyncUtilTimeout: 10_000 });
vi.setConfig({ testTimeout: 30_000 });
const show = (page: ReactElement, path = "/accounting") => renderWithQuery(<MemoryRouter initialEntries={[path]}><ToastProvider>{page}</ToastProvider></MemoryRouter>);

/** Nor any it marks as the shop's own data: there is none here. */
const noArabic = () => { expect(arabicShown()).toEqual([]); expect(document.body.textContent).not.toMatch(/[\u0600-\u06FF]/); };

describe("the accounting screens in English", () => {
  beforeEach(() => useI18nStore.getState().setLocale("en"));
  afterEach(() => { cleanup(); useI18nStore.getState().setLocale("ar"); });

  it.each([
    ["the journal", <JournalPage />, "Reversal — Manual journal entry"], ["the chart", <AccountsPage />, "Current assets"], ["the periods", <PeriodsPage />, "Fiscal year 2025"], ["the opening entry", <OpeningPage />, "The books start on *"],
  ] as [string, ReactElement, string][])("%s", async (_, page, text) => {
    show(page);
    await screen.findAllByText(text);
    noArabic();
  });

  it.each([
    ["trial", "Cash"], ["income", "Operating profit"], ["balance", "Total liabilities and equity"], ["reconciliation", "1 item differs"], ["vat", "December 2026"],
  ])("the %s report", async (tab, text) => {
    show(<ReportsPage />, `/accounting/reports?tab=${tab}`);
    await screen.findAllByText(text);
    expect(screen.queryAllByText("2 products are below zero until they are counted")).toHaveLength(tab === "reconciliation" ? 1 : 0);
    noArabic();
  });

  it("an account's ledger, then the entry behind a line", async () => {
    show(<ReportsPage />, "/accounting/reports?tab=ledger&account=a1");
    const pick = await screen.findByLabelText<HTMLSelectElement>("Account (a group account covers what is under it)");
    await screen.findByRole("option", { name: /1101 — Cash/ });
    fireEvent.change(pick, { target: { value: "a1" } });
    await screen.findByText("Total for these dates (300 lines) — closing balance");
    expect(screen.getByText("Reversal — Sales invoice")).toBeTruthy();
    noArabic();
    fireEvent.click(screen.getByRole("button", { name: /JV-1/ }));
    await screen.findByText("Entry JV-1");
    fireEvent.click(await screen.findByRole("button", { name: /Reverse the entry/ }));
    await screen.findByRole("button", { name: "Reverse it" });
    noArabic();
  });

  it("what the opening entry asks about, and what it doesn't count", async () => {
    show(<OpeningPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Preview the entry" }));
    await screen.findByText("90.00 EGP was taken out of the drawers when shifts closed. Where is it now?");
    expect(screen.getByText(/If the owner took it or it was spent, leave it as it is/)).toBeTruthy();
    expect(screen.getByText("Received by Rania")).toBeTruthy();
    expect(screen.getByText("Shift closed by Ahmed")).toBeTruthy();
    expect(screen.getByText(/^The last 2 closings\. The others are older\. Closings stay on this list/)).toBeTruthy();
    expect(screen.getByText("Cash on delivery the courier still has")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Enter them with a manual journal entry" }).getAttribute("href")).toMatch(/\/accounting\/journal$/);
    noArabic();
  });

  it("the journal's rows on a phone: the amount, what was reversed, and a draft that doesn't balance", async () => {
    const width = vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(358);
    try {
      show(<JournalPage />);
      const rows = async (list: string) => within(await screen.findByRole("list", { name: list })).getAllByRole("listitem");
      const [first, reversed] = await rows("Posted entries");
      expect(first.textContent).toMatch(/Rent.*100\.00.*JV-1.*20 Dec 2026.*Manual journal entry$/);
      expect(reversed.textContent).toMatch(/JV-2.*Reversed$/);
      fireEvent.click(screen.getByRole("tab", { name: "Drafts" }));
      const [draft] = await rows("Drafts");
      expect(draft.textContent).toContain("Not balanced");
      within(draft).getByRole("button", { name: "Actions" });
      noArabic();
    } finally { width.mockRestore(); }
  });

  it("the opening entry's lines on a phone, and whether the books match", async () => {
    const width = vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(358);
    try {
      show(<OpeningPage />);
      fireEvent.click(await screen.findByRole("button", { name: "Preview the entry" }));
      const row = (await screen.findByText("Employee's advances — Rania")).closest("li")!;
      expect(row.textContent).toMatch(/5\.00 Debit1101 Cash$/);
      expect(screen.getByText("Salary not paid yet — Rania").closest("li")!.textContent).toContain("7.00 Credit");
      expect(screen.getByText("Total debit").closest("div")!.textContent).toContain("15.00");
      expect(screen.queryByRole("table")).toBeNull();
      noArabic();
      cleanup();
      show(<ReportsPage />, "/accounting/reports?tab=reconciliation");
      const rows = within(await screen.findByRole("list", { name: "Reconciliation" })).getAllByRole("listitem").map((r) => r.textContent);
      expect(rows[0]).toMatch(/^CustomersDiffersBooks 10\.00.*12\.00.*Difference \u2066-2\.00\u2069$/);
      expect(rows[1]).toMatch(/^InventoryMatches.*2 products are below zero until they are counted$/);
      noArabic();
    } finally { width.mockRestore(); }
  });

  it("the entry form, and what is wrong with a line", async () => {
    show(<JournalPage />);
    fireEvent.click((await screen.findAllByRole("button", { name: /New journal entry/ }))[0]);
    await screen.findByText("Entry date *");
    noArabic();
    const accounts = new Map([["g1", { ...group, is_group: true, active: true }], ["r1", { ...ref, id: "r1", code: "12", name: "العملاء", name_en: "Receivables", role: "receivables", active: true }]]) as unknown as Map<string, AccountInfo>;
    const typed = (more: object) => ({ account_id: "", debit: "5", credit: "", party_type: null, party_id: null, warehouse_id: null, ...more }) as unknown as LineForm;
    const issues = lineIssues([typed({ account_id: "g1" }), typed({}), typed({ account_id: "x" }), typed({ account_id: "g1", debit: "abc" }), typed({ account_id: "g1", credit: "5" })], accounts, "en");
    expect(issues).toContain("Line 1 (11 Current assets): a group account can't be posted to; choose one of its sub-accounts");
    expect(issues).toContain("Line 4: Write it in digits, for example 33.50.");
    expect(issues.join("\n")).not.toMatch(/[\u0600-\u06FF]/);
  });

  it("a draft of a branch the user doesn't work in", async () => {
    const branches = API["/stock/warehouses"];
    API["/stock/warehouses"] = [{ id: "w1", name: "Main branch", seen: true, mine: false }];
    show(<DraftForm open draft={{ id: "d1", date: "2026-12-20", memo: "Rent", warehouse_id: "w1", lines: [] } as unknown as Draft} onClose={() => {}} />);
    await screen.findByText(/^This entry belongs to .Main branch., and you aren't added to it/);
    noArabic();
    API["/stock/warehouses"] = branches;
  });

  it("names every document an entry comes from, and prints from left to right", () => {
    for (const source of Object.keys(SOURCE_LABEL)) expect(sourceLabel(source, "reverse", "en")).not.toMatch(/[\u0600-\u06FF]/);
    expect(sourceLabel("sale")).toBe("فاتورة بيع");
    expect([monthLabel("2026-03", "en"), monthLabel("2026-03")]).toEqual(["March 2026", "مارس 2026"]);
    expect(printHtml("Journal", "", ["Date"], [["2026-03-01"]], "en")).toContain('<html lang="en" dir="ltr">');
  });
});
