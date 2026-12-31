// How a quantity in a product's own unit is said, and what of it can't be sold: «8 علب، و3 علب صلاحيتها منتهية». The
// server's words are the same in Arabic (app/framework/units.py); tests/unit_words.json holds both to it.
import type Decimal from "decimal.js";
import { D, qty as fq } from "@/lib/format";
import { UNITS } from "@/lib/units";
import { countForm } from "./countForm";
import { unitName } from "./unitName";

/** What a branch has of a product and can't sell. `needs_date_qty`: of a controlled medicine, with no batch number and date written yet. */
export interface NotForSale { expired_qty?: string | number | null; held_qty?: string | number | null; needs_date_qty?: string | number | null }

// One (feminine, masculine), two, more.
const CANNOT = {
  expired_qty: ["صلاحيتها منتهية", "صلاحيته منتهية", "صلاحيتهم منتهية", "صلاحيتها منتهية"],
  held_qty: ["محجوزة", "محجوز", "محجوزين", "محجوزة"],
  needs_date_qty: ["محتاجة رقم تشغيلة وتاريخ صلاحية", "محتاج رقم تشغيلة وتاريخ صلاحية", "محتاجين رقم تشغيلة وتاريخ صلاحية", "محتاجة رقم تشغيلة وتاريخ صلاحية"],
} as const;

const formOf = (n: Decimal, unit: string) => (UNITS[unit]?.two && n.isInteger() ? countForm(n.toNumber()) : 3);

/** A unit the shop made up with a number in it is kept apart from the count: «30 × كرتونة 24», not «30 24 كرتونة». */
export const standsApart = (unit: string): boolean => !UNITS[unit.trim()] && /\p{Nd}/u.test(unit);
const beside = (unit: string): string => (standsApart(unit) ? ` × \u2068${unit}\u2069` : ` ${unit}`);

/** «علبة واحدة»، «علبتين»، «8 علب»، «11 علبة»; `the`: «العلبة»، «العلبتين»، «الـ8 علب». A unit nobody listed stays as
 * the shop typed it; «عدد» is no unit to say. */
export function inUnits(n: Decimal, typed: string, the = false): string {
  const unit = typed.trim(), form = formOf(n, unit);
  if (form === 0) return the ? `ال${unit}` : `${unit} ${unit.endsWith("ة") ? "واحدة" : "واحد"}`;
  if (form === 1) return `${the ? "ال" : ""}${UNITS[unit]!.two}`;
  return `${the ? "الـ" : ""}${fq(n)}${unit === "عدد" ? "" : beside(form === 2 ? UNITS[unit]!.few! : unit)}`;
}

const EN = { expired_qty: "expired", held_qty: "on hold", needs_date_qty: "with no batch number or expiry date yet" } as const;

/** All that the branch has of it can't be sold: it can't go on a bill. Out of stock is another matter. */
export const nothingToSell = (left: string | number | null | undefined, p: NotForSale): boolean =>
  left != null && D(left).lte(0) && (D(p.expired_qty).gt(0) || D(p.held_qty).gt(0) || D(p.needs_date_qty).gt(0));

/** The same on a screen in either language: «8 علب»، "8 boxes". */
export const quantity = (n: Decimal, unit: string, en: boolean): string =>
  (en ? `${fq(n)}${unit.trim() === "عدد" ? "" : beside(unitName(unit, en, n))}` : inUnits(n, unit));

/** What a branch has of a product and can't sell: «3 علب صلاحيتها منتهية، وعلبتين محجوزين»; "" when nothing. `the`: it's all there is. */
export function cannotSell(unit: string, p: NotForSale, en: boolean, the = false): string {
  const cut = (["expired_qty", "held_qty", "needs_date_qty"] as const).map((why) => ({ why, n: D(p[why]) })).filter((x) => x.n.gt(0));
  if (en) return cut.map((x) => `${fq(x.n)} ${EN[x.why]}`).join(", and ");
  return cut.map(({ why, n }) => {
    const form = formOf(n, unit.trim());
    return `${inUnits(n, unit, the)} ${CANNOT[why][form === 0 ? (unit.trim().endsWith("ة") ? 0 : 1) : form === 1 ? 2 : 3]}`;
  }).join("، و");
}

/** What a branch can sell of a product and what it has beside that. With its `name`, a sentence of its own. */
export function stockWords(left: Decimal, unit: string, p: NotForSale, en: boolean, name?: string): string {
  const none = left.lte(0), cut = cannotSell(unit, p, en, none), has = quantity(left.lt(0) ? D(0) : left, unit, en);
  if (en) {
    if (none && cut) return `${name ? `None of “${name}”` : "none of it"} can be sold in this branch: ${cut}`;
    return `${name ? `“${name}” available in this branch` : "available"}: ${[has, cut].filter(Boolean).join(", and ")}`;
  }
  if (none && cut) return `${name ? `«${name}» ` : ""}مفيش منه حاجة تتباع في الفرع ده: ${cut}`;
  return `المتاح ${name ? `من «${name}» في الفرع ده: ` : ""}${[has, cut].filter(Boolean).join("، و")}`;
}
