import { date, today } from "@/lib/format";
import { addErpStrings, useErpText } from "@app/lib/erpStrings";

addErpStrings({ "خلصت يوم {day}، هتتسجّل منتهية ومش هتتباع": "Expired on {day}. It is recorded as expired and won’t be sold" });

/** The day before today, where the shop is: what the server never sells. */
export const hasExpired = (expiry: string): boolean => !!expiry && expiry < today();

/** Under an expiry date being typed: it has passed already. Said and not refused, since goods may be received to go back. */
export function ExpiredNote({ id, expiry }: { id: string; expiry: string }) {
  const { tf } = useErpText();
  if (!hasExpired(expiry)) return null;
  return <p id={id} role="alert" className="text-[13px] font-medium text-destructive-ink">{tf("خلصت يوم {day}، هتتسجّل منتهية ومش هتتباع", { day: date(expiry) })}</p>;
}
