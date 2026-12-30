// @vitest-environment jsdom
// Suppliers, orders and suggestions on a phone: a row says what it is read for, opens as one button, and in
// English writes nothing of its own in Arabic (the records here have English names).
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, configure, fireEvent, render, screen, within } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import { useI18nStore } from "@/i18n";
import { arabicShown } from "@app/testing/arabicShown";
import PurchasesPage from "../PurchasesPage";
import SuggestionsPage from "../screens/SuggestionsPage";
import SuppliersPage from "../screens/SuppliersPage";

const supplier = (id: string, name: string, balance: string, more = {}) => ({ id, name, phone: "01000000032", balance, is_active: true, type: "supplier", ...more });
const SUPPLIERS = [supplier("1", "Nile Cables", "48250.75"), supplier("2", "Delta Lamps", "0"), supplier("3", "Sinai Tools", "-350")];
const LEDGER = { items: [{ id: "l", type: "credit", amount: "50", balance: "10", date: "2026-12-28T10:00:00Z", notes: null, reference_doc: "PO-1", safe_name: null, wallet_name: null }], total: 1, page: 1, pages: 1 };
const ORDERS = { items: [{ id: "o1", po_number: "PO-000001", status: "partial", supplier_name: "Nile Cables", warehouse_name: "Maadi", total: "12500", tax_amount: null, created_at: "2026-12-28T10:00:00Z" }], total: 1, page: 1, pages: 1 };
const SUGGESTIONS = [{ id: "p1", name: "Lamp", sku: "A1", cost_price: "40000", reorder_point: "5", reorder_qty: "10", total_stock: "-2", unit: "pc" }];

const state = vi.hoisted(() => ({ can: true }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: { get: async (path: string) => {
  if (path === "/suppliers") return SUPPLIERS;
  if (path === "/suppliers/summary") return { total: 3, due_count: 1, settled_count: 1, owes_us_count: 1, owes_us: "350", total_payables: "48250.75", inactive_with_balance: 0, inactive_balance: "0" };
  if (/\/suppliers\/.*\/(ledger|statement|transactions)/.test(path)) return LEDGER;
  if (path === "/purchases/suggestions") return SUGGESTIONS;
  if (path === "/purchases") return ORDERS;
  return [];
} } }));
vi.mock("@/stores/auth", () => ({ useAuth: (pick = (s: unknown) => s) => pick({ can: () => state.can, user: { is_manager: true } }) }));

configure({ asyncUtilTimeout: 10_000 });
vi.setConfig({ testTimeout: 30_000 });

const show = (page: ReactElement) => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <ToastProvider><MemoryRouter>{page}</MemoryRouter></ToastProvider>
  </QueryClientProvider>,
);
const row = async (name: string) => (await screen.findByText(name)).closest("li") as HTMLElement;

describe("on a phone, in English", () => {
  beforeEach(() => { useI18nStore.getState().setLocale("en"); vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(358); });
  afterEach(() => { cleanup(); vi.restoreAllMocks(); state.can = true; useI18nStore.getState().setLocale("ar"); });

  it("a supplier's row has the balance, and paying only where money is owed", async () => {
    show(<SuppliersPage />);
    const owed = await row("Nile Cables");
    expect(owed.textContent).toContain("48,250.75");
    expect(within(owed).getByRole("button", { name: "Pay Nile Cables" })).toBeTruthy();
    expect(within(owed).getByText("Nile Cables").parentElement!.className).toContain("line-clamp-3"); // a name is never cut
    const settled = await row("Delta Lamps");
    expect(settled.textContent).toContain("Settled");
    expect(within(settled).getAllByRole("button")).toHaveLength(1);
    const ours = await row("Sinai Tools");
    expect(ours.textContent).toContain("350.00");
    expect(ours.textContent).toContain("They owe us");
    expect(ours.textContent).not.toContain("Settled");
    expect(document.body.textContent).toContain("Suppliers owe us");
    expect(arabicShown()).toEqual([]);
  });

  it("the row opens the statement, where the rest is", async () => {
    show(<SuppliersPage />);
    fireEvent.click(within(await row("Nile Cables")).getByRole("button", { name: /Statement/ }));
    const dialog = await screen.findByRole("dialog");
    await within(dialog).findByText("PO-1");
    fireEvent.click(within(dialog).getByRole("button", { name: "Actions for Nile Cables" }));
    expect(await screen.findByRole("menuitem", { name: "Edit" })).toBeTruthy();
    expect(screen.getByRole("menuitem", { name: "Stop" })).toBeTruthy();
  });

  it("offers no paying to who may not", async () => {
    state.can = false;
    show(<SuppliersPage />);
    expect(within(await row("Nile Cables")).getAllByRole("button")).toHaveLength(1);
  });

  it("an order's row has its supplier, number, total and state", async () => {
    show(<PurchasesPage />);
    const order = await row("Nile Cables");
    for (const text of ["PO-000001", "12,500.00", "Partly received"]) expect(order.textContent).toContain(text);
    expect(arabicShown()).toEqual([]);
  });

  it("a suggestion is chosen by its row, and ordering says what is missing", async () => {
    show(<SuggestionsPage />);
    const lamp = within(await row("Lamp")).getByRole("button");
    fireEvent.click(screen.getByRole("button", { name: "Order the selected" }));
    expect(await screen.findByText("Choose at least one product first")).toBeTruthy();
    fireEvent.click(lamp);
    expect(lamp.getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByRole("button", { name: "Order the selected (1)" })).toBeTruthy();
    expect((await row("Lamp")).textContent).toContain("Short by 2");
    expect(arabicShown()).toEqual([]);
  });
});
