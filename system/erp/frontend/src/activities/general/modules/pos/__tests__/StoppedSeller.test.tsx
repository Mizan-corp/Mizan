// @vitest-environment jsdom
// A manager on the till of a cashier whose access was stopped: his saved sales are the manager's to send.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ get: vi.fn() }));
vi.mock("@/lib/api", () => ({ api, ApiError: class extends Error {}, isUnreachable: () => false }));
const me = vi.hoisted(() => ({ can: ["supervise"] as string[] }));
vi.mock("@/stores/auth", () => {
  const state = () => ({ user: { id: "boss", is_manager: false }, can: (p: string) => me.can.includes(p) });
  return { useAuth: Object.assign((sel: (s: ReturnType<typeof state>) => unknown) => sel(state()), { getState: state }) };
});
const queue = vi.hoisted(() => ({ others: [] as unknown[], failed: [] as unknown[], otherwise: [] as unknown[], told: vi.fn(), discardSale: vi.fn(), sendWaiting: vi.fn(), sendInNewShift: vi.fn() }));
vi.mock("@app/lib/saleSync", () => ({
  useSaleQueue: () => ({ sending: false, mine: [], waiting: [], failed: queue.failed, others: queue.others, otherwise: queue.otherwise, unfinished: [] }),
  sendWaiting: queue.sendWaiting, sendInNewShift: queue.sendInNewShift, useDeviceKeeps: () => true, retrySale: vi.fn(), discardSale: queue.discardSale, told: queue.told,
}));

import { SavedSalesChips, SavedSalesDialog, UnsentNotice } from "../components/SavedSales";

const sale = (id: string, user_id: string, user_name: string) => ({
  id, user_id, user_name, savedAt: "2026-12-28T10:00:00Z", status: "waiting", payload: { local_id: id, warehouse_id: "w" },
  summary: { total: "50", cash: "50", customer: null, lines: [] },
});
const show = (what: React.ReactNode) => render(<QueryClientProvider client={new QueryClient()}>{what}</QueryClientProvider>);
const SEND = /إرسال فواتير .*سيد.* \(2\)/;

beforeEach(() => {
  me.can = ["supervise"];
  queue.failed = [];
  queue.otherwise = [];
  queue.others = [sale("1", "sayed", "سيد"), sale("2", "sayed", "سيد"), sale("3", "mona", "منى")];
  api.get.mockResolvedValue([{ id: "sayed", full_name: "سيد" }]);
});
afterEach(() => { cleanup(); vi.clearAllMocks(); });

it("offers to send the stopped cashier's, and leaves a colleague's who can sign in", async () => {
  show(<><SavedSalesChips onOpen={vi.fn()} /><SavedSalesDialog open onClose={vi.fn()} /></>);
  fireEvent.click(await screen.findByRole("button", { name: SEND }, { timeout: 5000 }));
  expect(queue.sendWaiting).toHaveBeenCalledWith("sayed");
  expect(api.get).toHaveBeenCalledWith("/shifts/stopped-cashiers?ids=mona&ids=sayed");
  expect(screen.getByText("فواتير موظف موقوف تنتظر أن ترسلها: 2")).toBeTruthy();
  expect(screen.getByText("محفوظة على الجهاز، هتتبعت لوحدها: 1")).toBeTruthy();
  expect(screen.getAllByText("تُرسل عندما يدخل منى بحسابه على هذا الجهاز")).toHaveLength(1);
});

it("someone who doesn't approve at the counter isn't offered it", async () => {
  me.can = ["pos", "shifts"];
  show(<SavedSalesDialog open onClose={vi.fn()} />);
  expect(screen.getAllByText(/تُرسل عندما يدخل/)).toHaveLength(3);
  expect(api.get.mock.calls.filter(([path]) => path.includes("stopped-cashiers"))).toEqual([]);
});

it("sold after his shift was closed elsewhere: they go into a new one of his, and it says so", async () => {
  queue.others = [{ ...sale("s1", "sayed", "سيد"), needs_shift: true }];
  show(<SavedSalesDialog open onClose={vi.fn()} />);
  fireEvent.click(await screen.findByRole("button", { name: /^فتح وردية له/ }));
  expect(queue.sendInNewShift).toHaveBeenCalledWith("sayed");
  expect(queue.sendWaiting).not.toHaveBeenCalled();
  expect(screen.getByText(/بعد الإرسال عُدّ نقديتها وأغلقها من الورديات/)).toBeTruthy();
});

it("closing his shift: his sales are sent first; one of a colleague at work can't be", async () => {
  show(<UnsentNotice warehouseId="w" cashierId="sayed" />);
  fireEvent.click(await screen.findByRole("button", { name: "إرسال الآن" }));
  await waitFor(() => expect(queue.sendWaiting).toHaveBeenCalledWith("sayed"));
  cleanup();
  show(<UnsentNotice warehouseId="w" cashierId="mona" />);
  expect(screen.getByRole("alert").textContent).toContain("تُرسل عندما يدخل منى");
  expect(screen.queryByRole("button")).toBeNull();
});

it("a sale that wasn't recorded says why and what to do, and never speaks of a server", () => {
  queue.others = [];
  queue.failed = [{ ...sale("9", "boss", "المدير"), status: "failed", error: "سعر «شاحن» اتغيّر" }];
  show(<><SavedSalesChips onOpen={vi.fn()} /><SavedSalesDialog open onClose={vi.fn()} /></>);
  expect(screen.getByText("ما اتسجّلتش، شوف السبب: 1")).toBeTruthy();
  expect(screen.getByText("السبب: سعر «شاحن» اتغيّر")).toBeTruthy();
  expect(screen.getByText(/صلّح السبب ده وبعدها دوس «إعادة الإرسال»/)).toBeTruthy();
  expect(document.body.textContent).not.toContain("الخادم");
});

it("deleting one asks why first, and a scan into the box deletes nothing", async () => {
  queue.others = [];
  queue.failed = [{ ...sale("9", "boss", "المدير"), status: "failed", error: "تجاوز حد الائتمان" }];
  queue.discardSale.mockResolvedValue(null);
  show(<SavedSalesDialog open onClose={vi.fn()} />);
  fireEvent.click(screen.getByRole("button", { name: "حذفها من الجهاز" }));
  const why = await screen.findByLabelText("بتحذفها ليه؟");
  await waitFor(() => expect(screen.getAllByRole("button", { name: "حذفها من الجهاز" })).toHaveLength(1)); // the list it was pressed in has gone
  const press = () => screen.getByRole("button", { name: "حذفها من الجهاز" }) as HTMLButtonElement;
  expect(press().disabled).toBe(true);
  fireEvent.change(why, { target: { value: "6221033101234" } });
  fireEvent.keyDown(why, { key: "Enter" });
  expect(queue.discardSale).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "العميل رجّع الحاجة" }));
  fireEvent.click(press());
  await waitFor(() => expect(queue.discardSale).toHaveBeenCalledWith(queue.failed[0], "العميل رجّع الحاجة"));
  await waitFor(() => expect(screen.queryByLabelText("بتحذفها ليه؟")).toBeNull());
});

it("recorded before and paid another way: the till says how, for its cashier and a stopped one's manager, until it is seen", async () => {
  const was = (id: string, who: string, name: string) => ({ ...sale(id, who, name), status: "recorded",
    summary: { total: "45.00", cash: "45.00", customer: null, lines: [{ name: "شاي", qty: "1", unit: "علبة" }] },
    payload: { local_id: id, warehouse_id: "w", shift_id: null, customer_id: null, is_credit: false, payment_method: "cash", wallet_id: null, paid_amount: "45.00", items: [] },
    recorded: { id: "x", invoice_number: `INV-${id}`, before: { items: 1, customer: null, missing: [], paid: [{ method: "wallet", amount: "45.00", wallet_id: "w1", name: "فودافون المحل" }] } } });
  queue.others = [];
  queue.otherwise = [was("1", "boss", "المدير"), was("2", "sayed", "سيد"), was("3", "mona", "منى")];
  show(<><SavedSalesChips onOpen={vi.fn()} /><SavedSalesDialog open onClose={vi.fn()} /></>);
  expect(await screen.findByText("فاتورة INV-2", {}, { timeout: 5000 })).toBeTruthy();
  expect(screen.queryByText("فاتورة INV-3")).toBeNull(); // منى reads hers when she signs in
  expect(screen.getByText("اتسجّلت قبل كده بدفع تاني، شوفها: 2")).toBeTruthy();
  expect(screen.getAllByText(/^اتسجّلت قبل كده مدفوعة: \u2068فودافون المحل\u2069 45\.00/)).toHaveLength(2);
  expect(screen.getAllByText(/^اللي كان محفوظ هنا: \u2068كاش\u2069 45\.00/)).toHaveLength(2);
  fireEvent.click(screen.getAllByRole("button", { name: "شفتها، شيلها من هنا" })[0]);
  expect(queue.told).toHaveBeenCalledWith("1");
});
