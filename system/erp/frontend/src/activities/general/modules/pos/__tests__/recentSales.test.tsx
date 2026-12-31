// @vitest-environment jsdom
// The home's list of recent sales says what the sales screen says of the same document, in the screen's
// language: it printed the code, «confirmed», «returned», «cancelled» (the tester, 28 Dec 2026).
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { arabicShown } from "@app/testing/arabicShown";

const state = vi.hoisted(() => ({ get: vi.fn() }));
vi.mock("@/lib/api", async (importOriginal) => ({ ...(await importOriginal<typeof import("@/lib/api")>()), api: { get: state.get } }));
const on = vi.hoisted(() => ({ branches: [] as { id: string; name: string }[] }));
vi.mock("@app/lib/selling", () => ({ useSelling: () => undefined })); // what they may start is asked of the server too
vi.mock("@app/components/AppShell", () => ({ useBranch: () => ({ warehouses: on.branches, branchId: "w1", branchName: "x" }) }));

import { useI18nStore } from "@/i18n";
import { statusLabel } from "../../sales/lib";
import { RecentSales } from "../widgets";

const sale = (n: string, status: string, extra = {}) => ({ id: n, invoice_number: n, customer_name: null, total: "265.00", net_total: "265.00", returns_total: "0",
  is_credit: false, status, created_at: "2026-12-28T01:00:00Z", ...extra });
const SALES = [sale("INV-1", "confirmed"), sale("INV-2", "confirmed", { is_credit: true }), sale("INV-3", "confirmed", { returns_total: "265" }),
  sale("INV-4", "confirmed", { returns_total: "65" }), sale("RET-1", "returned"), sale("INV-5", "cancelled"), sale("QUO-1", "quotation"), sale("DRF-1", "draft")];
const EN = ["Paid", "Unpaid", "Fully returned", "Partly returned", "Return", "Cancelled", "Quotation", "Draft"];

function mount(locale: "ar" | "en") {
  useI18nStore.getState().setLocale(locale);
  state.get.mockResolvedValue({ items: SALES });
  return render(<MemoryRouter><QueryClientProvider client={new QueryClient()}><RecentSales /></QueryClientProvider></MemoryRouter>);
}
const row = async (n: string) => (await screen.findByText(n)).closest("tr")!.textContent!.replace(/[\u2066-\u2069]/g, "");
afterEach(() => { cleanup(); on.branches = []; localStorage.clear(); vi.clearAllMocks(); useI18nStore.getState().setLocale("ar"); });

describe("the home's recent sales", () => {
  it("say each status in the sales screen's Arabic words, and the time whole", async () => {
    mount("ar");
    for (const s of SALES) expect(await row(s.invoice_number)).toContain(statusLabel(s));
    expect(await row("INV-1")).toContain("28 ديسمبر 2026، 3:00 ص");
    // A return and a cancelled sale stay red, whatever their words.
    for (const n of ["RET-1", "INV-3", "INV-5"]) expect(screen.getByText(n).closest("tr")!.querySelector(".text-destructive-ink")).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/confirmed|returned|cancelled|quotation|draft/);
  });

  it("say what was paid or given back, not the price before the discount", async () => {
    useI18nStore.getState().setLocale("ar");
    state.get.mockResolvedValue({ items: [sale("RET-4", "returned", { total: "79.90", net_total: "73.50" })] });
    render(<MemoryRouter><QueryClientProvider client={new QueryClient()}><RecentSales /></QueryClientProvider></MemoryRouter>);
    expect(await row("RET-4")).toContain("73.50");
    expect(await row("RET-4")).not.toContain("79.90");
  });

  it("are rows on a phone, with the amount and the status in each", async () => {
    const width = vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(342);
    mount("en");
    for (const [i, s] of SALES.entries()) {
      const item = (await screen.findByText(s.invoice_number)).closest("li")!;
      expect(item.textContent).toContain("265.00");
      expect(item.textContent).toContain(EN[i]);
    }
    expect(screen.queryByRole("table")).toBeNull();
    expect(arabicShown()).toEqual([]);
    width.mockRestore();
  });

  it("say it in English on an English screen", async () => {
    mount("en");
    for (const [i, s] of SALES.entries()) expect(await row(s.invoice_number)).toContain(EN[i]);
    expect(await row("INV-1")).toContain("28 Dec 2026, 3:00 AM");
    expect(arabicShown()).toEqual([]);
  });
});

it("says each invoice's branch while it shows several, and asks for one branch's alone when one is chosen", async () => {
  on.branches = [{ id: "w1", name: "الدقي" }, { id: "w2", name: "المعادي" }];
  state.get.mockResolvedValue({ items: [sale("INV-1", "confirmed", { warehouse_id: "w2" })] });
  const show = () => render(<MemoryRouter><QueryClientProvider client={new QueryClient()}><RecentSales /></QueryClientProvider></MemoryRouter>);
  show();
  expect(await row("INV-1")).toContain("المعادي");
  expect(state.get).toHaveBeenLastCalledWith("/sales", { page: 1, page_size: 7, warehouse_id: undefined });
  cleanup();
  localStorage.setItem("mizan.branches", "one");
  localStorage.setItem("mizan.branch", "w2");
  show();
  expect(await row("INV-1")).not.toContain("المعادي");
  expect(state.get).toHaveBeenLastCalledWith("/sales", { page: 1, page_size: 7, warehouse_id: "w1" });
});
