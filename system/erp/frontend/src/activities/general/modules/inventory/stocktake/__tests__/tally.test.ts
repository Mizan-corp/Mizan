import { describe, expect, it } from "vitest";
import type { CountedProduct, Products } from "../api";
import type { Pending } from "../queue";
import { byCode, looksLikeBarcode, search, total, view, withSent } from "../tally";

const product = (more: Partial<CountedProduct> = {}): CountedProduct => ({
  id: "p1", name: "ماوس أسود", name_en: "Black mouse", code: "M1", barcode: "6221000000017", barcodes: ["777"], unit: "عدد", shelf_number: "A2",
  round: 0, planned: true, counted: {}, last_at: null, recorded: null, ...more,
});
let n = 0;
const entry = (op: "add" | "set", qty: string, more: Partial<Pending> = {}): Pending => ({
  id: `e${++n}`, stocktake_id: "s", user_id: "me", product_id: "p1", op, qty, round: 0, counted_at: new Date(1e12 + n).toISOString(), ...more,
});
const none = new Map<string, string>();
const shown = (p: CountedProduct[], entries: Pending[], id = "p1", alias = none) => view(p, entries, alias).get(id)!;

describe("what the counting screen shows", () => {
  it("adds scans to what the server has, and replaces only this person's number when he types one", () => {
    const p = product({ counted: { me: "3", mona: "5" } });
    expect(shown([p], [entry("add", "1"), entry("add", "1")]).counted).toEqual({ me: "5", mona: "5" });
    const typed = shown([p], [entry("add", "1"), entry("set", "2.5"), entry("add", "1")]);
    expect(typed.counted).toEqual({ me: "3.5", mona: "5" });
    expect(total(typed)).toBe("8.5");
    expect(typed.waiting).toBe(true);
  });

  it("replaces only what this phone knew of when the person counts on another one too", () => {
    const p = product({ counted: { me: "10" }, elsewhere: { me: "10" } });
    expect(shown([p], [entry("set", "12", { elsewhere: "10" })]).counted).toEqual({ me: "12" });
    // Typed when the screen still showed nothing of the other phone's ten.
    expect(shown([p], [entry("set", "5", { elsewhere: "0" }), entry("add", "1")]).counted).toEqual({ me: "16" });
    expect(shown([p], [entry("set", "5")]).counted).toEqual({ me: "5" }); // kept from before phones were told apart
  });

  it("leaves out an old round after a recount, and what the server refused", () => {
    expect(shown([product({ round: 1 })], [entry("set", "9")]).counted).toEqual({});
    expect(shown([product({ round: 1 })], [entry("set", "4", { round: 1 })]).counted).toEqual({ me: "4" });
    expect(shown([product()], [entry("set", "9", { refused: "دي خدمة" })]).counted).toEqual({});
  });

  it("shows a product named here before the server has it, and under its own id after", () => {
    const named = { id: "new1", name: "لمبة", barcode: null, same_as: null };
    const waiting = [entry("set", "4", { product_id: "new1", product: named })];
    expect(shown([], waiting, "new1")).toMatchObject({ name: "لمبة", counted: { me: "4" } });
    const kept: Products = { shows_recorded: false, products: [] };
    const after = withSent(kept, waiting, { saved: [waiting[0].id], refused: [], products: [{ id: "new1", product_id: "p9" }], late: false });
    expect(after.products).toMatchObject([{ id: "p9", name: "لمبة", counted: { me: "4" } }]);
    const more = [entry("add", "1", { product_id: "new1", product: named })];
    expect(shown(after.products, more, "p9", new Map([["new1", "p9"]])).counted).toEqual({ me: "5" });
  });

  it("counts a new barcode on the product it was said to be", () => {
    const named = { id: "new2", name: "ماوس أسود", barcode: "888", same_as: "p1" };
    expect(shown([product()], [entry("add", "2", { product_id: "new2", product: named })]).counted).toEqual({ me: "2" });
  });

  it("shows the same number while entries wait, and once they are sent", () => {
    const entries = [entry("add", "1"), entry("set", "7"), entry("add", "2")];
    const data: Products = { shows_recorded: false, products: [product({ counted: { me: "3" } })] };
    const before = shown(data.products, entries).counted;
    const sent = withSent(data, entries.slice(0, 2), { saved: [], refused: [], products: [], late: false });
    expect(shown(sent.products, entries.slice(2)).counted).toEqual(before);
    expect(withSent(data, entries, { saved: [], refused: [], products: [], late: true })).toBe(data); // closed: nothing counts
  });
});

describe("what the server has of what this device still holds", () => {
  const [a, b, c] = [entry("add", "10"), entry("add", "2"), entry("add", "1")];
  const data: Products = { shows_recorded: false, has: [a.id, b.id], products: [product({ counted: { me: "12" } })] };
  it("isn't counted on top of the server's number, now or once it is sent again", () => {
    expect(view(data.products, [a, b, c], none, data.has).get("p1")!.counted).toEqual({ me: "13" });
    const sent = withSent(data, [a, b, c], { saved: [], refused: [], products: [], late: false });
    expect(sent.products[0].counted).toEqual({ me: "13" });
    // Kept on the device before they leave it: a page closed in between opens on the same number.
    expect(view(sent.products, [a, b, c], none, sent.has).get("p1")!.counted).toEqual({ me: "13" });
  });
});

describe("finding a product", () => {
  const all = [product(), product({ id: "p2", name: "كيبورد إنجليزي", name_en: null, code: "777", barcode: null, barcodes: [], planned: false })];
  const list = () => view(all, [], none).values();
  it("by a barcode before a code, also typed through an Arabic keyboard", () => {
    expect(byCode(list(), "777")?.id).toBe("p1");
    expect(byCode(list(), "٦٢٢١٠٠٠٠٠٠٠١٧")?.id).toBe("p1");
    expect(byCode(list(), "123")).toBeUndefined();
  });
  it("by words in any order, whatever the hamza", () => {
    expect(search(list(), "اسود ماوس", 5).map((p) => p.id)).toEqual(["p1"]);
    expect(search(list(), "انجليزي", 5).map((p) => p.id)).toEqual(["p2"]);
    expect(search(list(), "", 5).map((p) => p.id)).toEqual(["p1", "p2"]);
  });
  it("knows a barcode from a name and a number", () => {
    expect([looksLikeBarcode("6221000000017"), looksLikeBarcode("120"), looksLikeBarcode("ماوس 12345678")]).toEqual([true, false, false]);
  });
});
