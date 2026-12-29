// An ERP screen whose words are in the Studio's catalogue (uiStrings) speaks the ERP's language while it is
// open, not the one the Studio was last used in; closed, the Studio has its own back.
import { useLayoutEffect } from "react";
import { useI18nStore, type Locale } from "@/i18n";
import { getUILang, syncUILang } from "@app/platform/site/studio/uiStrings";

export function useStudioWords(): Locale {
  const locale = useI18nStore((s) => s.locale);
  useLayoutEffect(() => {
    const studio = getUILang();
    syncUILang(locale);
    return () => syncUILang(studio);
  }, [locale]);
  return locale;
}
