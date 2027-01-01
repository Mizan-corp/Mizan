// @vitest-environment jsdom
// The shop turned the till off: nothing is sold, and what is owed isn't hidden. Saved sales are still shown, an open
// shift is still counted and closed.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const here = vi.hoisted(() => ({ mine: [] as unknown[], may: ["pos", "shifts"] }));
const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), del: vi.fn() }));
vi.mock("@/lib/api", () => ({ api, ApiError: class extends Error {}, isUnreachable: () => false, openPrintDoc: vi.fn(), signOutSession: vi.fn() }));
vi.mock("@/stores/auth", () => {
  const state = () => ({ user: { id: "u1", full_name: "سارة" }, tenant: null, can: (p: string) => p.split("|").some((x) => here.may.includes(x)) });
  return { useAuth: Object.assign((sel?: (s: ReturnType<typeof state>) => unknown) => (sel ? sel(state()) : state()), { getState: state }) };
});
vi.mock("@app/lib/access", async (real) => ({ ...(await real<object>()), useAccess: () => ({ trial: false, ends_at: null, pays: true, ended: null }) }));
vi.mock("@app/lib/saleSync", async (real) => ({
  ...(await real<object>()),
  useSaleQueue: () => ({ sending: false, mine: here.mine, waiting: here.mine, failed: [], others: [], otherwise: [], unfinished: [] }),
}));

import { ShiftsOff, TillOff } from "../components/TillOff";
import { ToastProvider } from "@/components/ui";
import { useModulesStore } from "@app/stores/modules";

const OFF = "الجزء ده مقفول";
const SAVED = { id: "1", status: "waiting", payload: { warehouse_id: "a", local_id: "l1" }, summary: { cash: "50", lines: [] } };
const shift = { id: "s1", cashier_id: "u1", warehouse_id: "a", status: "open", initial_amount: "100", started_at: "2026-12-28T08:00:00Z" };
const summary = { ...Object.fromEntries(["sales", "returns", "expenses", "deposits", "withdrawals", "revenue_delivery", "discounts"].map((k) => [`${k}_total`, "0"])),
  shift_id: "s1", initial_amount: "100", expected_balance: "350", payment_breakdown: [] };

function mount(Page: typeof TillOff, open: typeof shift | null) {
  api.get.mockImplementation(async (path: string) =>
    path === "/stock/warehouses" ? [{ id: "a", name: "الفرع", mine: true }] : path === "/shifts/current" ? open
      : path === "/shifts/s1/summary" ? summary : path === "/shifts" && open ? [open] : []);
  api.post.mockResolvedValue({ variance: 0 });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter><ToastProvider><Page /></ToastProvider></MemoryRouter></QueryClientProvider>);
}

beforeEach(() => useModulesStore.setState({ activeModules: ["core", "inventory"], isLoaded: true }));
afterEach(() => { cleanup(); vi.clearAllMocks(); here.mine = []; here.may = ["pos", "shifts"]; });

describe("the till while its module is off", () => {
  it("only says so when nothing is left to finish", async () => {
    mount(TillOff, null);
    expect(screen.getByRole("heading", { name: OFF })).toBeTruthy();
    await waitFor(() => expect(api.get).toHaveBeenCalledWith("/shifts", { open_only: "true", limit: 1 }));
    expect(screen.queryAllByRole("button")).toEqual([]);
  });

  it("still shows this device's unsent sales, and the way to close the shift", async () => {
    here.mine = [SAVED];
    mount(TillOff, shift);
    expect(screen.getByRole("status").textContent).toContain("لسه ما اتبعتتش (1)");
    expect((await screen.findByRole("link", { name: "اقفل الوردية" })).getAttribute("href")).toContain("/shifts");
    fireEvent.click(screen.getByRole("button", { name: "شوف الفواتير المحفوظة" }));
    expect(await screen.findByRole("dialog")).toBeTruthy();
  });
});

describe("the shifts while the till is off", () => {
  it("counts and closes the shift of whoever has only their own", async () => {
    here.may = ["shifts:own"];
    mount(TillOff, shift);
    expect(await screen.findByRole("link", { name: "اقفل الوردية" })).toBeTruthy();
    cleanup();
    mount(ShiftsOff, shift);
    fireEvent.click(await screen.findByRole("button", { name: "إغلاق الوردية" }));
    expect(await screen.findByRole("dialog")).toBeTruthy();
  });

  it("counts and closes the open one, and offers no selling", async () => {
    mount(ShiftsOff, shift);
    expect(await screen.findByRole("button", { name: "إغلاق الوردية" })).toBeTruthy();
    expect(screen.getByText(/نقطة البيع مقفولة. اقفل الوردية المفتوحة/)).toBeTruthy();
    expect(screen.queryByRole("link", { name: "ابدأ البيع" })).toBeNull();
    for (const name of ["توريد إلى خزنة", "تسليم العهدة"]) expect(screen.queryByRole("button", { name })).toBeNull();
  });

  it("opens one only for the sales saved here, and tells the server so", async () => {
    here.mine = [SAVED];
    mount(ShiftsOff, null);
    fireEvent.click(await screen.findByRole("button", { name: "فتح الوردية" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/shifts/open", { warehouse_id: "a", initial_amount: "0", for_saved_sales: true }));
  });

  it("is closed like any page when there is neither", async () => {
    mount(ShiftsOff, null);
    expect(await screen.findByRole("heading", { name: OFF })).toBeTruthy();
  });
});
