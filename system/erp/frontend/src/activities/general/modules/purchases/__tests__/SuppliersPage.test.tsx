// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const calls = vi.hoisted(() => ({ get: vi.fn(), can: vi.fn((_: string) => true) }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api: { get: calls.get } }));
vi.mock("@/stores/auth", async (original) => {
  const real = await original<typeof import("@/stores/auth")>();
  const state = { ...real.useAuth.getState(), can: calls.can };
  return { ...real, useAuth: Object.assign((sel?: (s: typeof state) => unknown) => (sel ? sel(state) : state), { getState: () => state }) };
});

import { useI18nStore } from "@/i18n";
import SuppliersPage from "../screens/SuppliersPage";

const row = (id: string, name: string, type: string) => ({ id, name, type, phone: null, balance: "120.00", is_active: true });
const show = () => {
  calls.get.mockImplementation(async (path: string) => (path === "/suppliers"
    ? { items: [row("s1", "شركة الأمل", "supplier"), row("d1", "د. سامي فؤاد", "person")] }
    : path === "/suppliers/summary" ? { total: 2, due_count: 2, total_payables: "240", settled_count: 0, inactive_with_balance: 0, inactive_balance: "0" }
    : path === "/suppliers/d1/ledger" ? { items: [{ id: "l1", type: "credit", amount: "75.00", balance: "120.00", date: "2026-12-30T10:00:00Z", notes: "رجوع نصيبه من كشف اتلغى", reference_doc: null, safe_name: null, wallet_name: null }], total: 1, pages: 1 } : []));
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><SuppliersPage /></MemoryRouter></QueryClientProvider>);
};
const asked = () => calls.get.mock.calls.filter(([p]) => String(p).startsWith("/suppliers")).map(([, params]) => params.people);

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  calls.can.mockImplementation(() => true);
});

it("shows whoever pays the people a module owes, to be paid and not edited", async () => {
  show();
  const him = (await screen.findByText("د. سامي فؤاد")).closest("tr")!;
  expect(asked()).toEqual(["true", "true"]);
  within(him).getByText("شخص له مستحقات");
  within(him).getByRole("button", { name: "سداد" });
  within(him).getByRole("button", { name: "كشف حساب" });
  expect(within(him).queryByRole("button", { name: /إجراءات/ })).toBeNull();
  within(screen.getByText("شركة الأمل").closest("tr")!).getByRole("button", { name: "إجراءات شركة الأمل" });
});

it("doesn't ask for them for whoever only buys", async () => {
  calls.can.mockImplementation((p: string) => p === "purchases");
  show();
  await screen.findByText("شركة الأمل");
  expect(asked()).toEqual([undefined, undefined]);
});

it.each([["ar", "كشف حساب", "اتسدد أو رجع (−)"], ["en", "Statement", "Paid or taken back (−)"]] as const)("doesn't say that what was taken back was paid (%s)", async (locale, statement, heading) => {
  await useI18nStore.getState().setLocale(locale);
  show();
  fireEvent.click(within((await screen.findByText("د. سامي فؤاد")).closest("tr")!).getByRole("button", { name: statement }));
  const at = (await screen.findByRole("columnheader", { name: heading })) as HTMLTableCellElement;
  expect(screen.getByText("رجوع نصيبه من كشف اتلغى").closest("tr")!.cells[at.cellIndex].textContent).toContain("75.00");
  await useI18nStore.getState().setLocale("ar");
});
