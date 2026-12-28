import { qty as fq } from "@/lib/format";
import { useErpText } from "@app/lib/erpStrings";

/** A quantity below zero, in words: more was sold than was counted. */
export function Shortage({ qty }: { qty?: string | number | null }) {
  const { en } = useErpText();
  const by = fq(-Number(qty));
  return <span className="font-medium text-destructive-ink">{en ? `Short by ${by}` : `ناقص ${by}`}</span>;
}
