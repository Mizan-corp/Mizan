import { readAmount, readSignedAmount } from "@/lib/format";

/** What every box says of an amount it can't read. */
export const UNREAD_AMOUNT = "اكتبه بالأرقام، 33.50 مثلًا.";

export interface AmountRule {
  /** Decimals allowed; 2 unless said. */
  places?: number;
  /** A minus is allowed. */
  minus?: boolean;
  /** 0 isn't an answer here. */
  positive?: boolean;
}

/** What is wrong with an amount as typed, in plain words (a key of amountStrings); null when it can be read, or is empty. */
export function amountProblem(raw: string, { places = 2, minus = false, positive = false }: AmountRule = {}): string | null {
  if (!raw.trim()) return null;
  const read = minus ? readSignedAmount(raw, places) : readAmount(raw, places);
  if (read) return positive && !read.gt(0) ? "اكتب رقم أكبر من صفر." : null;
  const loose = readSignedAmount(raw, 20);
  if (loose?.isNegative() && !minus) return "ما ينفعش يكون بالسالب.";
  if (loose && places === 2) return "بعد العلامة رقمين بالكتير، 33.50 مثلًا.";
  return UNREAD_AMOUNT;
}
