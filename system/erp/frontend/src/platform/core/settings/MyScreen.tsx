import { useEffect, useState } from "react";
import { type Locale, useI18nStore } from "@/i18n";
import { cn } from "@/lib/utils";
import { type LayoutMode, type ThemeMode, useUiStore, type ViewDensity } from "@/stores/ui";
import { SettingRow } from "@app/framework/settings/SettingRow";
import type { Setting, SettingsViewProps, SettingValue } from "@app/framework/settings/types";
import { useMenuPlace } from "@app/lib/menuPlace";
import { LINE, PANEL } from "./parts";

type Key = "language" | "light" | "menu" | "spacing" | "sounds";
const option = (value: string, label: string, label_en: string) => ({ value, label, label_en });
const row = (key: Key, label: string, label_en: string, more: Partial<Setting>): Setting => ({ name: key, key, type: "choice", order: 0, words: "", label, label_en, ...more });
const ROWS = [
  row("language", "اللغة", "Language", { options: [option("ar", "العربية", "العربية"), option("en", "English", "English")] }),
  row("light", "الإضاءة", "Brightness", { options: [option("light", "فاتح", "Light"), option("dark", "غامق", "Dark")] }),
  row("menu", "مكان القائمة", "Menu position", { options: [option("sidebar", "جنب الشاشة", "At the side"), option("rail", "أيقونات بس", "Icons only"), option("topnav", "فوق", "On top")] }),
  row("spacing", "المسافات بين السطور", "Row spacing", { options: [option("comfortable", "مريحة", "Roomy"), option("compact", "متقاربة", "Compact")] }),
  row("sounds", "صوت الكاشير", "Till sounds", { type: "boolean", help: "صوت مع كل صنف وكل فاتورة.", help_en: "A sound for each item and invoice." }),
];

/** How Mizan looks and sounds on this device, for whoever is signed in: kept in the browser, never on the server. */
export default function MyScreen({ onWork }: SettingsViewProps) {
  const { locale, setLocale } = useI18nStore();
  const { themeMode, setThemeMode, setLayoutMode, density, setDensity, soundMuted, toggleSound } = useUiStore();
  const now: Record<Key, SettingValue> = { language: locale, light: themeMode, menu: useMenuPlace(), spacing: density, sounds: !soundMuted };
  const [draft, setDraft] = useState<Partial<Record<Key, SettingValue>>>({});
  const changed = (Object.keys(draft) as Key[]).filter((key) => draft[key] !== now[key]);

  useEffect(() => {
    onWork(!changed.length ? null : {
      count: changed.length,
      save: async () => {
        const put: Record<Key, () => void> = {
          language: () => setLocale(draft.language as Locale), light: () => setThemeMode(draft.light as ThemeMode), menu: () => setLayoutMode(draft.menu as LayoutMode),
          spacing: () => setDensity(draft.spacing as ViewDensity), sounds: toggleSound,
        };
        changed.forEach((key) => put[key]());
        setDraft({});
      },
      discard: () => setDraft({}),
    });
    // What it saves follows from what was chosen alone.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [changed.join(), draft, onWork]);
  useEffect(() => () => onWork(null), [onWork]);

  return (
    <div className={cn(PANEL, LINE)}>
      {ROWS.map((s) => <SettingRow key={s.key} setting={s} value={draft[s.key as Key] ?? now[s.key as Key]} onChange={(value) => setDraft((d) => ({ ...d, [s.key]: value }))} />)}
    </div>
  );
}
