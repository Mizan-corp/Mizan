import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { ThemeFontFile } from "@/lib/theme";
import type { SettingValue } from "@app/framework/settings/types";
import { useAuth } from "@/stores/auth";

/** Each as #hex. */
export interface Colours { primary: string; background: string; sidebar: string; accent: string; card: string }
export interface Theme {
  id: string; name: string; name_en?: string | null; source: "mizan" | "activity" | "package"; developer?: string | null; version?: string | null;
  current: boolean; colours: { [k in keyof Colours]?: string | null };
}

/** The colours and themes the shop may wear, and the files of the fonts it may choose. */
export function useThemes() {
  const can = useAuth((s) => s.can);
  return useQuery({ queryKey: ["themes"], queryFn: () => api.get<{ current: string; items: Theme[]; fonts: ThemeFontFile[] }>("/themes"), enabled: can("themes.manage") || can("settings") });
}

/** The colours on the page, saved or not; Mizan's until they are known. */
export function useColoursOnPage(values: Record<string, SettingValue>): Colours {
  const themes = useThemes();
  const wanted = values["themes.theme"] ?? themes.data?.current, theme = themes.data?.items.find((x) => x.id === wanted);
  const of = (token: keyof Colours) => theme?.colours[token] || MIZAN[token];
  return { primary: of("primary"), background: of("background"), sidebar: of("sidebar"), accent: of("accent"), card: of("card") };
}

const MIZAN: Colours = { primary: "#651E2C", background: "#FAF6F0", sidebar: "#FFFFFF", accent: "#EFE4D6", card: "#FFFFFF" };
