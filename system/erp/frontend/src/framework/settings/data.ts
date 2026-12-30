import { readSignedAmount } from "@/lib/format";
import { useQuery } from "@tanstack/react-query";
import type { ComponentType } from "react";
import { api } from "@/lib/api";
import { type TenantInfo, useAuth } from "@/stores/auth";
import { useErpText } from "@app/lib/erpStrings";
import { moduleDefinitions } from "../registry";
import type { SettingsAnswer, Setting, SettingsViewProps, SettingValue } from "./types";
import "./strings";

export function useSettingsKey() {
  const roleId = useAuth((s) => s.user?.acting_role?.id ?? "none");
  return ["settings-pages", roleId] as const;
}

/** The settings pages this person may open in this workspace, with the present values. */
export function useSettings(enabled = true) {
  // Many screens change what the first page says (staff, branches): it is asked again when one comes back.
  return useQuery({ queryKey: useSettingsKey(), queryFn: () => api.get<SettingsAnswer>("/settings/pages"), staleTime: 5_000, enabled });
}

/** The shop's name and logo in the app come with the session: asked for again after a save that may have changed them. */
export async function refreshShop() {
  const me = await api.get<{ tenant?: TenantInfo | null }>("/auth/me").catch(() => null);
  if (me?.tenant) useAuth.getState().setTenant(me.tenant);
}

type Entry = { [k: string]: unknown };
/** A declared text in the app's language: `tx(page, "title")`. */
export function useDeclared() {
  const { en } = useErpText();
  return (entry: object, key: string): string => {
    const e = entry as Entry;
    return String((en && e[`${key}_en`]) || e[key] || "");
  };
}

/** A value as a person reads it. */
export function useShown() {
  const { en, t } = useErpText();
  const tx = useDeclared();
  return (setting: Setting, value: SettingValue | undefined): string => {
    if (value === undefined) return ""; // each of several things has its own
    if (setting.type === "image") return t(value ? "موجود" : "مش مرفوع");
    if (!value && (setting.type === "text" || setting.type === "long_text")) return t("مش مكتوب");
    if (setting.type === "many") {
      const picked = String(value ?? "").split(",");
      return setting.options!.filter((o) => picked.includes(o.value)).map((o) => tx(o, "label")).join(en ? ", " : "، ") || t("مفيش");
    }
    if (typeof value === "boolean") return t(value ? "شغّال" : "مقفول");
    if (setting.type === "hours") return value ? String(value).replace("-", ` ${t("لـ")} `) : t("مش مكتوب");
    if (value && typeof value === "object") return en ? value.en : value.ar;
    const option = setting.options?.find((o) => o.value === value);
    return option ? tx(option, "label") : `${value ?? ""} ${tx(setting, "unit")}`.trim();
  };
}

/** The component an owner offers under that name in its index.ts. */
export function viewNamed(name: string): ComponentType<SettingsViewProps> | undefined {
  return moduleDefinitions.map((m) => m.settings?.[name]).find(Boolean);
}

/** What is sent for a typed value: a number field holds the text as it is being typed. */
export function toValue(setting: Setting, raw: SettingValue): SettingValue {
  if (setting.type !== "number" || typeof raw !== "string") return raw;
  if (!raw.trim()) return null; // emptied: back to its default
  return readSignedAmount(raw, 6)?.toNumber() ?? raw; // what can't be read goes as it is: the server says why, under it
}
