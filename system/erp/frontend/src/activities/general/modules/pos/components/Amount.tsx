import type Decimal from "decimal.js";

import { money } from "@/lib/format";

/** An amount to read from a step away: the pounds are what is read, the piastres are smaller. */
export function Amount({ v, className = "" }: { v: Decimal | string; className?: string }) {
  const [whole, piastres] = money(v).split(".");
  return <bdi dir="ltr" className={`num font-bold ${className}`}>{whole}<span className="text-[max(.72em,12px)] opacity-80">.{piastres}</span></bdi>;
}
