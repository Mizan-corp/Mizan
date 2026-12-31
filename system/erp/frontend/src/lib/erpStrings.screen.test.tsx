// @vitest-environment jsdom
// Opening the products first doesn't change what a supplier's page says: its «الرصيد» is money owed ("Balance"), theirs is what
// is in stock ("Stock"). The words themselves are held to one English by erpStrings.test.ts.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { configure, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import { useI18nStore } from "@/i18n";
import "@app/activities/general/modules/inventory/inventoryStrings";
import SuppliersPage from "@app/activities/general/modules/purchases/screens/SuppliersPage";

vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: { get: async (path: string) =>
  path === "/suppliers/summary" ? { total: 1, due_count: 1, total_payables: "500", settled_count: 0, owes_us_count: 0, owes_us: "0", inactive_with_balance: 0, inactive_balance: "0" }
    : path === "/suppliers" ? { items: [{ id: "1", name: "Nasr Trading", phone: "01000000031", balance: "500", is_active: true }] } : [] } }));
vi.mock("@/stores/auth", () => ({ useAuth: (pick: (s: unknown) => unknown = (s) => s) => pick({ can: () => true, user: { is_manager: true } }) }));

configure({ asyncUtilTimeout: 10_000 });
afterEach(() => useI18nStore.setState({ locale: "ar" }));

it("a supplier's balance is called that after the products were open", async () => {
  useI18nStore.setState({ locale: "en" });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><ToastProvider><MemoryRouter><SuppliersPage /></MemoryRouter></ToastProvider></QueryClientProvider>);
  await screen.findAllByText("Nasr Trading");
  const heads = screen.getAllByRole("columnheader").map((th) => th.textContent);
  expect(heads).toContain("Balance");
  expect(heads).not.toContain("Stock");
}, 30_000);
