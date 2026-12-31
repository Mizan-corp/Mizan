// Sending a stopped colleague's sales from his till: his and no one else's, in his shift, in his name.
import { beforeEach, expect, it, vi } from "vitest";
import type { QueuedSale } from "../offline";

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", async (real) => ({ ...(await real<object>()), api }));
vi.mock("@/stores/auth", () => ({ useAuth: { getState: () => ({ user: { id: "boss" }, token: "t" }) } }));
vi.mock("@/components/ui", () => ({ useToast: () => ({ toast: vi.fn() }) }));
const device = vi.hoisted(() => ({ sales: new Map<string, unknown>(), kv: new Map<string, unknown>() }));
vi.mock("../deviceStore", async (real) => ({
  ...(await real<object>()),
  idb: async (_store: string, _mode: string, run: (s: object) => unknown) => run({ getAllKeys: () => [...device.kv.keys()], get: (k: string) => device.kv.get(k) }),
  kvDelete: async (k: string) => { device.kv.delete(k); },
  kvSet: async (k: string, v: unknown) => { device.kv.set(k, v); },
}));
vi.mock("../offline", async (real) => ({
  ...(await real<object>()),
  listQueue: async () => [...device.sales.values()],
  getSale: async (id: string) => device.sales.get(id),
  changeSale: async (id: string, next: (s: unknown) => unknown) => {
    const s = next(device.sales.get(id));
    if (s) device.sales.set(id, s); else device.sales.delete(id);
  },
}));

import { notRecorded, sendInNewShift, sendWaiting } from "../saleSync";

const sale = (id: string, user_id: string, extra: Partial<QueuedSale> = {}): QueuedSale => ({
  id, user_id, savedAt: id, status: "waiting", in_shift: true, payload: { local_id: `l-${id}`, warehouse_id: "w", shift_id: "old", items: [] }, ...extra,
});

beforeEach(() => {
  vi.clearAllMocks();
  device.kv.clear();
  device.sales = new Map([sale("1", "sayed"), sale("2", "boss"), sale("3", "sayed", { unfinished: true }), sale("4", "mona")].map((s) => [s.id, s]));
  api.post.mockImplementation(async (path: string) => (path === "/sales" ? { id: "x", invoice_number: "INV-1" } : { id: "opened" }));
});

it("sends his, says who sold them, and none stays on the device", async () => {
  api.get.mockResolvedValue([{ id: "his-shift" }]);
  expect(await sendWaiting("sayed")).toMatchObject({ sent: 2, failed: 0, theirs: true });
  expect(api.get).toHaveBeenCalledWith("/shifts", { warehouse_id: "w", cashier_id: "sayed", open_only: "true" }, expect.anything());
  expect(api.post.mock.calls.map(([, b]) => [b.local_id, b.sold_by, b.shift_id])).toEqual([["l-1", "sayed", "old"], ["l-3", "sayed", "old"]]);
  expect([...device.sales.keys()]).toEqual(["2", "4"]);
});

it("opens first the shift he opened without a connection, as his", async () => {
  device.kv.set("shift|sayed|w", { warehouse_id: "w", initial_amount: "150", at: "2026-12-28T08:00:00Z" });
  device.kv.set("shift|boss|w", { warehouse_id: "w", initial_amount: "9", at: "2026-12-28T08:00:00Z" });
  api.get.mockResolvedValueOnce([]).mockResolvedValue([{ id: "opened" }]);
  await sendWaiting("sayed");
  expect(api.post.mock.calls[0].slice(0, 2)).toEqual(["/shifts/open", { warehouse_id: "w", initial_amount: "150", opened_at: "2026-12-28T08:00:00Z", cashier_id: "sayed", cashier_opened: true }]);
  expect([...device.kv.keys()]).toEqual(["shift|boss|w"]);
});

it("made after his shift was closed elsewhere: a new shift of his, from the first of them, takes them", async () => {
  device.sales = new Map([sale("2026-12-28T15:00:00Z", "sayed", { needs_shift: true }), sale("2026-12-28T14:30:00Z", "sayed", { needs_shift: true }),
    sale("2026-12-28T09:00:00Z", "mona", { needs_shift: true })].map((s) => [s.id, s]));
  api.get.mockResolvedValueOnce([]).mockResolvedValue([{ id: "opened" }]);
  expect(await sendInNewShift("sayed")).toMatchObject({ sent: 2, failed: 0 });
  expect(api.post.mock.calls[0].slice(0, 2)).toEqual(["/shifts/open",
    { local_id: expect.any(String), warehouse_id: "w", initial_amount: "0", opened_at: "2026-12-28T14:30:00Z", cashier_id: "sayed", cashier_opened: false }]);
  expect([...device.sales.keys()]).toEqual(["2026-12-28T09:00:00Z"]);
  expect(device.kv.size).toBe(0);
});

it("a shift opened here goes out with its own id, and its sales name it: closed since, it still takes them", async () => {
  const here = (id: string, payload: object) => sale(id, "boss", { payload: { local_id: `l-${id}`, warehouse_id: "w", shift_id: null, items: [], ...payload } });
  device.sales = new Map([here("5", {}), here("6", { shift_id: "older" }), here("7", { warehouse_id: "other" })].map((s) => [s.id, s]));
  device.kv.set("shift|boss|w", { local_id: "dev-1", warehouse_id: "w", initial_amount: "500", at: "2026-12-28T08:00:00Z" });
  api.get.mockResolvedValue(null); // the server has it, and it is closed there
  await sendWaiting();
  expect(api.post.mock.calls[0].slice(0, 2)).toEqual(["/shifts/open", { local_id: "dev-1", warehouse_id: "w", initial_amount: "500", opened_at: "2026-12-28T08:00:00Z" }]);
  expect(api.post.mock.calls.slice(1).map(([, b]) => [b.local_id, b.shift_id])).toEqual([["l-5", "opened"], ["l-6", "older"], ["l-7", null]]);
  expect(device.kv.size).toBe(0);
});

it("the reader's own go out as before, naming no one", async () => {
  api.get.mockResolvedValue({ id: "mine" });
  await sendWaiting();
  expect(api.get).toHaveBeenCalledWith("/shifts/current", { warehouse_id: "w" }, expect.anything());
  expect(api.post.mock.calls.map(([, b]) => [b.local_id, b.sold_by])).toEqual([["l-2", undefined]]);
  expect(device.sales.size).toBe(3);
});

it("says which button to press on the till, and where the till is on any other page", () => {
  for (const path of ["/pos", "/c/shop/pos", "/c/shop/pos/new"]) expect(notRecorded(path)).toContain("«ما اتسجّلتش، شوف السبب»");
  for (const path of ["/", "/c/pos", "/c/shop/shifts"]) expect(notRecorded(path)).toContain("افتح نقطة البيع");
});
