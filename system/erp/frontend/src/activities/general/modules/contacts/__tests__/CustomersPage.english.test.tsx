// @vitest-environment jsdom
// The customers screen in English writes nothing of its own in Arabic: the list, on a wide screen and on a
// phone, and every dialog it opens. The customers here have English names, so any Arabic left is the screen's.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, configure, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import { useI18nStore } from "@/i18n";
import { arabicShown } from "@app/testing/arabicShown";
import CustomersPage from "../screens/CustomersPage";

const customer = (id: string, name: string, balance: string, more = {}) =>
  ({ id, name, phone: "01000000031", address: null, balance, credit_limit: null, is_active: true, ...more });
const ALL = [customer("1", "Nasr Contracting", "48250.75", { credit_limit: "100" }), customer("2", "Hanaa", "0", { is_active: false }), customer("3", "Sayed", "-350.00")];
const SUMMARY = { total: 3, debtors: 1, total_due: "48250.75", over_limit: 1, inactive_with_balance: 2, inactive_balance: "90" };
const line = (type: string, more = {}) => ({ id: type, type, ref: "12", note: null, date: "2026-12-28T10:00:00Z", debit: 0, credit: 50, balance: 10, can_reverse: type === "payment", ...more });
const LEDGER = { items: ["invoice", "return", "payment", "payment_reversal", "opening", "adjustment"].map((t) => line(t)), total: 60, page: 1, pages: 2 };
const FORM = { record: "customer", label: "العميل", label_en: "Customer", custom: false, hidden: [], sections: [
  { id: "main", label: "البيانات", label_en: "Details", fields: [["name", "الاسم", "Name"], ["phone", "الهاتف", "Phone"], ["credit_limit", "الحد", "Credit limit"]]
    .map(([key, label, label_en]) => ({ key, label, label_en, builtin: true, locked: false })) }] };

const state = vi.hoisted(() => ({ customers: [] as unknown[] }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: { get: async (path: string) => {
  if (path === "/customers") return state.customers;
  if (path === "/customers/summary") return SUMMARY;
  if (path.endsWith("/ledger")) return LEDGER;
  if (path.startsWith("/settings/forms")) return FORM;
  if (path === "/safes") return [{ id: "s", name: "Main safe", safe_type: "cash" }, { id: "b", name: "CIB", safe_type: "bank" }];
  if (path === "/wallets") return [{ id: "w", name: "Vodafone" }];
  return [];
} } }));
vi.mock("@/stores/auth", () => ({ useAuth: (pick: (s: unknown) => unknown) => pick({ can: () => true, user: { is_manager: true } }) }));

// A busy machine draws the first screen in more than the usual second.
configure({ asyncUtilTimeout: 10_000 });
vi.setConfig({ testTimeout: 30_000 });

const show = () => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <ToastProvider><MemoryRouter><CustomersPage /></MemoryRouter></ToastProvider>
  </QueryClientProvider>,
);
const click = (name: string | RegExp, within_: HTMLElement = document.body) => fireEvent.click(within(within_).getAllByRole("button", { name })[0]);

describe("the customers screen in English", () => {
  beforeEach(() => { state.customers = ALL; useI18nStore.getState().setLocale("en"); });
  afterEach(() => { cleanup(); vi.restoreAllMocks(); useI18nStore.getState().setLocale("ar"); });

  it.each([["a wide screen", 0], ["a phone", 358]])("lists the customers on %s", async (_, width) => {
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(width);
    show();
    expect((await screen.findAllByText("Nasr Contracting")).length).toBeGreaterThan(0);
    expect(screen.getByRole("heading", { name: "Customers" })).toBeTruthy();
    expect(arabicShown()).toEqual([]);
  });

  it("says there are none", async () => {
    state.customers = [];
    show();
    await screen.findByText("No customers yet");
    expect(arabicShown()).toEqual([]);
  });

  it.each([
    ["a new customer", "New customer", /^Name/],
    ["a payment", "Collect payment", /Amount taken/],
    ["a statement", "Statement", null],
  ])("opens %s", async (_, button, label) => {
    show();
    await screen.findByText("Nasr Contracting");
    click(button);
    const dialog = await screen.findByRole("dialog");
    if (label) await within(dialog).findByLabelText(label);
    else await within(dialog).findByText("Balance from before Mizan");
    expect(arabicShown()).toEqual([]);
    if (label) return;
    click("Reverse", dialog);
    await screen.findByLabelText("Reason *");
    expect(arabicShown()).toEqual([]);
  });

  it.each([["Edit", /^Name/], ["Adjust balance", /The right balance/], ["Delete", null]])("opens %s from the row's menu", async (item, label) => {
    show();
    await screen.findByText("Nasr Contracting");
    click("Actions for Nasr Contracting");
    fireEvent.click(await screen.findByRole("menuitem", { name: item }));
    if (label) await screen.findByLabelText(label);
    else await screen.findByText(/can only be deleted/);
    expect(arabicShown()).toEqual([]);
  });
});
