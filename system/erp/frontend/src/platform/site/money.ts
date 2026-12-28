// Money on the site's screens, written as the shop writes it: the twin of the server's money.format
// (app/platform/settings/countries/money.py, E1-03). Thousands grouped with Latin digits, a whole
// amount without ".00", the currency named in the screen's language. It reads the API's exact
// decimal text ("265.00") as text, never through a float, so nothing is rounded (sf5). No imports:
// the Simple Studio's own bundle uses it too.
export type MoneyLang = 'ar' | 'en';

// The Arabic short names the server writes: Egypt's profile, then its names for other currencies.
const ARABIC: Record<string, string> = {
  EGP: 'ج.م', SAR: 'ر.س', AED: 'د.إ', KWD: 'د.ك', QAR: 'ر.ق', BHD: 'د.ب', OMR: 'ر.ع', JOD: 'د.أ',
  USD: 'دولار', EUR: 'يورو', GBP: 'جنيه إسترليني',
};

function decimalText(amount: string | number | null | undefined): string | null {
  if (amount === null || amount === undefined) return null;
  if (typeof amount === 'number') return Number.isFinite(amount) ? amount.toFixed(2) : null;
  const text = amount.trim();
  return /^-?\d+(\.\d+)?$/.test(text) ? text : null;
}

/** «265 ج.م», "265.50 EGP", "1,855.10 EGP"; "" when there is no amount. */
export function moneyText(amount: string | number | null | undefined, lang: MoneyLang, currency = 'EGP'): string {
  const text = decimalText(amount);
  if (text === null) return '';
  const negative = text.startsWith('-');
  const [whole, fraction = ''] = (negative ? text.slice(1) : text).split('.');
  const cents = fraction.padEnd(2, '0');
  const grouped = whole.replace(/^0+(?=\d)/, '').replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  const digits = /^0+$/.test(cents) ? grouped : `${grouped}.${cents}`;
  const code = currency.toUpperCase();
  const sign = negative && /[1-9]/.test(whole + cents) ? '-' : '';
  // The isolate keeps the sign on the number's left, beside «ج.م» too.
  return `${sign ? `\u2066${sign}${digits}\u2069` : digits} ${lang === 'ar' ? (ARABIC[code] ?? code) : code}`;
}
