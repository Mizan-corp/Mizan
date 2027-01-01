// @vitest-environment jsdom
// The finance page in English writes nothing of its own in Arabic: every tab and the dialogs. The names here
// are English, so any Arabic left is the screen's.
import { cleanup, configure, fireEvent, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import { useI18nStore } from "@/i18n";
import { arabicShown } from "@app/testing/arabicShown";
import { renderWithQuery } from "@app/testing/renderWithQuery";
import FinancePage from "../FinancePage";

const expense = (id: string, status: string, more = {}) => ({
  id, status, description: `Bill ${id}`, amount: "300.00", tax_amount: "36.84", date: "2026-12-20", is_recurring: true, recurring_interval: "monthly",
  recurring_end_date: null, recurred_from: null, payment_method: "cash", safe_id: "s1", wallet_id: null, category_id: "c1", vendor_id: "v1", warehouse_id: "w1",
  notes: "Paid late", category_name: "Rent", vendor_name: "The landlord", warehouse_name: "Main branch", ...more });
const month = (name: string, more = {}) => ({ month: name, status: "closed", current: false, can_close: false, can_reopen: false, closed_at: "2026-12-01T10:00:00Z",
  closed_by_name: "Ahmed", reopened_at: null, reopened_by_name: null, reopen_reason: null, ...more });
const API: Record<string, unknown> = {
  "/safes": [{ id: "s1", name: "Main safe", balance: "5000.00", is_active: true, safe_type: "permanent", location: "Office" }, { id: "s2", name: "CIB", balance: "0", is_active: false, safe_type: "bank" },
    { id: "p1", name: "Ahmed Samir", balance: "350.00", is_active: true, safe_type: "person" }],
  "/wallets": [{ id: "wa", name: "Shop wallet", type: "vodafone_cash", phone: "01000000000", balance: "75.00", is_active: true }],
  "/safes/s1/history": ["deposit", "withdrawal", "withdraw", "expense", "expense_reversal", "wallet_transfer", "safe_transfer", "adjustment", "customer_payment", "sale", "refund"]
    .map((tx_type, i) => ({ id: String(i), tx_type, amount: "10.00", note: "A note", user_name: "Ahmed", created_at: "2026-12-20T10:00:00Z", direction: "in" })),
  "/financial-categories": [{ id: "c1", name: "Rent", type: "expense", color: "#B86B76", is_active: true }, { id: "c2", name: "Tips", type: "income", color: null, is_active: false }],
  "/expense-vendors": [{ id: "v1", name: "The landlord", phone: "010", address: "Cairo", tax_id: "123456789", notes: null, is_active: true, expense_count: 1 }],
  "/stock/warehouses": [{ id: "w1", name: "Main branch" }],
  "/expenses": { data: [expense("1", "draft"), expense("2", "approved"), expense("3", "rejected"), expense("4", "cancelled")], total: 60, page: 1, page_size: 25, within_balance: true },
  "/periods": [month("2026-12", { status: "open", current: true, closed_at: null }), month("2026-11", { status: "open", can_close: true, closed_at: null, reopened_at: "2026-12-02T10:00:00Z", reopen_reason: "A late bill" }),
    month("2026-10", { can_reopen: true })],
  "/settings/vat": { vat_registered: true, prices_include_vat: true, tax_number: "", tax_number_display: "", codes: [], default_code: "standard" },
  "/settings/company": { currency: null },
};
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: { get: async (path: string) => API[path] ?? {} } }));
vi.mock("@/stores/auth", () => ({ useAuth: Object.assign((pick: (s: unknown) => unknown) => pick(STATE), { getState: () => STATE }) }));
const STATE = { user: { id: "u1", is_manager: true }, tenant: null, can: (..._right: string[]) => true };

configure({ asyncUtilTimeout: 10_000 });
vi.setConfig({ testTimeout: 30_000 });

const open = async (tab: string, text: string | RegExp) => {
  renderWithQuery(<MemoryRouter><ToastProvider><FinancePage /></ToastProvider></MemoryRouter>);
  fireEvent.click(await screen.findByRole("button", { name: tab }));
  await screen.findAllByText(text);
  noArabic();
};

/** Nor any it marks as the shop's own data: there is none here. */
const noArabic = () => { expect(arabicShown()).toEqual([]); expect(document.body.textContent).not.toMatch(/[\u0600-\u06FF]/); };

describe("the finance page in English", () => {
  beforeEach(() => useI18nStore.getState().setLocale("en"));
  afterEach(() => { cleanup(); useI18nStore.getState().setLocale("ar"); });

  it.each([
    ["Cash movements", "Total in"], ["Safes and wallets", "Vodafone Cash"], ["Expenses", "Draft, waiting for approval"],
    ["Categories and payees", /^Tax no\. 123456789/], ["Closing the months", /^Reopened .* — A late bill$/],
  ])("%s", open);

  it("an accountant adds a category, and is shown no way to change one", async () => {
    STATE.can = (...right) => right[0] !== "admin";
    try {
      await open("Categories and payees", /Only the general manager changes or deletes one\.$/);
      await Promise.all([screen.findByText("Rent"), screen.findByText("The landlord")]);
      const named = screen.getAllByRole("button").map((b) => b.getAttribute("aria-label") ?? b.textContent!.trim());
      expect(named).toContain("Category");
      expect(named.filter((n) => /Rent|Tips/.test(n))).toEqual([]);
      expect(named.filter((n) => /The landlord/.test(n))).toHaveLength(2); // the payees as they were
      expect(screen.getByText("Rent").closest("table")!.querySelectorAll("th")).toHaveLength(3);
    } finally { STATE.can = () => true; }
    cleanup();
    await open("Categories and payees", /never deleted/);
    expect(await screen.findAllByRole("button", { name: /Rent/ })).toHaveLength(2);
  });

  it("counts what it shows, each number with its word", async () => {
    await open("Expenses", "Bill 1");
    for (const text of ["Safes + wallets + people", "2 safes", "1 wallet", "60 expenses", "Page 1 of 3"]) expect(screen.getByText(text)).toBeTruthy();
    expect(screen.getAllByText("Tax included: 36.84 EGP")).toHaveLength(4);
  });

  it.each([
    ["Safes and wallets", "Main safe", "Deposit", 0, /doesn't count in the profit/], ["Safes and wallets", "Main safe", "Withdraw", 0, /doesn't lower the profit/],
    ["Safes and wallets", "Main safe", "Move to a safe", 0, "Receiving safe *"], ["Safes and wallets", "Main safe", "History of Main safe", 0, "Collection"],
    ["Safes and wallets", "Ahmed Samir", "Put in a safe", 0, "Balance 350.00 EGP. Moving it isn't an expense and doesn't lower the profit."],
    ["Safes and wallets", "Ahmed Samir", "Owner took it", 0, /^What the owner takes isn't an expense and doesn't lower the profit/],
    ["Safes and wallets", "Main safe", "Edit Main safe", 0, "Place or account number"], ["Safes and wallets", "Main safe", "Stop Main safe", 0, /only be stopped with a zero balance/],
    ["Safes and wallets", "Main safe", "Set the balance of Shop wallet to zero", 0, /The difference \(75\.00 EGP\)/],
    ["Safes and wallets", "Main safe", "Wallet", 0, "Wallet number"], ["Expenses", "Bill 1", "Record a new expense", 0, "Note *"], ["Expenses", "Bill 1", "Approve", 0, "Approve and pay"],
    ["Expenses", "Bill 1", "Reject", 0, "Reason for rejecting"], ["Expenses", "Bill 1", "Cancel", 0, "Reason for cancelling"], ["Expenses", "Bill 1", "Edit Bill 2", 0, /^Approved and paid: the amount/],
    ["Expenses", "Bill 1", "Delete Bill 1", 0, /deleted for good/], ["Categories and payees", "Rent", "Category", 0, "Colour in the reports"],
    ["Categories and payees", "Rent", "Payee", 0, "New payee"], ["Categories and payees", "Rent", "Stop The landlord", 0, /isn't offered on a new expense/],
    ["Closing the months", "2026-10", "Close the month", 0, /nothing can be recorded in November 2026 or before it/], ["Closing the months", "2026-10", "Reopen", 0, "Reason for reopening *"],
  ])("%s, %s: %s", async (tab, row, action, nth, text) => {
    await open(tab, row);
    fireEvent.click(screen.getAllByRole("button", { name: action })[nth]);
    await screen.findByText(text);
    noArabic();
  });

  it("what a correction owes a cashier who left", async () => {
    const expenses = API["/expenses"], his = { correction_id: "r1", owed_to: "Mohamed Ali", owed_for: "Ahmed Samir", is_recurring: false };
    API["/expenses"] = { data: [expense("1", "draft", his), expense("2", "approved", his)], total: 2, page: 1, page_size: 25 };
    await open("Expenses", "Bill 1");
    for (const action of ["Approve", "Reject", "Cancel", "Edit Bill 1", "Delete Bill 1"]) {
      fireEvent.click(screen.getByRole("button", { name: action }));
      expect((await screen.findByRole("dialog")).textContent).toContain("This is owed to Mohamed Ali, from the correction of Ahmed Samir's payment");
      noArabic();
      fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
      await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    }
    API["/expenses"] = expenses;
  });

  it("an expense of a branch the user doesn't work in", async () => {
    const branches = API["/stock/warehouses"];
    API["/stock/warehouses"] = [{ id: "w1", name: "Main branch", seen: true, mine: false }];
    await open("Expenses", "Bill 1");
    for (const action of ["Approve", "Delete Bill 1"]) {
      fireEvent.click(screen.getAllByRole("button", { name: action })[0]);
      expect((await screen.findAllByText(/^This expense belongs to .Main branch., and you aren't added to it/)).length).toBeGreaterThan(0);
      noArabic();
    }
    API["/stock/warehouses"] = branches;
  });
});
