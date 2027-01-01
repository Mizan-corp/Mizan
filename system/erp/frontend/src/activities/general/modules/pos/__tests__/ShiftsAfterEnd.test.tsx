// @vitest-environment jsdom
// The trial or the plan ended with a shift open: its drawer is still counted and closed, and nothing else is offered.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), del: vi.fn() }));
vi.mock("@/lib/api", () => ({ api, ApiError: class extends Error {}, isUnreachable: () => false, openPrintDoc: vi.fn(), signOutSession: vi.fn() }));
vi.mock("@/stores/auth", () => {
  const state = () => ({ user: { id: "u1", full_name: "سارة" }, tenant: null, can: (p: string) => ["pos", "shifts"].includes(p) });
  return { useAuth: Object.assign((sel?: (s: ReturnType<typeof state>) => unknown) => (sel ? sel(state()) : state()), { getState: state }) };
});
const now = vi.hoisted(() => ({ ended: "paid" as string | null, waiting: [] as unknown[], send: vi.fn() }));
vi.mock("@app/lib/access", async (real) => ({ ...(await real<object>()), useAccess: () => ({ trial: false, ends_at: null, pays: false, ended: now.ended }) }));
vi.mock("@app/lib/saleSync", async (real) => ({
  ...(await real<object>()), sendWaiting: now.send,
  useSaleQueue: () => ({ sending: false, mine: now.waiting, waiting: now.waiting, failed: [], others: [], otherwise: [], unfinished: [] }),
}));

import { SellingEnded } from "../components/SellingEnded";
import ShiftsPage from "../screens/ShiftsPage";
import { ToastProvider } from "@/components/ui";

const shift = { id: "s1", cashier_id: "u1", warehouse_id: "a", status: "open", initial_amount: "100", started_at: "2026-12-28T08:00:00Z" };
const summary = { ...Object.fromEntries(["sales", "returns", "expenses", "deposits", "withdrawals", "revenue_delivery", "discounts"].map((k) => [`${k}_total`, "0"])),
  shift_id: "s1", initial_amount: "100", expected_balance: "350", payment_breakdown: [] };

function mount(open: typeof shift | null) {
  api.get.mockImplementation(async (path: string) =>
    path === "/stock/warehouses" ? [{ id: "a", name: "الفرع", mine: true }] : path === "/shifts/current" ? open : path === "/shifts/s1/summary" ? summary : []);
  api.post.mockResolvedValue({ variance: 0 });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter><ToastProvider><ShiftsPage /></ToastProvider></MemoryRouter></QueryClientProvider>);
}
const button = (name: string) => screen.queryByRole("button", { name });

afterEach(() => { cleanup(); vi.clearAllMocks(); Object.assign(now, { ended: "paid", waiting: [] }); });

describe("the shifts screen after the plan's end", () => {
  it("closes the open shift, and offers nothing the server would refuse", async () => {
    // A sale that waits for the renewal can't be sent first: said, and it doesn't keep the drawer open.
    now.waiting = [{ id: "1", status: "waiting", needs_renewal: true, payload: { warehouse_id: "a" }, summary: { cash: "50", lines: [] } }];
    mount(shift);
    fireEvent.click(await screen.findByRole("button", { name: "إغلاق الوردية" }));
    for (const name of ["توريد إلى خزنة", "تسليم العهدة", "إضافة", "ابدأ البيع"]) expect(button(name)).toBeNull();
    const dialog = within(await screen.findByRole("dialog"));
    expect(dialog.getByRole("alert").textContent).toContain("تُرسل بعد تجديد الاشتراك (1)");
    fireEvent.change(dialog.getByLabelText("النقدية المعدودة في الدرج *"), { target: { value: "350" } });
    fireEvent.click(dialog.getByRole("button", { name: "إغلاق الوردية" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/shifts/s1/close", { closing_balance: "350", next_day_drawer: null, notes: null }));
  });

  it("opens none, unless this device has sales to send", async () => {
    mount(null);
    await screen.findByText("لا توجد وردية مفتوحة لك في هذا الفرع");
    expect(button("فتح الوردية")).toBeNull();
    cleanup();
    now.waiting = [{ id: "1", status: "waiting", payload: { warehouse_id: "a" } }];
    mount(null);
    fireEvent.click(await screen.findByRole("button", { name: "فتح الوردية" }));
    await waitFor(() => expect(now.send).toHaveBeenCalled()); // they go at once, not on the next round
    expect(api.post).toHaveBeenCalledWith("/shifts/open", { warehouse_id: "a", initial_amount: "0" });
  });

  it("is one tap from the stopped till, only while a shift is open", () => {
    const till = (canClose: boolean) => render(<MemoryRouter><SellingEnded canClose={canClose} /></MemoryRouter>);
    till(true);
    expect(screen.getByText("اقفل الوردية").closest("a")!.getAttribute("href")).toMatch(/\/shifts$/);
    cleanup();
    till(false);
    expect(screen.queryByText("اقفل الوردية")).toBeNull();
  });

  it("is as it was while the plan runs", async () => {
    now.ended = null;
    mount(shift);
    await screen.findByRole("button", { name: "تسليم العهدة" });
    for (const name of ["توريد إلى خزنة", "إضافة", "إغلاق الوردية"]) expect(button(name)).toBeTruthy();
  });
});
