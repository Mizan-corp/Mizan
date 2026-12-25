// The ERP's own words in English (E1-06b): Arabic first, as the lookup key, with the English beside
// it, the way the Studio's catalogues are (#497). These follow the ERP's language (its locale), not
// the Studio's. A key with no English stays Arabic, so a missing entry shows today's screen.
import { useI18nStore, type Locale } from "@/i18n";

const EN: Record<string, string> = {};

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

/** t and tf in the ERP's language, for a component (it re-renders when the language changes). */
export function useErpText() {
  const locale = useI18nStore((s) => s.locale);
  return {
    locale,
    en: locale === "en",
    t: (ar: string) => erpText(locale, ar),
    tf: (ar: string, vars: Record<string, string | number>) => erpFormat(locale, ar, vars),
  };
}
