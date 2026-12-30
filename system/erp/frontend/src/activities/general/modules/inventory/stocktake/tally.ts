// What the counting screen shows: what the server has, and on top of it what this device hasn't sent yet.
// The same rule as the server's tally.py: a scan adds, a typed number replaces this person's own as far as this
// device knew it, and what their other phones counted since is added.
import { D } from "@/lib/format";
import { asCode } from "@app/lib/barcodeReader";
import type { CountedProduct, NewProduct, Products, Sent } from "./api";
import type { Pending } from "./queue";

export interface Counted extends CountedProduct {
  /** Counted here and not sent yet. */
  waiting: boolean;
}

export const blank = (n: NewProduct): Counted => ({
  id: n.id, name: n.name, name_en: null, code: null, barcode: n.barcode, barcodes: [], unit: null, shelf_number: null, round: 0, planned: false,
  counted: {}, elsewhere: {}, last_at: null, recorded: null, waiting: false,
});

/** The person's number after an entry of the round the product is in; an older round's changes nothing. */
function add(p: Counted, e: Pending): Counted {
  if (e.round !== p.round) return p;
  const had = p.counted[e.user_id];
  const others = p.elsewhere?.[e.user_id];
  const qty = e.op !== "set" ? D(had ?? 0).plus(e.qty) : others === undefined || e.elsewhere === undefined ? D(e.qty) : D(others).plus(e.qty).minus(e.elsewhere);
  return { ...p, counted: { ...p.counted, [e.user_id]: qty.toString() }, last_at: p.last_at && p.last_at > e.counted_at ? p.last_at : e.counted_at };
}

/** `has`: the entries the products' numbers have already (Products.has). */
export function view(products: CountedProduct[], pending: Pending[], alias: Map<string, string>, has: string[] = []): Map<string, Counted> {
  const out = new Map<string, Counted>(products.map((p) => [p.id, { ...p, waiting: false }]));
  const there = new Set(has);
  for (const e of pending) {
    if (e.refused || there.has(e.id)) continue;
    const id = alias.get(e.product_id) ?? e.product_id;
    const p = out.get(id) ?? (e.product && (out.get(e.product.same_as ?? "") ?? blank(e.product)));
    if (p) out.set(p.id, { ...add(p, e), waiting: true });
  }
  return out;
}

/** The kept products with an answer worked in: the numbers don't wait for the next reading of the list. */
export function withSent(data: Products, sent: Pending[], answer: Sent): Products {
  const made = new Map(answer.products.map((m) => [m.id, m.product_id]));
  if (answer.late) return data;
  const out = new Map(data.products.map((p) => [p.id, p]));
  const there = new Set(data.has);
  for (const e of sent) {
    if (there.has(e.id)) continue;
    const id = made.get(e.product_id) ?? e.product_id;
    const p = out.get(id) ?? (e.product && { ...blank(e.product), id });
    if (!p) continue;
    const { waiting: _, ...rest } = add({ ...p, waiting: false }, e);
    out.set(id, rest);
  }
  // Kept with them: the page may close before these leave the device.
  return { ...data, has: [...(data.has ?? []), ...sent.map((e) => e.id)].slice(-1000), products: [...out.values()] };
}

/** What was sent of each product after the count was closed: `more` on top of what was counted, or the number written. */
export function lateSums(late: Pending[]): { product_id: string; qty: string; more: boolean }[] {
  const out = new Map<string, { product_id: string; qty: string; more: boolean }>();
  for (const e of late) {
    const had = out.get(e.product_id);
    out.set(e.product_id, e.op === "set" ? { product_id: e.product_id, qty: e.qty, more: false }
      : { product_id: e.product_id, qty: D(had?.qty ?? 0).plus(e.qty).toString(), more: had?.more ?? true });
  }
  return [...out.values()];
}

export const total = (p: CountedProduct): string => Object.values(p.counted).reduce((sum, q) => sum.plus(q), D(0)).toString();
export const isCounted = (p: CountedProduct): boolean => Object.keys(p.counted).length > 0;

export const looksLikeBarcode = (text: string): boolean => /^\d{8,}$/.test(asCode(text));

export function byCode(products: Iterable<Counted>, text: string): Counted | undefined {
  const code = asCode(text);
  let found: Counted | undefined;
  for (const p of products) {
    if (p.barcode === code || p.barcodes.includes(code)) return p;
    if (!found && p.code === code) found = p;
  }
  return found;
}

const plain = (text: string) => text.toLowerCase().replace(/[\u064B-\u0652\u0640]/g, "").replace(/[أإآ]/g, "ا").replace(/ى/g, "ي").replace(/ة/g, "ه");
/** Products with every word typed, those this stocktake set out to count first. */
export function search(products: Iterable<Counted>, text: string, limit: number): Counted[] {
  const words = plain(asCode(text)).split(/\s+/).filter(Boolean);
  const found = [...products].filter((p) => {
    const all = plain([p.name, p.name_en, p.code, p.barcode, ...p.barcodes].filter(Boolean).join(" "));
    return words.every((w) => all.includes(w));
  });
  return found.sort((a, b) => Number(b.planned) - Number(a.planned)).slice(0, limit);
}
