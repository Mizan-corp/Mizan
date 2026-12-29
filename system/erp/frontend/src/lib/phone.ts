// A phone the team types for a customer, checked as the server checks it (settings/countries/phone.py, callable_number).

/** The country's rule, as the server sends it. `wrong`: what to say about a number nobody can call. */
export interface PhoneRule { cc: string; trunk: string; length: number; starts: string[]; wrong: { ar: string; en: string } }

const digitsOf = (text: string) =>
  text.replace(/[٠-٩]/g, (c) => String(c.charCodeAt(0) - 0x660)).replace(/[۰-۹]/g, (c) => String(c.charCodeAt(0) - 0x6f0)).replace(/\D/g, "");

/** The number as it is kept, or null when nobody could call it: letters, too few or too many digits, or a mobile of the
 * country with a digit missing. `landline`: WhatsApp can't open it. `odd`: it starts as the country's mobiles do and is
 * none of them (0190000003), so more likely a slip than one of the few landlines written that way (013, Benha). */
export function callableNumber(typed: string, rule: PhoneRule): { number: string; landline: boolean; odd?: boolean } | null {
  const text = typed.trim();
  if (!/^\+?[\d٠-٩۰-۹\s().-]+$/.test(text)) return null;
  let digits = digitsOf(text);
  const abroad = text.startsWith("+") || digits.startsWith("00");
  if (digits.startsWith("00")) digits = digits.slice(2);
  const { cc, trunk, length, starts } = rule;
  const home = digits.length === cc.length + length && digits.startsWith(cc) ? digits.slice(cc.length)
    : digits.length === trunk.length + length && digits.startsWith(trunk) ? digits.slice(trunk.length)
      : digits.length === length ? digits : "";
  if (home && starts.some((s) => home.startsWith(s))) return { number: trunk + home, landline: false };
  const local = !abroad || digits.startsWith(cc);
  const prefix = abroad ? cc : trunk;
  const national = digits.startsWith(prefix) ? digits.slice(prefix.length) : digits;
  if (local && starts.some((s) => national.startsWith(s))) return null;
  if (digits.length < (abroad ? 8 : 7) || digits.length > 15) return null;
  return { number: abroad ? `+${digits}` : digits, landline: local, odd: local && starts.some((s) => s[0] === national[0]) };
}
