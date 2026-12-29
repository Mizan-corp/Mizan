// What to tell someone when something didn't work, on any page: message={plainError(query.error)}. Never an error's
// own words: a server's "error", a status number, or what the browser says in English.
import { ApiError, DocumentError, isUnreachable } from "@/lib/api";
import { useI18nStore } from "@/i18n";
import { addErpStrings, erpText } from "./erpStrings";

addErpStrings({
  "مفيش نت. اتأكد منه وجرّب تاني.": "There’s no internet. Check it and try again.",
  "المشكلة من عندنا، مش من عندك. استنى دقيقة وجرّب تاني.": "The problem is on our side, not yours. Wait a minute and try again.",
  "تعذر فتح المستند. حاول مرة أخرى.": "The document didn’t open. Try again.",
  "تعذر الاتصال بالخادم — تحقق من اتصال الإنترنت": "There’s no internet. Check it and try again.",
});

/** An error the page itself throws, in words written for the person. */
export class PlainError extends Error {}

/** The sentence the server wrote for the person when it refused (it writes them in Arabic: "Not Found" is the
 * framework's), or null. */
function refusal(e: unknown, en: boolean): string | null {
  if (!(e instanceof ApiError) || e.status >= 500) return null;
  const body = e.body as { detail?: unknown; detail_en?: unknown } | undefined;
  if (en && typeof body?.detail_en === "string") return body.detail_en;
  if (Array.isArray(body?.detail)) return e.message; // a refused value: lib/api has already put it in plain words
  return body?.detail && /[\u0600-\u06FF]/.test(e.message) && !e.message.startsWith("فشل الطلب") ? e.message : null;
}

export function plainError(e: unknown): string {
  const { locale } = useI18nStore.getState();
  if (e instanceof PlainError || (e instanceof DocumentError && e.status === 0)) return erpText(locale, e.message);
  if (isUnreachable(e)) return erpText(locale, "مفيش نت. اتأكد منه وجرّب تاني.");
  return erpText(locale, refusal(e, locale === "en") ?? "المشكلة من عندنا، مش من عندك. استنى دقيقة وجرّب تاني.");
}
