import Decimal from "decimal.js";
import { UNITS } from "@/lib/units";

/** The name of a unit, beside `n` of it: on an English screen or paper Mizan's own are in English (catalog/units.json, which the server's
 * papers read too: printing/sheet.py, `unit`); the shop's own stay as typed. */
export function unitName(typed: string | null | undefined, en: boolean, n: Decimal.Value = 2): string {
  const said = (typed ?? "").trim(), unit = said === "Piece" ? "قطعة" : said; // what the English form gives a new product
  return (en && UNITS[unit]?.en?.[new Decimal(n).eq(1) ? 0 : 1]) || said;
}
