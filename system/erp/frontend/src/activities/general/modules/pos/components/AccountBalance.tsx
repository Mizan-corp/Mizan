import type Decimal from "decimal.js";
import { cn } from "@/lib/utils";
import { moneyEGP } from "@/lib/format";
import { inCredit } from "@app/lib/customerBalance";
import { useErpText } from "@app/lib/erpStrings";

/** A customer's balance beside its label: the amount he owes, or what he has left with the shop in words. */
export function AccountBalance({ value, className }: { value: string | number | Decimal; className?: string }) {
  const { tf } = useErpText();
  const credit = inCredit(value, tf);
  return <span className={cn("font-bold", !credit && "num font-mono", className)}>{credit ?? moneyEGP(value)}</span>;
}
