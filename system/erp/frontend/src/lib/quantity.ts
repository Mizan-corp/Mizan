// «1,500» of what is weighed: a kilo and a half, or fifteen hundred? It is asked, never guessed.
import type Decimal from "decimal.js";
import { D, latinDigits, readAmount } from "@/lib/format";

/** A unit as written by different people: «كيلو جرام» and «كيلوجرام», «م²» and «م2». */
export const normalUnit = (unit: string): string => unit.trim().toLowerCase()
  .replace(/[\u064B-\u0652\u0640.\s]/g, "").replace(/[أإآ]/g, "ا").replace(/ة/g, "ه").replace(/²/g, "2").replace(/³/g, "3");

const WEIGHTS = new Set(["كيلو", "كيلوجرام", "كيلوغرام", "كجم", "كغم", "كغ", "ك", "جرام", "غرام", "جم", "غ", "طن",
  "kg", "kilo", "kilogram", "kilograms", "g", "gm", "gram", "grams", "ton", "tonne"].map(normalUnit));
export const isWeight = (unit: string | null | undefined): boolean => WEIGHTS.has(normalUnit(unit ?? ""));

/** Both readings of a number whose comma may be the decimal point or group the thousands, the smaller first; null when
 * there is only one ("0,500", "1,50", "1,500.5", "1500"). */
export function twoReadings(typed: string): [string, string] | null {
  const m = /^([1-9]\d{0,2}),(\d{3})$/.exec(latinDigits(typed.replace(/٬/g, ",")).replace(/\s/g, ""));
  return m && [D(`${m[1]}.${m[2]}`).toString(), `${m[1]}${m[2]}`];
}

/** Whether a quantity typed in this unit has to be asked about (TwoReadings under its box). */
export const readsTwoWays = (typed: string, unit: string | null | undefined): boolean => isWeight(unit) && !!twoReadings(typed);

/** A quantity typed in a unit, up to three decimals; null when it can't be read, or reads two ways. */
export const readQuantity = (typed: string, unit: string | null | undefined): Decimal | null =>
  readsTwoWays(typed, unit) ? null : readAmount(typed);

/** Something is typed that isn't a quantity yet: a «1,500» nobody has answered, or a slip. */
export const unread = (typed: string, unit: string | null | undefined): boolean => !!typed.trim() && !readQuantity(typed, unit);

/** What was typed with `by` more (or less, never below none). What isn't a quantity yet stays as typed: adding one to it
 * would throw away what the person meant. */
export const stepped = (typed: string, unit: string | null | undefined, by: number): string => {
  if (unread(typed, unit)) return typed;
  const n = (readQuantity(typed, unit) ?? D(0)).plus(by);
  return (n.lt(0) ? D(0) : n).toString();
};
