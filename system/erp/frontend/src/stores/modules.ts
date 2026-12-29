import { create } from "zustand";
import { api } from "@/lib/api";
import { sound } from "@/lib/sound";

export interface ModuleManifest {
  id: string;
  name: string;
  name_en: string;
  category: string;
  version: string;
  icon: string;
  description: string;
  description_en?: string;
  dependencies: string[];
  is_core: boolean;
  is_installed: boolean;
  badge?: string | null;
  target_business_types?: string[];
  /** ADR-006 D2: whether this workspace's activity allows adding it, and why not. */
  installable?: boolean;
  not_installable_reason?: string;
  /** Whether the modules page shows it: the shop has it, or can add it and it is finished. */
  listed?: boolean;
  /** The modules turned on along with it: what it needs and this workspace doesn't have on yet. */
  comes_with?: string[];
  /** Part of what the activity starts with. */
  in_base?: boolean;
}

export interface BusinessPreset {
  id: string;
  name: string;
  name_en: string;
  icon: string;
  badge: string;
  description: string;
  modules: string[];
}

/** A family groups activities (and their modules); see app/catalog/families.json. */
export interface ModuleFamily {
  id: string;
  name: string;
  name_en: string;
  icon: string;
  order: number;
}

interface ModulesState {
  /** The shop's own activity, by its name; null for a workspace without one. */
  activity: { name: string; name_en: string } | null;
  activePreset: string;
  activeModules: string[];
  catalog: ModuleManifest[];
  presets: BusinessPreset[];
  families: ModuleFamily[];
  isLoaded: boolean;
  isLoading: boolean;
  fetchModules: () => Promise<void>;
  hasModule: (moduleId: string) => boolean;
  applyPreset: (presetId: string) => Promise<boolean>;
  /** Turns it on, and answers all that came on: itself, what it needs, and what had stopped along with it. */
  toggleModule: (moduleId: string, enabled: boolean) => Promise<string[]>;
}

/** What every shop starts with, for a device that has never had the list: no page closes on a guess. */
const DEFAULT_ACTIVE = ["core", "contacts", "inventory", "operations", "sales", "purchases", "finance", "pos", "hr"];

export const useModulesStore = create<ModulesState>((set, get) => ({
  activity: null,
  activePreset: localStorage.getItem("mizan.active_preset") || localStorage.getItem("vendora.active_preset") || "retail",
  activeModules: (() => {
    try {
      const saved = localStorage.getItem("mizan.active_modules") || localStorage.getItem("vendora.active_modules");
      return saved ? JSON.parse(saved) : DEFAULT_ACTIVE;
    } catch {
      return DEFAULT_ACTIVE;
    }
  })(),
  catalog: [],
  presets: [],
  families: [],
  isLoaded: false,
  isLoading: false,

  fetchModules: async () => {
    try {
      set({ isLoading: true });
      const data = await api.get<{
        activity: { name: string; name_en: string } | null;
        active_preset: string;
        active_modules: string[];
        catalog: ModuleManifest[];
        presets: BusinessPreset[];
        categories: ModuleFamily[];
      }>("/modules");

      localStorage.setItem("mizan.active_preset", data.active_preset);
      localStorage.setItem("mizan.active_modules", JSON.stringify(data.active_modules));

      set({
        activity: data.activity ?? null,
        activePreset: data.active_preset,
        activeModules: data.active_modules,
        catalog: data.catalog,
        presets: data.presets,
        families: data.categories ?? [],
        isLoaded: true,
        isLoading: false,
      });
    } catch {
      // No answer: the last known list stands, and a screen stops waiting for a newer one.
      set({ isLoading: false, isLoaded: true });
    }
  },

  hasModule: (moduleId: string) => {
    if (!moduleId || moduleId === "core") return true;
    const active = get().activeModules;
    if (active.includes(moduleId)) return true;
    // Map aliases
    if (moduleId === "clinic" && active.includes("healthcare_clinic")) return true;
    if (moduleId === "healthcare_clinic" && active.includes("clinic")) return true;
    return false;
  },

  applyPreset: async (presetId: string) => {
    try {
      sound.click();
      const res = await api.post<{
        detail: string;
        active_preset: string;
        active_modules: string[];
      }>("/modules/presets/apply", { preset_id: presetId });

      sound.success();
      localStorage.setItem("mizan.active_preset", res.active_preset);
      localStorage.setItem("mizan.active_modules", JSON.stringify(res.active_modules));

      set((state) => ({
        activePreset: res.active_preset,
        activeModules: res.active_modules,
        catalog: state.catalog.map((m) => ({
          ...m,
          is_installed: res.active_modules.includes(m.id),
        })),
      }));
      return true;
    } catch (e) {
      sound.error();
      return false;
    }
  },

  toggleModule: async (moduleId: string, enabled: boolean) => {
    try {
      sound.click();
      const res = await api.post<{
        detail: string;
        active_modules: string[];
        added: string[];
      }>(`/modules/${moduleId}/toggle`, { enabled });

      sound.success();
      localStorage.setItem("mizan.active_modules", JSON.stringify(res.active_modules));

      set((state) => ({
        activeModules: res.active_modules,
        catalog: state.catalog.map((m) => ({
          ...m,
          is_installed: m.is_installed || res.active_modules.includes(m.id),
        })),
      }));
      return res.added ?? [moduleId];
    } catch (e) {
      sound.error();
      throw e;
    }
  },
}));
