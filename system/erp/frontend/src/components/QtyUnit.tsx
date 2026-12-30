import { useErpText } from "@app/lib/erpStrings";
import { unitName } from "@app/lib/unitName";
import { standsApart } from "@app/lib/unitWords";

/** «1.5 كجم», «1.5 kg»: the number, then its unit, in the page's language and direction. Inside a `.num`, which is always left to right,
 * an Arabic page showed the unit first. */
export function QtyUnit({ qty, unit, unitClass }: { qty: string; unit: string; unitClass?: string }) {
  const { en } = useErpText();
  return (
    <span dir={en ? "ltr" : "rtl"} className="inline-block whitespace-nowrap">
      <bdi className="num">{qty}</bdi> {standsApart(unit) && "× "}<bdi className={unitClass}>{unitName(unit, en, qty === "1" ? 1 : 2)}</bdi>
    </span>
  );
}
