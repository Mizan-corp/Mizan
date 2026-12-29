import { readAmount, readSignedAmount } from "@/lib/format";

/** What every box says of an amount it can't read. */
export const UNREAD_AMOUNT = "اكتبه بالأرقام، 33.50 مثلًا.";

export interface AmountRule {
  /** Decimals allowed; 2 unless said. 0: a whole number (a count, minutes, days). */
  places?: number;
  /** A minus is allowed. */
  minus?: boolean;
  /** 0 isn't an answer here. */
  positive?: boolean;
  /** The least and the most it may be, both said together. */
  min?: number;
  max?: number;
}

/** What is wrong with an amount as typed, in plain words (a key of amountStrings, which may name {min} and {max}); null when it can be
 * read, or is empty. */
export function amountProblem(raw: string, { places = 2, minus = false, positive = false, min, max }: AmountRule = {}): string | null {
  if (!raw.trim()) return null;
  const read = minus ? readSignedAmount(raw, places) : readAmount(raw, places);
  if (read) {
    if ((min !== undefined && read.lt(min)) || (max !== undefined && read.gt(max))) return max === undefined ? "أقل رقم هنا {min}." : "اكتب رقم من {min} لـ {max}.";
    return positive && !read.gt(0) ? "اكتب رقم أكبر من صفر." : null;
  }
  const loose = readSignedAmount(raw, 20);
  if (loose?.isNegative() && !minus) return "ما ينفعش يكون بالسالب.";
  if (places === 0) return "اكتب رقم صحيح من غير كسور، 5 مثلًا.";
  if (loose && places === 2) return "بعد العلامة رقمين بالكتير، 33.50 مثلًا.";
  return UNREAD_AMOUNT;
}
