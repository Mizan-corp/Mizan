// Inventory: logic the screens share, kept free of React so it is tested on its own.
import Decimal from "decimal.js";
import { D, readAmount } from "@/lib/format";
import { countForm } from "@app/lib/countForm";
import { readQuantity, readsTwoWays } from "@app/lib/quantity";
import type { Category, CollectionItem, Subcategory, LowStockRow } from "./api";

export { readAmount };
export { parseNumber } from "@/lib/format";

/** How each stock movement reads, and whether it brings stock in. */
export const MOVEMENT_LABEL: Record<string, { label: string; inbound: boolean }> = {
  opening_stock: { label: "رصيد افتتاحي", inbound: true },
  purchase: { label: "استلام مشتريات", inbound: true },
  return_in: { label: "مرتجع مبيعات", inbound: true },
  adjustment_in: { label: "تسوية بالزيادة", inbound: true },
  transfer_in: { label: "تحويل وارد", inbound: true },
  sale: { label: "بيع", inbound: false },
  damage: { label: "تالف", inbound: false },
  adjustment_out: { label: "تسوية بالنقص", inbound: false },
  transfer_out: { label: "تحويل صادر", inbound: false },
  return_out: { label: "مرتجع للمورد", inbound: false },
};

export function movementLabel(type: string): { label: string; inbound: boolean } {
  return MOVEMENT_LABEL[type] ?? { label: type, inbound: true };
}

/** What the server writes by itself: on what left while the balance didn't have it (stock.py UNCOUNTED_NOTE), and
 *  on one product counted with no reason typed (counting.py). */
const OWN_NOTES = ["خرج من غير ما يكون محسوب في الجرد", "أول جرد", "جرد"];

/** What a movement of a transfer was, by its `ref_type` (backend: inventory/transfers/service.py, operations/service.py). */
const OF_TRANSFER: Record<string, string> = {
  dispatch: "تحويل {n}", dispatch_cancel: "تحويل {n}: اتلغى", transfer_back: "تحويل {n}: رجعت", transfer_lost: "تحويل {n}: ضاعت أو اتكسرت",
  transfer_first_count: "تحويل {n}: كانت محسوبة في الجرد", transfer_counted: "تحويل {n}: كانت محسوبة في الجرد",
};

/** The word before a document's number stays on its line. */
const together = (text: string, number: string): string => text.replace(` ${number}`, `\u00a0${number}`);

/** What a person put in a transfer's movement: the note as typed, or what follows the server's own words in it. */
function ofPerson(note: string, ref: string, tf: (s: string, values: Record<string, string | number>) => string): string {
  const after = (mark: string) => note.split(mark).slice(1).join(mark);
  if (ref === "dispatch_cancel") return after(" — ");
  if (ref === "transfer_lost") return after("، المسؤول: ") && tf("المسؤول: {who}", { who: `\u2068${after("، المسؤول: ")}\u2069` });
  if (ref !== "dispatch" && ref !== "transfer_back") return "";
  const asked = /^صرف طلب المخزون (\S+)$/.exec(note); // written until requests were named on the transfer itself
  return asked ? together(tf("للطلب {n}", { n: asked[1] }), asked[1]) : note;
}

/** A movement's note: Mizan's own words in the reader's language (its number first: a phone cuts the rest), and what someone typed as they typed it. */
export function movementNote(m: { note?: string | null; ref_type?: string | null; stocktake_number?: number | null; transfer_number?: string | null },
  { t, tf }: { t: (s: string) => string; tf: (s: string, values: Record<string, string | number>) => string }): string {
  if (m.stocktake_number) return tf(m.ref_type === "stocktake_late" ? "جرد رقم {n} (وصل متأخر)" : "جرد رقم {n}", { n: m.stocktake_number });
  if (m.transfer_number && m.ref_type && OF_TRANSFER[m.ref_type])
    return [together(tf(OF_TRANSFER[m.ref_type], { n: m.transfer_number }), m.transfer_number), ofPerson(m.note ?? "", m.ref_type, tf)].filter(Boolean).join(" · ");
  return m.note && OWN_NOTES.includes(m.note) ? t(m.note) : m.note ?? "";
}

/** The signed quantity of a movement: positive in, negative out. */
export function signedQty(type: string, qty: string | number): Decimal {
  const q = D(qty);
  return movementLabel(type).inbound ? q : q.neg();
}

/** Stock entered by hand: a count of what is on the shelf, and the movements the server takes (it refuses
 *  the others), with what each means for the books. */
export const HAND_MOVEMENTS = [
  { type: "count", label: "عدّ صنف واحد", hint: "اكتب الموجود على الرف دلوقتي. أول جرد بيبقى رصيد افتتاحي بالتكلفة، واللي بعده بيعدّل الرصيد المسجل." },
  { type: "adjustment_in", label: "تسوية بالزيادة", hint: "وُجدت كمية زائدة في الجرد: تدخل المخزن وتُسجَّل ربح تسوية." },
  { type: "adjustment_out", label: "تسوية بالنقص", hint: "عجز في الجرد: تخرج من المخزن وتُسجَّل خسارة مخزون." },
  { type: "damage", label: "تالف", hint: "بضاعة تالفة أو منتهية: تخرج من المخزن وتُسجَّل خسارة مخزون." },
  { type: "opening_stock", label: "رصيد افتتاحي", hint: "ما كان في المخزن عند بدء العمل على ميزان (صلاحية الرصيد الافتتاحي)." },
] as const;

export type HandMovement = (typeof HAND_MOVEMENTS)[number]["type"];

/** What a hand movement still lacks before it can be sent (Arabic, empty when ready). */
export function handMovementIssues(m: { type: HandMovement; product_id: string; warehouse_id: string; qty: string; unit?: string; unit_cost: string; note: string }): string[] {
  const out: string[] = [];
  if (!m.product_id) out.push("اختر الصنف");
  if (!m.warehouse_id) out.push("اختر المخزن");
  const q = readQuantity(m.qty, m.unit);
  if (readsTwoWays(m.qty, m.unit)) out.push("اختار الكمية");
  else if (m.type === "count" ? !q : !q || q.lte(0)) out.push(m.type === "count" ? "اكتب الموجود (0 لو مفيش)" : "أدخل كمية أكبر من صفر");
  if (m.unit_cost.trim() && readAmount(m.unit_cost, 2) === null) out.push("تكلفة الوحدة غير صحيحة");
  if ((m.type === "damage" || m.type === "adjustment_out") && !m.note.trim()) out.push("اكتب السبب");
  return out;
}

export interface CategoryGroup { category: Category; subcategories: Subcategory[] }

/** Categories in order, each with its subcategories (for grouped pickers and the categories screen). */
export function groupSubcategories(categories: Category[], subcategories: Subcategory[]): CategoryGroup[] {
  return categories.map((category) => ({
    category,
    subcategories: subcategories.filter((s) => s.category_id === category.id),
  }));
}

/** The subcategories of one category: the product form's second picker, limited to the category the
 *  product is filed under. Empty before a category is chosen, and for a category with no children -
 *  a plain-category catalogue files products on the category alone. */
export function subcategoriesOf(subcategories: Subcategory[], categoryId: string): Subcategory[] {
  if (!categoryId) return [];
  return subcategories.filter((s) => s.category_id === categoryId);
}

/** What one collection's items cost (each at its average cost, as stock is valued, × its quantity);
 *  null when a cost is hidden from the user (or unknown), so no partial figure is shown. */
export function componentsCost(items: CollectionItem[] | null | undefined): Decimal | null {
  let sum = D(0);
  for (const i of items ?? []) {
    if (i.avg_cost === null || i.avg_cost === undefined) return null;
    sum = sum.plus(D(i.qty).times(D(i.avg_cost)));
  }
  return sum;
}

/** A stored picture's address for an <img>: relative uploads are served by the API. */
export function imageSrc(url: string | null | undefined, apiUrl: (path: string) => string): string | null {
  if (!url) return null;
  return /^https?:\/\//.test(url) ? url : apiUrl(url);
}

/** The same marks as the server's address_key.MARKS. */
const MARKS = /[\u0300-\u036f\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06dc\u06df-\u06e4\u06e7\u06e8\u06ea-\u06ed\u200c-\u200f\u202a-\u202e\u2060\u2066-\u2069\ufeff]/g;

/** A product page's public address segment, normalized the way the server saves and resolves it
 *  (services/address_key.py): marks on a letter (a shadda) dropped, lowercase, letters and digits
 *  only with Arabic kept, one dash between words, at most 120 characters. "" when nothing is left. */
export function publicAddressKey(value: string | null | undefined): string {
  const text = (value ?? "").normalize("NFKC").replace(MARKS, "").trim().toLowerCase();
  return text.replace(/[^0-9a-z\u0621-\u064a]+/g, "-").replace(/^-+|-+$/g, "")
    .replace(/-{2,}/g, "-").slice(0, 120).replace(/^-+|-+$/g, "");
}

export type StockStatus = "in_stock" | "low_stock" | "out_of_stock" | "out_here" | "low_here" | "uncounted" | "never_count" | "service";

/** A product's stock mark in a branch: what the server says of it (`row`, from /stock/low-stock), so every
 * screen shows the same. A service has no stock, and what the branch hasn't counted isn't known: neither
 * is ever low or out. */
export function stockStatus(product: { kind?: string | null; never_count?: boolean | null }, counted: boolean, row: LowStockRow | undefined): StockStatus {
  if (product.kind === "service") return "service";
  if (!counted) return product.never_count ? "never_count" : "uncounted";
  if (!row) return "in_stock";
  if (row.state !== "low") return row.state;
  return Number(row.total_qty) <= 0 ? "out_of_stock" : "low_stock";
}

/** What one unit cost, as the ledger values it: the average of what was received, or the cost written on the
 *  product before any receipt with a cost. Null: no cost is known, which isn't zero (screens show «—»). */
export function unitCost(p: { avg_cost?: string | null; cost_price?: string | null }): number | null {
  return Number(p.avg_cost) || Number(p.cost_price) || null;
}

/** How a product with no known quantity reads. */
export const NO_QUANTITY: Record<"uncounted" | "never_count" | "service", string> = {
  uncounted: "لسه ما اتجردش", never_count: "ما بيتعدّش", service: "خدمة",
};

/** Sentences that count products: Arabic has a form for one, two, three to ten, and more. */
const COUNTED = {
  selected: { ar: ["تم تحديد صنف واحد", "تم تحديد صنفين", "تم تحديد {n} أصناف", "تم تحديد {n} صنف"], en: ["1 selected", "{n} selected"] },
  active: { ar: ["صنف واحد نشط", "صنفين نشطين", "{n} أصناف نشطة", "{n} صنف نشط"], en: ["1 active product", "{n} active products"] },
  counted: { ar: ["صنف واحد اتجرد", "صنفين اتجردوا", "{n} أصناف اتجردت", "{n} صنف اتجرد"], en: ["1 product counted", "{n} products counted"] },
  reorder: { ar: ["اتغيّر حد الطلب لصنف واحد", "اتغيّر حد الطلب لصنفين", "اتغيّر حد الطلب لـ{n} أصناف", "اتغيّر حد الطلب لـ{n} صنف"], en: ["Reorder point set for 1 product", "Reorder point set for {n} products"] },
};
export function productsText(n: number, what: keyof typeof COUNTED, en: boolean): string {
  const { ar, en: english } = COUNTED[what];
  return (en ? english[n === 1 ? 0 : 1] : ar[countForm(n)]).replace("{n}", String(n));
}
