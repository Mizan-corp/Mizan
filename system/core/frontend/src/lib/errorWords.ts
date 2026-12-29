// What a failed request says to the person: lib/api makes it the error's message, so a page shows error.message as it
// is. Never a status number, a code, the framework's English, or a server fault's own text: ApiError keeps those (raw).
import { english } from "./format";
import { REFUSALS } from "./refusals";

type Words = readonly [ar: string, en: string];

const NO_ANSWER: Words = ["مش عارفين نوصل لميزان. اتأكد من النت وجرّب تاني.", "Can't reach Mizan. Check your internet and try again."];
export const CUT_OFF: Words = ["النت قطع قبل ما الرد يوصل. بصّ الأول اللي عملته اتسجل ولا لأ، وبعدها جرّب تاني.",
  "The connection dropped before the answer came. See whether what you did was saved, then try again."];
export const NOT_OPENED: Words = ["المستند ما فتحش. جرّب تاني.", "The document didn't open. Try again."];
const AWAY: Words = ["مش عارفين نوصل لميزان دلوقتي. استنى دقيقة وجرّب تاني.", "Mizan can't be reached right now. Wait a minute and try again."];
const OURS: Words = ["المشكلة من عندنا، مش من عندك. استنى دقيقة وجرّب تاني.", "The problem is on our side, not yours. Wait a minute and try again."];
const A_VALUE: Words = ["فيه خانة مكتوبة غلط. راجع اللي كتبته وجرّب تاني.", "One of the values isn't right. Check what you typed and try again."];
const REFUSED: Words = ["ده ما ينفعش بالشكل ده. راجع اللي كتبته وجرّب تاني.", "This can't be done as it is. Check what you entered and try again."];
const BY_STATUS: Record<number, Words> = {
  0: NO_ANSWER,
  401: ["سجّل دخولك وجرّب تاني.", "Sign in and try again."],
  403: ["حسابك مش مسموحله بده. اسأل صاحب المحل.", "Your account isn't allowed to do this. Ask the shop's owner."],
  404: ["ده مش موجود دلوقتي. حدّث الصفحة وجرّب تاني.", "This isn't here any more. Refresh the page and try again."],
  408: AWAY,
  409: ["ده ما ينفعش دلوقتي: فيه حاجة اتغيّرت أو متسجلة قبل كده. حدّث الصفحة وبصّ تاني.",
    "This can't be done now: something has changed, or is already recorded. Refresh the page and look again."],
  413: ["الملف أكبر من المسموح. اختار ملف أصغر.", "The file is too big. Choose a smaller one."],
  422: A_VALUE,
  429: ["محاولات كتير. استنى دقيقة وجرّب تاني.", "Too many tries. Wait a minute and try again."],
};

const ARABIC = /[\u0600-\u06FF]/;
let known: (ar: string) => string | undefined = () => undefined;
let forStaff = false;

/** An app with a table of its own words in English gives it here (the ERP's, lib/erpStrings). */
export function translateRefusalsWith(look: (ar: string) => string | undefined) { known = look; }

/** The admin app's API writes its refusals in English, for the people who use it. */
export function refusalsAreInEnglish() { forStaff = true; }

const FILLED = Object.entries(REFUSALS).filter(([ar]) => ar.includes("{}")).map(([ar, en]) => ({
  like: new RegExp(`^${ar.split("{}").map((s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("(.+?)")}$`, "s"), en,
}));

/** A refusal in English, or undefined when nobody has translated it. */
export function refusalInEnglish(ar: string): string | undefined {
  const whole = REFUSALS[ar] ?? known(ar);
  if (whole) return whole;
  for (const { like, en } of FILLED) {
    const found = like.exec(ar);
    if (found) { let i = 1; return en.replace(/\{\}/g, () => `\u2068${found[i++]}\u2069`); }
  }
  return undefined;
}

/** A refusal the screen turns into a question or a choice: it asks, or carries a code or a flag of its own. Its words
 * are what the buttons answer, so with no English it stays as the server wrote it. So does a warning («تحذير»: a patient's allergy). */
const asks = (text: string, body: unknown): boolean =>
  text.includes("؟") || text.startsWith("تحذير") || Object.entries(body ?? {}).some(([k, v]) => v === true || (k === "code" && typeof v === "string"));

/** What the server itself says, when it is a sentence for the person in this language. */
function said(status: number, body: unknown, en: boolean): string | undefined {
  const { detail, detail_en } = (body ?? {}) as { detail?: unknown; detail_en?: unknown };
  if (en && typeof detail_en === "string" && detail_en) return detail_en;
  let text = typeof detail === "string" && status !== 500 ? detail : "";
  if (Array.isArray(detail)) { // values the server refused: a check of ours, or a number it can't read, says it in words
    const own = (detail as { msg?: string; msg_en?: string }[]).find((d) => ARABIC.test(d?.msg ?? ""));
    if (en && own?.msg_en) return own.msg_en;
    text = own?.msg?.replace(/^Value error, /, "") ?? "";
  }
  if (ARABIC.test(text)) return en ? refusalInEnglish(text) ?? (asks(text, body) ? text : undefined) : text;
  return en && forStaff && text ? text : undefined;
}

export const inWords = (words: Words, en = english()): string => words[en ? 1 : 0];

export function errorWords(status: number, body?: unknown, en = english()): string {
  const own = said(status, body, en);
  if (own) return own;
  if (Array.isArray((body as { detail?: unknown } | undefined)?.detail)) return inWords(A_VALUE, en);
  if (BY_STATUS[status]) return inWords(BY_STATUS[status], en);
  if ((status >= 502 && status <= 504) || (status >= 520 && status <= 527)) return inWords(AWAY, en);
  return inWords(status >= 500 ? OURS : REFUSED, en);
}
