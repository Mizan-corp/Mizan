import { useErpText } from "@app/lib/erpStrings";

/** «1.5 كجم»: the number, then its unit, in the page's direction. Inside a `.num`, which is always left to right,
 * an Arabic page showed the unit first. */
export function QtyUnit({ qty, unit, unitClass }: { qty: string; unit: string; unitClass?: string }) {
  const { en } = useErpText();
  return (
    <span dir={en ? "ltr" : "rtl"} className="inline-block whitespace-nowrap">
      <bdi className="num">{qty}</bdi> <bdi className={unitClass}>{unit}</bdi>
    </span>
  );
}
