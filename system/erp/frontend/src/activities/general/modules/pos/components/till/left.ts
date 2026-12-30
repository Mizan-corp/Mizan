import { D, qty as fq } from "@/lib/format";
import type { useErpText } from "@app/lib/erpStrings";
import { cannotSell, quantity } from "@app/lib/unitWords";
import type { Product } from "../../hooks/useTill";
import "../../tillStrings";

/** What the branch has left of a product, and beside it what it can't sell: «المتاح 8 علب، و3 علب صلاحيتها منتهية». `found`: in the
 * list of what was looked for; `line`: on a line that asks for more than that; else under the keypad. "" when it isn't known. */
export function leftText(p: Product, { t, tf, en }: ReturnType<typeof useErpText>, where?: "found" | "line"): string {
  if (p.current_qty == null) return "";
  const left = D(p.current_qty), cut = cannotSell(p.unit, p, en, left.lte(0));
  if (left.lte(0)) return !cut ? t(where === "found" ? "خلصان" : "خلصان من الفرع ده") : where === "found" ? cut : tf("مفيش منه حاجة تتباع في الفرع ده: {n}", { n: cut });
  if (where === "line" && !cut) return tf("المتاح {n} بس", { n: fq(left) });
  // The number comes first in the screen's own direction, whatever script the shop typed the unit in.
  const n = `${en ? "\u2066" : "\u2067"}${quantity(left, p.unit, en)}\u2069`, say = tf(where === "found" ? "متاح {n}" : "المتاح {n}", { n });
  return cut ? tf("{left}، و{cut}", { left: say, cut }) : say;
}
