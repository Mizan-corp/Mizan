// The ERP's own words in English (E1-06b): Arabic first, as the lookup key, with the English beside
// it, the way the Studio's catalogues are (#497). These follow the ERP's language (its locale), not
// the Studio's. A key with no English stays Arabic, so a missing entry shows today's screen.
import { useI18nStore, type Locale } from "@/i18n";
import { translateRefusalsWith } from "@/lib/errorWords";

const EN: Record<string, string> = {};
translateRefusalsWith((ar) => EN[ar]);

export function addErpStrings(more: Record<string, string>) {
  for (const [k, v] of Object.entries(more)) if (!(k in EN)) EN[k] = v;
}

export function erpText(locale: Locale, ar: string): string {
  return locale === "en" ? EN[ar] || ar : ar;
}

/** erpText with {name} placeholders, filled after the lookup so each language keeps its order. */
export function erpFormat(locale: Locale, ar: string, vars: Record<string, string | number>): string {
  let out = erpText(locale, ar);
  for (const [k, v] of Object.entries(vars)) out = out.split(`{${k}}`).join(String(v));
  return out;
}

const ARABIC = /[\u0600-\u06FF]/;

/** A record's name in the ERP's language: its English one in English mode when it has one, else
 * the name as written. */
export function erpNamed(locale: Locale, ar: string, en: string | null | undefined): string {
  return locale === "en" && en?.trim() ? en : ar;
}

/** lang="ar" for the owner's Arabic data shown on an English screen (a role with no English name),
 * so it is read right and told apart from the screen's own words. */
export function dataLang(locale: Locale, text: string | null | undefined): "ar" | undefined {
  return locale === "en" && text && ARABIC.test(text) ? "ar" : undefined;
}

/** t and tf in the ERP's language, for a component (it re-renders when the language changes).
 * `own`: a screen's own English for words other screens say differently («صنف» is a dish in a
 * restaurant, a product in a shop); the shared words keep whichever was loaded first. */
export function useErpText(own?: Record<string, string>) {
  const locale = useI18nStore((s) => s.locale);
  const key = (ar: string) => (locale === "en" && own?.[ar]) || ar;
  return {
    locale,
    en: locale === "en",
    t: (ar: string) => erpText(locale, key(ar)),
    tf: (ar: string, vars: Record<string, string | number>) => erpFormat(locale, key(ar), vars),
    named: (ar: string, en: string | null | undefined) => erpNamed(locale, ar, en),
    lang: (text: string | null | undefined) => dataLang(locale, text),
  };
}
