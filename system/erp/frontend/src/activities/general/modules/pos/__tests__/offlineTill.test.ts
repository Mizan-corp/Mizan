// What the till does from the device: the server's search, scan and stock rules, on the kept products.
import { describe, expect, it, vi } from "vitest";

vi.mock("@/stores/auth", () => ({ useAuth: { getState: () => ({ user: { id: "u1" } }) }, COOKIE_SESSION: false }));
vi.mock("@app/lib/deviceStore", async (real) => ({ ...(await real<object>()), kvSet: async () => undefined }));

import { api } from "@/lib/api";
import type { QueuedSale } from "@app/lib/offline";
import "../posStrings";
import { availableQty, type Catalogue, freshCatalogue, type KeptProduct, offerFor, refusal, scanKept, searchKept, syncCatalogue, tillTime } from "../offlineTill";

const product = (id: string, over: Partial<KeptProduct> = {}): KeptProduct => ({
  id, name: `Item ${id}`, barcode: null, barcodes: [], code: null, unit: "قطعة", image_url: null, extra: {},
  retail_price: "10.00", wholesale_price: "9.00", current_qty: "5.000", tracked: true, offer_sig: `sig-${id}`, ...over,
});
const catalogue = (products: KeptProduct[], over: Partial<Catalogue> = {}): Catalogue => ({
  at: "2026-12-28T00:00:00+00:00", warehouse_id: "w", stock_checked: true, products,
  scale: { prefixes: ["20", "21"], item_digits: 5, value: "weight" }, ...over,
});
const sold = (id: string, qty: string, over: Partial<QueuedSale> = {}): QueuedSale => ({
  id: "q", savedAt: "", status: "waiting", payload: { local_id: "l", warehouse_id: "w", shift_id: null, items: [{ product_id: id, qty }] }, ...over,
});

describe("the kept products", () => {
  const c = catalogue([
    product("a", { name: "كابل كهرباء", barcode: "111", barcodes: ["222"] }),
    product("b", { name: "Cheese", extra: { scale_code: "123" }, retail_price: "200.00" }),
  ]);

  it("are searched as the server does", () => {
    expect(searchKept(c, "كهرباء").items.map((p) => p.id)).toEqual(["a"]);
    expect(searchKept(c, "CHEESE").items.map((p) => p.id)).toEqual(["b"]);
    expect(searchKept(c, "111").items.map((p) => p.id)).toEqual(["a"]);
    expect(searchKept(c, "  ").items.length).toBe(2);
    const many = { ...c, products: Array.from({ length: 41 }, (_, i) => product(`p${i}`, { name: `كابل ${i}` })) };
    expect(searchKept(many, "كابل")).toMatchObject({ items: { length: 40 }, total: 41 });
  });

  it("are scanned by any of their barcodes, and by a scale label's weight or price", () => {
    expect(scanKept(c, "222")).toMatchObject({ product: { id: "a" }, qty: "1" });
    expect(scanKept(c, "999")).toBeNull();
    // 20 00123 01250 + check digit: item 123, 1250 g.
    expect(scanKept(c, "2000123012506")).toMatchObject({ product: { id: "b" }, qty: "1.25" });
    expect(scanKept(c, "2000123012501")).toBeNull(); // wrong check digit
    const byPrice = { ...c, scale: { ...c.scale!, value: "price" as const } };
    expect(scanKept(byPrice, "2000123012506")?.qty).toBe("0.063"); // 12.50 at 200 a kilo, to the gram
  });
});

describe("stock as of the last sync", () => {
  const c = catalogue([product("a"), product("free", { tracked: false, current_qty: "0" })]);
  it("goes down by what this device sold and hasn't sent", () => {
    expect(availableQty(c.products[0], "w", [sold("a", "1.5")])?.toString()).toBe("3.5");
    expect(availableQty(c.products[0], "w", [sold("a", "1", { status: "failed" })])?.toString()).toBe("5");
    expect(availableQty(c.products[1], "w", [])).toBeNull();
  });

  it("refuses now what the server would refuse later", () => {
    expect(refusal(c, [{ product: c.products[0], qty: 5 }], [])).toBeNull();
    expect(refusal(c, [{ product: c.products[0], qty: 4 }], [sold("a", "2")])).toEqual({ name: "Item a", available: "المتاح 3 قطع" });
    expect(refusal(c, [{ product: c.products[1], qty: 99 }], [])).toBeNull();
    const drug = product("a", { expired_qty: "3.000", held_qty: "1.5" });
    expect(refusal(catalogue([drug]), [{ product: drug, qty: 6 }], [])).toEqual({ name: "Item a", available: "المتاح 5 قطع، و3 قطع صلاحيتها منتهية، و1.5 قطعة محجوزة" });
    expect(refusal({ ...c, stock_checked: false }, [{ product: c.products[0], qty: 99 }], [])).toBeNull();
  });

  it("is asked about again when that was more than a few seconds ago", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    const get = vi.spyOn(api, "get").mockImplementation(async () => ({ ...catalogue([product("a", { current_qty: String(get.mock.calls.length) })]), at: new Date().toISOString() }));
    const left = async () => (await freshCatalogue("w"))?.products[0].current_qty;
    await syncCatalogue("w");
    expect(await left()).toBe("1");
    vi.setSystemTime(Date.now() + 6000);
    expect(await left()).toBe("2");
    expect(await left()).toBe("2");
    get.mockRestore(); vi.useRealTimers();
  });

  it("refuses a product nobody priced, by the price charged when it is known", () => {
    const free = catalogue([product("z", { retail_price: "0.00", wholesale_price: "0.00", tracked: false })], { stock_checked: false });
    const line = [{ product: free.products[0], qty: 1 }];
    const sale = (id: string, unit_price: string) => ({ local_id: "l", warehouse_id: "w", shift_id: null, items: [{ product_id: id, unit_price }] });
    expect(() => refusal(free, line, [])).toThrow("«Item z» لسه من غير سعر");
    expect(refusal(free, [{ ...line[0], price: "25" }], [])).toBeNull();
    expect(refusal(free, line, [], sale("z", "25"))).toBeNull();
    expect(() => refusal(c, [{ product: c.products[0], qty: 1 }], [], sale("a", "0"))).toThrow("Item a");
    // Priced for wholesale only: a retail sale charges nothing for it.
    const wholesaleOnly = catalogue([product("z", { retail_price: "0.00", wholesale_price: "85.00", tracked: false })], { stock_checked: false });
    expect(() => refusal(wholesaleOnly, line, [], sale("z", "0"))).toThrow("«Item z» لسه من غير سعر");
    expect(refusal(wholesaleOnly, line, [], sale("z", "85"))).toBeNull();
  });

  it("carries the server's signed price", () => {
    expect(offerFor(c, "a")).toEqual({ at: c.at, retail: "10.00", wholesale: "9.00", sig: "sig-a" });
    expect(offerFor(c, "unknown")).toBeUndefined();
    expect(offerFor(null, "a")).toBeUndefined();
  });
});

describe("the till's time", () => {
  it("is the server's, as of the last sync, on a device whose clock is wrong", async () => {
    vi.useFakeTimers({ now: new Date("2026-12-28T05:00:00Z"), toFake: ["Date"] });
    vi.spyOn(api, "get").mockResolvedValue(catalogue([], { at: "2026-12-28T08:00:00+00:00" }));
    const kept = await syncCatalogue("w");
    vi.setSystemTime(new Date("2026-12-28T05:11:00Z"));
    expect(tillTime(kept)).toBe("2026-12-28T08:11:00.000Z");
    expect(tillTime(null)).toBe("2026-12-28T05:11:00.000Z");
    vi.useRealTimers();
  });
});
