// How a quantity in a product's own unit is said, and what of it can't be sold: «8 علب، و3 علب صلاحيتها منتهية». The
// server's words are the same in Arabic (app/framework/units.py); tests/unit_words.json holds both to it.
import type Decimal from "decimal.js";
import { D, qty as fq } from "@/lib/format";
import { UNITS } from "@/lib/units";
import { countForm } from "./countForm";

/** What a branch has of a product and can't sell. */
export interface NotForSale { expired_qty?: string | number | null; held_qty?: string | number | null }

// One (feminine, masculine), two, more.
const CANNOT = {
  expired_qty: ["صلاحيتها منتهية", "صلاحيته منتهية", "صلاحيتهم منتهية", "صلاحيتها منتهية"],
  held_qty: ["محجوزة", "محجوز", "محجوزين", "محجوزة"],
} as const;

const formOf = (n: Decimal, unit: string) => (UNITS[unit] && n.isInteger() ? countForm(n.toNumber()) : 3);

/** «علبة واحدة»، «علبتين»، «8 علب»، «11 علبة»; `the`: «العلبة»، «العلبتين»، «الـ8 علب». A unit nobody listed stays as
 * the shop typed it; «عدد» is no unit to say. */
export function inUnits(n: Decimal, typed: string, the = false): string {
  const unit = typed.trim(), form = formOf(n, unit);
  if (form === 0) return the ? `ال${unit}` : `${unit} ${unit.endsWith("ة") ? "واحدة" : "واحد"}`;
  if (form === 1) return `${the ? "ال" : ""}${UNITS[unit]!.two}`;
  return `${the ? "الـ" : ""}${fq(n)}${unit === "عدد" ? "" : ` ${form === 2 ? UNITS[unit]!.few : unit}`}`;
}

/** All that the branch has of it is expired or on hold: it can't go on a bill. Out of stock is another matter. */
export const nothingToSell = (left: string | number | null | undefined, p: NotForSale): boolean =>
  left != null && D(left).lte(0) && (D(p.expired_qty).gt(0) || D(p.held_qty).gt(0));

/** What a branch can sell of a product and what it has beside that. With its `name`, a sentence of its own. */
export function stockWords(left: Decimal, unit: string, p: NotForSale, en: boolean, name?: string): string {
  const cut = (["expired_qty", "held_qty"] as const).map((why) => ({ why, n: D(p[why]) })).filter((x) => x.n.gt(0));
  const none = left.lte(0) && cut.length > 0;
  if (en) {
    const apart = cut.map((x) => `${fq(x.n)} ${x.why === "expired_qty" ? "expired" : "on hold"}`);
    if (none) return `${name ? `None of “${name}”` : "none of it"} can be sold in this branch: ${apart.join(", and ")}`;
    const has = [`${fq(left.lt(0) ? 0 : left)}${unit.trim() === "عدد" ? "" : ` ${unit}`}`, ...apart];
    return name ? `“${name}” available in this branch: ${has.join(", and ")}` : `available: ${has.join(", and ")}`;
  }
  const apart = cut.map(({ why, n }) => {
    const form = formOf(n, unit.trim());
    return `${inUnits(n, unit, none)} ${CANNOT[why][form === 0 ? (unit.trim().endsWith("ة") ? 0 : 1) : form === 1 ? 2 : 3]}`;
  });
  if (none) return `${name ? `«${name}» ` : ""}مفيش منه حاجة تتباع في الفرع ده: ${apart.join("، و")}`;
  return [`المتاح ${name ? `من «${name}» في الفرع ده: ` : ""}${inUnits(left.lt(0) ? D(0) : left, unit)}`, ...apart].join("، و");
}
