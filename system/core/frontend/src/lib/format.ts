import Decimal from "decimal.js";

/** Decimal-safe money arithmetic helpers — never floats. */
export const D = (v: string | number | Decimal | null | undefined): Decimal =>
  new Decimal(v ?? 0);

const ARABIC_DIGITS = "٠١٢٣٤٥٦٧٨٩";
const PERSIAN_DIGITS = "۰۱۲۳۴۵۶۷۸۹";

/** The one reader of numbers typed by hand (an amount, a quantity): Arabic or Persian digits, "٫" or "," as the decimal
 * point. A comma or "٬" that groups thousands is left out ("1,234" is 1234, but "0,500" is half); any other is the
 * decimal point. null when it can't be read: not a number, negative, more than `places` decimals, or empty.
 * What it can't read is never saved as another figure: the box says so (AmountInput). */
export function readAmount(raw: string | null | undefined, places = 3): Decimal | null {
  let s = latinDigits(raw ?? "").replace(/\s/g, "");
  if (/^[1-9]\d{0,2}(,\d{3})+(\.\d*)?$/.test(s)) s = s.replace(/,/g, "");
  else if (/,\d{4}/.test(s)) return null; // "1,8500": 1.85, or a slip in 1,850?
  else s = s.replace(/,/g, ".");
  if (!/^(\d+\.?\d*|\.\d+)$/.test(s)) return null;
  const v = D(s.replace(/\.$/, ""));
  return v.decimalPlaces() > places ? null : v;
}

/** Its old name, which the till (#742) and the clinic (#746) still import. */
export const parseNumber = readAmount;

/** The same where a minus means something: a customer's credit, a drawer that came up short. */
export function readSignedAmount(raw: string | null | undefined, places = 3): Decimal | null {
  const s = (raw ?? "").replace(/[\u200e\u200f\u061c]/g, "").trim().replace(/^[−–]/, "-");
  return s.startsWith("-") ? readAmount(s.slice(1), places)?.neg() ?? null : readAmount(s, places);
}

/** Text typed in a number box with its Arabic or Persian digits and marks as the server reads them; the rest is left as typed. */
export const latinDigits = (raw: string): string => raw
  .replace(/[٠-٩]/g, (c) => String(ARABIC_DIGITS.indexOf(c))).replace(/[۰-۹]/g, (c) => String(PERSIAN_DIGITS.indexOf(c)))
  .replace(/٬/g, ",").replace(/٫/g, ".");

const LOC = "ar-EG-u-nu-latn"; // Arabic locale, Western (Latin) digits — matches spec & tabular-nums
const LOC_EN = "en-GB";
/** The page's language (E1-06b): the ERP sets <html lang> from its locale, the website per page. */
export const english = (): boolean => typeof document !== "undefined" && document.documentElement?.lang === "en";
const nf2 = new Intl.NumberFormat(LOC, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const nf3 = new Intl.NumberFormat(LOC, { maximumFractionDigits: 3 });

/** Below zero, the sign and the number are kept together (an isolate), so the sign stays on the number's left
 * whatever is written after it. */
const signed = (text: string): string => (/^\u200e?-/.test(text) ? `\u2066${text.replace("\u200e", "")}\u2069` : text);

export const money = (v: string | number | Decimal | null | undefined): string =>
  signed(nf2.format(Number(D(v).toDecimalPlaces(2).toFixed(2))));

/** An amount that comes in or goes out: "+1,850.00", "−350.00", the sign kept on the number's left. A negative amount turns
 * the sign round. Use this rather than typing the sign in front of money(): beside «ج.م» it would jump to the other side. */
export const signedMoney = (sign: "+" | "−", v: string | number | Decimal | null | undefined): string => {
  const turned = sign === "+" ? "−" : "+", front = D(v).lt(0) ? turned : sign;
  return `\u2066${front}${money(D(v).abs())}\u2069`;
};

/** The pound beside an amount, in the page's language. */
export const pound = (): string => (english() ? "EGP" : "ج.م");
export const moneyEGP = (v: string | number | Decimal | null | undefined): string => `${money(v)} ${pound()}`;

export const qty = (v: string | number | Decimal | null | undefined): string =>
  signed(nf3.format(Number(D(v).toDecimalPlaces(3).toFixed(3))));

const ZONE = "Africa/Cairo";

/** When something happened, the one way every screen writes it: Latin digits, the month by name and a
 * 12-hour clock, in the given language. "" when unknown. */
export function writeWhen(iso: string | Date | null | undefined, lang: "ar" | "en", month: "short" | "long", timeZone?: string | null): string {
  const d = iso ? new Date(iso) : null;
  if (!d || Number.isNaN(d.getTime())) return "";
  const en = lang === "en";
  const write = (zone: string) =>
    d.toLocaleDateString(en ? LOC_EN : LOC, { day: "numeric", month, year: "numeric", timeZone: zone })
    + (en ? ", " : "، ")
    + d.toLocaleTimeString(en ? "en-US" : LOC, { hour: "numeric", minute: "2-digit", timeZone: zone });
  let out: string;
  try {
    out = write(timeZone || ZONE);
  } catch {
    out = write(ZONE); // a zone this browser doesn't know
  }
  return out.replace(/[\u202f\u00a0]/g, " ");
}

/** A date in the page's language, kept whole: it carries its own direction (an isolate), so a number
 * cell, which is left to right, can't move an Arabic date's day to the far end. "—" when there is none. */
function whole(v: string | Date | null | undefined, write: (d: Date, en: boolean) => string): string {
  const d = v ? new Date(v) : null;
  if (!d || Number.isNaN(d.getTime())) return "—";
  const en = english();
  return `${en ? "\u2066" : "\u2067"}${write(d, en).replace(/[\u202f\u00a0]/g, " ")}\u2069`;
}
const day = (d: Date, en: boolean, parts: Intl.DateTimeFormatOptions) => d.toLocaleDateString(en ? LOC_EN : LOC, { ...parts, timeZone: ZONE });

/** «28 ديسمبر 2026، 3:00 ص» · "28 Dec 2026, 3:00 AM" */
export const dateTime = (v: string | Date | null | undefined): string => whole(v, (d, en) => writeWhen(d, en ? "en" : "ar", "short"));
/** «28 ديسمبر، 3:00 ص» · "28 Dec, 3:00 AM": the year is there when it isn't this one. */
export const nearDateTime = (v: string | Date | null | undefined, now: Date = new Date()): string => {
  const written = dateTime(v), year = (d: Date) => day(d, true, { year: "numeric" });
  return v && written !== "—" && year(new Date(v)) === year(now) ? written.replace(` ${year(now)}`, "") : written;
};
/** «28 ديسمبر 2026» · "28 Dec 2026" */
export const date = (v: string | Date | null | undefined): string => whole(v, (d, en) => day(d, en, { day: "numeric", month: "short", year: "numeric" }));
/** «28 ديسمبر» · "28 December" */
export const dayMonth = (v: string | Date | null | undefined): string => whole(v, (d, en) => day(d, en, { day: "numeric", month: "long" }));
/** «الاثنين، 28 ديسمبر 2026» · "Monday, 28 December 2026" */
export const longDate = (v: string | Date | null | undefined): string =>
  whole(v, (d, en) => `${day(d, en, { weekday: "long" })}${en ? ", " : "، "}${day(d, en, { day: "numeric", month: "long", year: "numeric" })}`);
/** The heading of a day in a list: «النهارده», «امبارح», «السبت، 26 ديسمبر», with the year when it isn't this one. */
export function dayHeading(v: string | Date | null | undefined, now: Date = new Date()): string {
  const d = v ? new Date(v) : null;
  if (!d || Number.isNaN(d.getTime())) return "—";
  const en = english();
  const key = (x: Date) => x.toLocaleDateString("en-CA", { timeZone: ZONE });
  const before = new Date(`${key(now)}T12:00:00Z`);
  before.setUTCDate(before.getUTCDate() - 1);
  if (key(d) === key(now)) return en ? "Today" : "النهارده";
  if (key(d) === before.toISOString().slice(0, 10)) return en ? "Yesterday" : "امبارح";
  const thisYear = key(d).slice(0, 4) === key(now).slice(0, 4);
  return `${day(d, en, { weekday: "long" })}${en ? ", " : "، "}${day(d, en, { day: "numeric", month: "long", ...(thisYear ? {} : { year: "numeric" }) })}`;
}
/** Today where the workspace works, "YYYY-MM-DD"; `ago` days before it. */
export function today(ago = 0, now: Date = new Date()): string {
  return daysFrom(now.toLocaleDateString("en-CA", { timeZone: ZONE }), -ago);
}
/** The day `n` days after a "YYYY-MM-DD" (before it, when negative). */
export function daysFrom(iso: string, n: number): string {
  const d = new Date(`${iso}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}
/** «ديسمبر 2026» · "December 2026" */
export const monthYear = (v: string | Date | null | undefined): string => whole(v, (d, en) => day(d, en, { month: "long", year: "numeric" }));
/** A day of the week by its date: «السبت» · "Saturday", or its short name for the head of a calendar: «سبت» · "Sat". */
export const weekday = (v: string | Date | null | undefined, short = false): string =>
  whole(v, (d, en) => day(d, en, { weekday: short ? "short" : "long" }).replace(short ? /^ال/ : "", ""));
/** «3:00 ص» · "3:00 AM" */
export const formatTime = (v: string | Date | null | undefined): string =>
  whole(v, (d, en) => d.toLocaleTimeString(en ? "en-US" : LOC, { hour: "numeric", minute: "2-digit", timeZone: ZONE }));

/* Prototype-named wrappers used by the ported shadcn views */
export const formatMoney = (v: number | string): string => money(v);
export const formatCurrency = (v: number | string | Decimal | null | undefined, currency: string = "USD"): string => {
  const val = Number(D(v).toDecimalPlaces(2).toFixed(2));
  try {
    return new Intl.NumberFormat("en-US", { style: "currency", currency }).format(val);
  } catch {
    return `${val.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ${currency}`;
  }
};
export const formatNumber = (v: number): string => qty(v);
export const formatDate = (iso: string): string => date(iso);
export const formatDateTime = (iso: string): string => dateTime(iso);
