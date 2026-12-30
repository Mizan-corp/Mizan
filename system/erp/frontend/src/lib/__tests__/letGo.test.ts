// A refused sale that leaves the device: the server writes it down first, and one put back in the cart is told of later if need be.
import { beforeEach, expect, it, vi } from "vitest";
import type { QueuedSale } from "../offline";

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", async (real) => ({ ...(await real<object>()), api }));
vi.mock("@/stores/auth", () => ({ useAuth: { getState: () => ({ user: { id: "sara" }, token: "t" }) } }));
vi.mock("@/components/ui", () => ({ useToast: () => ({ toast: vi.fn() }) }));
const device = vi.hoisted(() => ({ sales: new Map<string, unknown>(), kv: new Map<string, unknown>() }));
vi.mock("../deviceStore", async (real) => ({
  ...(await real<object>()),
  idb: async (_store: string, _mode: string, run: (s: object) => unknown) => run({ getAllKeys: () => [...device.kv.keys()], get: (k: string) => device.kv.get(k) }),
  kvGet: async (k: string) => device.kv.get(k),
  kvDelete: async (k: string) => { device.kv.delete(k); },
  kvSet: async (k: string, v: unknown) => { device.kv.set(k, v); },
}));
vi.mock("../offline", async (real) => ({ ...(await real<object>()), listQueue: async () => [...device.sales.values()], removeSale: async (id: string) => { device.sales.delete(id); } }));

import { ApiError } from "@/lib/api";
import { discardSale, LOCAL_SHIFT, sendWaiting, tellBackInCart } from "../saleSync";

const SALE: QueuedSale = {
  id: "l-1", user_id: "sara", savedAt: "2026-12-29T20:00:00.000Z", status: "failed", error: "تجاوز حد الائتمان",
  payload: { local_id: "l-1", warehouse_id: "w", shift_id: LOCAL_SHIFT, items: [] },
  summary: { total: "250.00", cash: "200.00", customer: null, lines: [{ name: "شاحن", qty: "2", unit: "قطعة" }] },
};
const SAID = {
  local_id: "l-1", warehouse_id: "w", cashier_id: "sara", shift_id: null, sold_at: SALE.savedAt, refused: SALE.error, total: "250.00", cash: "200.00", lines: [{ name: "شاحن", qty: "2" }],
};
const told = () => api.post.mock.calls.filter(([path]) => path === "/pos/offline/let-go").map(([, body]) => body);
const away = () => new ApiError(0, "no connection");

beforeEach(() => { vi.clearAllMocks(); device.kv.clear(); device.sales = new Map([["l-1", SALE]]); });

it("deletes it once the server has written why, and not when it couldn't", async () => {
  api.post.mockRejectedValueOnce(away());
  await expect(discardSale(SALE, "كانت تجربة")).rejects.toThrow();
  expect(device.sales.size).toBe(1);
  api.post.mockResolvedValue({ recorded: "INV-7" });
  expect(await discardSale(SALE, "كانت تجربة")).toBe("INV-7");
  expect(told().at(-1)).toEqual({ ...SAID, reason: "كانت تجربة" });
  expect(device.sales.size).toBe(0);
});

it("one put back in the cart with no connection is told of at the next sending, once", async () => {
  device.sales.clear();
  api.post.mockRejectedValueOnce(away());
  await tellBackInCart(SALE);
  expect([...device.kv.keys()]).toEqual(["letgo|sara|l-1"]);
  device.kv.set("letgo|omar|l-2", {}); // a colleague's waits for him
  api.post.mockResolvedValue({ recorded: null });
  await sendWaiting();
  await sendWaiting();
  expect(told()).toEqual([{ ...SAID, to_cart: true }, { ...SAID, to_cart: true }]); // the first never arrived
  expect([...device.kv.keys()]).toEqual(["letgo|omar|l-2"]);
});
