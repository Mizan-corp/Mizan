// Selling from the device: the branch's products, prices and stock as of the last sync
// (GET /pos/offline), searched and scanned here when the server can't be reached.
import Decimal from "decimal.js";
import { D } from "@/lib/format";
import { api, ApiError } from "@/lib/api";
import { useI18nStore } from "@/i18n";
import { useAuth } from "@/stores/auth";
import { erpFormat } from "@app/lib/erpStrings";
import { deviceKey, isReachable, noteConnection } from "@app/lib/connection";
import { stockWords } from "@app/lib/unitWords";
import { kvGet, kvSet, SYNCED_KEY } from "@app/lib/deviceStore";
import type { QueuedSale, SalePayload } from "@app/lib/offline";
import type { TaxCode } from "@app/lib/vat";

export interface KeptProduct {
  id: string; name: string; barcode: string | null; barcodes: string[]; code: string | null; unit: string;
  image_url: string | null; tax_code?: TaxCode; extra?: Record<string, unknown>;
  retail_price: string; wholesale_price: string; current_qty: string; tracked: boolean;
  /** "service", and whether its price is where it starts from; absent in what was kept before the server said them. */
  kind?: string; price_from?: boolean;
  /** Left out of `current_qty`; absent in what was kept before the server said them. */
  expired_qty?: string; held_qty?: string; needs_date_qty?: string; undated_qty?: string;
  /** The server's signature on these prices at `Catalogue.at`: it takes them later if they change. */
  offer_sig: string;
}
export interface Catalogue {
  at: string; warehouse_id: string; stock_checked: boolean;
  scale: { prefixes: string[]; item_digits: number; value: "weight" | "price" } | null;
  products: KeptProduct[];
  /** The server's clock less this device's at the sync, in ms: a till's clock is often wrong. */
  clock_off?: number;
}

const PAGE = 40;
const key = (warehouseId: string) => deviceKey(`till:${warehouseId}`);
const syncedKey = (warehouseId: string, userId: string) => `${SYNCED_KEY}${userId}|${warehouseId}`;
let loaded: { key: string; catalogue: Catalogue } | null = null;

export async function syncCatalogue(warehouseId: string): Promise<Catalogue> {
  const asked = Date.now();
  const catalogue = await api.get<Catalogue>("/pos/offline", { warehouse_id: warehouseId }, { timeoutMs: 30_000 });
  catalogue.clock_off = Date.parse(catalogue.at) - Math.round((asked + Date.now()) / 2);
  noteConnection(true);
  loaded = { key: key(warehouseId), catalogue };
  await kvSet(loaded.key, catalogue);
  const seller = useAuth.getState().user?.id;
  if (seller) await kvSet(syncedKey(warehouseId, seller), catalogue.at);
  return catalogue;
}

/** When this device last synced as that cashier's till: what the server keeps as `till_seen_at` of their shift. */
export const syncedHere = (warehouseId: string, cashierId: string) =>
  kvGet<string>(syncedKey(warehouseId, cashierId)).then((at) => at ?? null, () => null);

/** null when the branch's products were never kept here. Throws when the device doesn't answer: they may be. */
export async function readCatalogue(warehouseId: string): Promise<Catalogue | null> {
  if (loaded?.key === key(warehouseId)) return loaded.catalogue;
  const catalogue = await kvGet<Catalogue>(key(warehouseId));
  if (catalogue) loaded = { key: key(warehouseId), catalogue };
  return catalogue ?? null;
}
export const keptCatalogue = (warehouseId: string) => readCatalogue(warehouseId).catch(() => null);

const FRESH_MS = 5000;
/** What is kept, asked for again when that was more than a few seconds ago and the server can be reached. */
export async function freshCatalogue(warehouseId: string): Promise<Catalogue | null> {
  const kept = await keptCatalogue(warehouseId);
  if (!isReachable() || (kept && Date.parse(tillTime(kept)) - Date.parse(kept.at) < FRESH_MS)) return kept;
  return syncCatalogue(warehouseId).catch(() => keptCatalogue(warehouseId));
}

/** The time now by the server's clock, as of the last sync. */
export const tillTime = (c: Catalogue | null) => new Date(Date.now() + (c?.clock_off ?? 0)).toISOString();

/** What the branch can sell of a product less what was sold since on this device and not sent yet; null
 * when its stock isn't tracked. */
export function availableQty(p: KeptProduct, warehouseId: string, queue: QueuedSale[]): Decimal | null {
  if (!p.tracked) return null;
  let left = D(p.current_qty);
  for (const s of queue) {
    if (s.payload.warehouse_id !== warehouseId || s.status !== "waiting") continue;
    for (const i of s.payload.items as { product_id: string; qty: string }[]) if (i.product_id === p.id) left = left.minus(i.qty);
  }
  return left;
}

/** As the server searches: name, code, barcode, or any of the activity's fields. The first of them, and how many there are. */
export function searchKept(c: Catalogue, search: string): { items: KeptProduct[]; total: number } {
  const q = search.trim().toLowerCase();
  const hit = (v: unknown) => typeof v === "string" && v.toLowerCase().includes(q);
  const found = q ? c.products.filter((p) => hit(p.name) || hit(p.code) || hit(p.barcode) || (p.extra && hit(JSON.stringify(p.extra)))) : c.products;
  return { items: found.slice(0, PAGE), total: found.length };
}

function ean13(code: string): boolean {
  if (!/^\d{13}$/.test(code)) return false;
  const sum = [...code.slice(0, 12)].reduce((s, d, i) => s + Number(d) * (i % 2 ? 3 : 1), 0);
  return (10 - (sum % 10)) % 10 === Number(code[12]);
}

/** A scanned code: a barcode adds one; a scale label adds its weight (the retail variant's rule,
 * activities/retail/variants/pos/hooks.py). */
export function scanKept(c: Catalogue, raw: string): { product: KeptProduct; qty: string } | null {
  const code = raw.trim();
  const exact = c.products.find((p) => p.barcode === code) ?? c.products.find((p) => p.barcodes.includes(code));
  if (exact) return { product: exact, qty: "1" };
  const s = c.scale;
  if (!s || !ean13(code) || !s.prefixes.some((x) => code.startsWith(x))) return null;
  const item = code.slice(2, 2 + s.item_digits);
  const value = code.slice(2 + s.item_digits, 12);
  const product = c.products.find((p) => [item, item.replace(/^0+/, "") || "0"].includes(String(p.extra?.scale_code ?? "")));
  if (!product) return null;
  const price = D(product.retail_price);
  const qty = s.value === "price"
    ? (price.gt(0) ? D(value).div(100).div(price) : D(0)).toDecimalPlaces(3, Decimal.ROUND_HALF_UP)
    : D(value).div(1000);
  return qty.gt(0) ? { product, qty: qty.toString() } : null;
}

/** The signed offer a saved line carries when it was sold at the kept price. */
export function offerFor(c: Catalogue | null, productId: string) {
  const p = c?.products.find((x) => x.id === productId);
  return p && c ? { at: c.at, retail: p.retail_price, wholesale: p.wholesale_price, sig: p.offer_sig } : undefined;
}

export const NO_PRICE = "«{name}» لسه من غير سعر، فما ينفعش يتباع. اطلب من المدير يحط له سعر، وهيتباع أول ما الاتصال يرجع.";

interface SoldLine { product: { id: string; name: string }; qty: Decimal.Value; price?: string }

/** The products a sale charges nothing for: 0 is a price nobody set, and the server refuses it. The
 * sale says what is charged; without it, a product with no kept price and none typed. */
function unpriced(c: Catalogue | null, lines: SoldLine[], sale?: SalePayload): string[] {
  const charged = new Map(((sale?.items ?? []) as { product_id: string; unit_price: string | number }[]).map((i) => [i.product_id, i.unit_price]));
  return lines.filter(({ product, price }) => {
    const paid = charged.get(product.id);
    if (paid !== undefined) return D(paid).lte(0);
    const p = c?.products.find((x) => x.id === product.id);
    return !!p && D(p.retail_price).lte(0) && D(p.wholesale_price).lte(0) && !(Number(price) > 0);
  }).map((l) => l.product.name);
}

/** The first line that asks for more than can be sold here; null where the server lets this seller go below the stock. */
export function shortOf(c: Catalogue | null, lines: SoldLine[], queue: QueuedSale[]) {
  if (!c?.stock_checked) return null;
  for (const l of lines) {
    const p = c.products.find((x) => x.id === l.product.id), left = p ? availableQty(p, c.warehouse_id, queue) : null;
    if (left && left.lt(l.qty)) return { id: l.product.id, name: l.product.name, left, available: stockWords(left, p!.unit, p!, useI18nStore.getState().locale === "en") };
  }
  return null;
}

/** What the server would refuse, said while the customer is still there; null when the sale can be
 * saved. Only for a sale that was never sent: once a request has gone, the server decides. A product
 * with no price is thrown as the server's own refusal is. */
export function refusal(c: Catalogue | null, lines: SoldLine[], queue: QueuedSale[], sale?: SalePayload):
  { name: string; available: string } | null {
  const free = unpriced(c, lines, sale);
  if (free.length) throw new ApiError(400, erpFormat(useI18nStore.getState().locale, NO_PRICE, { name: free.join("» و«") }));
  const short = shortOf(c, lines, queue);
  return short && { name: short.name, available: short.available };
}
