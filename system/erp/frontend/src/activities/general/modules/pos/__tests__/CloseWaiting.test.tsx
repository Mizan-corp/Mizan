// @vitest-environment jsdom
// A manager closes a cashier's shift while its till holds sales: the dialog offered a bonus for their cash.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", () => ({ api, ApiError: class extends Error {}, isUnreachable: () => false }));
vi.mock("@/stores/auth", () => {
  const state = () => ({ user: { id: "boss", full_name: "Boss", is_manager: true }, tenant: null, can: () => true });
  return { useAuth: Object.assign((sel?: (s: ReturnType<typeof state>) => unknown) => (sel ? sel(state()) : state()), { getState: state }) };
});
const queue = vi.hoisted(() => ({ others: [] as unknown[] }));
vi.mock("@app/lib/saleSync", async (real) => ({
  ...(await real<object>()),
  useSaleQueue: () => ({ sending: false, mine: [], waiting: [], failed: [], others: queue.others, unfinished: [] }),
}));
const { syncedHere } = vi.hoisted(() => ({ syncedHere: vi.fn() }));
vi.mock("../offlineTill", () => ({ syncedHere }));

import { CloseShiftModal, HandoverModal, type Shift, type ShiftSummary } from "../components/ShiftDialogs";

const SINCE = "2026-12-28T16:05:00Z", BONUS = /خصم أو مكافأة/, NOT_ON_PAY = /ولا يُسجَّل الفرق على مرتب/;
const shift = { id: "s1", cashier_id: "mona", cashier_name: "منى", warehouse_id: "w", status: "open", initial_amount: "0", started_at: SINCE } as unknown as Shift;
const summary = (since: string | null) => ({ ...Object.fromEntries(["sales", "returns", "expenses", "deposits", "withdrawals", "revenue_delivery", "discounts"].map((k) => [`${k}_total`, "0"])),
  shift_id: "s1", initial_amount: "0", expected_balance: "0", payment_breakdown: [], till_away_since: since }) as unknown as ShiftSummary;
const kept = (more = {}) => ({ id: "q", user_id: "mona", user_name: "منى", savedAt: SINCE, status: "waiting", payload: { local_id: "q", warehouse_id: "w" },
  summary: { total: "20", cash: "20", customer: null, lines: [] }, ...more });
const show = (what: React.ReactElement) => render(<QueryClientProvider client={new QueryClient()}><ToastProvider>{what}</ToastProvider></QueryClientProvider>);

async function close(since: string | null) {
  show(<CloseShiftModal shift={shift} summary={summary(since)} managerId="boss" onClose={vi.fn()} />);
  await screen.findByText(/يُودَع المستلَم/);
}
async function submit() {
  fireEvent.change(document.getElementById("close-counted")!, { target: { value: "20" } });
  fireEvent.change(document.getElementById("close-pw")!, { target: { value: "pw" } });
  fireEvent.click(screen.getByRole("button", { name: "إغلاق الوردية" }));
  await waitFor(() => expect(api.post).toHaveBeenCalled());
  return api.post.mock.calls[0][1].sales_waiting;
}

beforeEach(() => {
  api.get.mockImplementation(async (path: string) => path.includes("people")
    ? { approvers: [{ id: "boss", full_name: "Boss" }], receivers: [{ id: "ali", full_name: "علي" }] } : []);
  api.post.mockResolvedValue({ variance: 0 });
  syncedHere.mockResolvedValue(null);
});
afterEach(() => { cleanup(); vi.clearAllMocks(); queue.others = []; });

it("from another device: says when the till was last connected, and offers no bonus or deduction", async () => {
  await close(SINCE);
  expect((await screen.findByRole("alert")).textContent).toContain("آخر اتصال لنقطة بيع هذه الوردية");
  expect(screen.getByText(NOT_ON_PAY)).toBeTruthy();
  expect(screen.queryByText(BONUS)).toBeNull();
  expect(await submit()).toBe(true);
});

it("of a stopped cashier: only a manager on that device can send them, and it says so", async () => {
  show(<CloseShiftModal shift={shift} summary={{ ...summary(SINCE), cashier_stopped: true }} managerId="boss" onClose={vi.fn()} />);
  expect((await screen.findByRole("alert")).textContent).toContain("ادخل بحسابك على الجهاز نفسه وأرسلها أولًا");
});

it("on the till itself: says how many sales wait and their cash", async () => {
  queue.others = [kept(), kept({ id: "r", status: "failed" })];
  syncedHere.mockResolvedValue(SINCE);
  await close(SINCE);
  expect(screen.getByRole("alert").textContent).toMatch(/لم تُرسل بعد \(1\)، ونقديتها 20\.00 ج\.م/);
  expect(screen.queryByText(/آخر اتصال/)).toBeNull();
  expect(await submit()).toBe(true);
});

it("with nothing waiting anywhere the difference goes on the pay, as before", async () => {
  await close(null);
  expect(screen.getByText(BONUS)).toBeTruthy();
  expect(await submit()).toBe(false);
});

it("handing over says the same", async () => {
  show(<HandoverModal shift={shift} expected="0" awaySince={SINCE} onClose={vi.fn()} />);
  expect(await screen.findByText(NOT_ON_PAY)).toBeTruthy();
  await screen.findByText("علي");
  fireEvent.change(document.getElementById("ho-user")!, { target: { value: "ali" } });
  fireEvent.click(screen.getByRole("button", { name: "تسليم العهدة" }));
  await waitFor(() => expect(api.post).toHaveBeenCalledWith("/shifts/s1/transfer", expect.objectContaining({ to_user_id: "ali", sales_waiting: true })));
});
