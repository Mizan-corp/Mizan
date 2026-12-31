import { create } from "zustand";
import { api } from "@/lib/api";

interface ModulesState {
  activeModules: string[];
  isLoaded: boolean;
  isLoading: boolean;
  fetchModules: () => Promise<void>;
  hasModule: (moduleId: string) => boolean;
  /** Turn one on, with all it needs, from a page of its own. «شكل الشغل» does the rest (framework/shape.py). */
  turnOn: (moduleId: string) => Promise<void>;
}

/** What every shop starts with, for a device that has never had the list: no page closes on a guess. */
const DEFAULT_ACTIVE = ["core", "contacts", "inventory", "operations", "sales", "purchases", "finance", "pos", "hr"];

export const useModulesStore = create<ModulesState>((set, get) => ({
  activeModules: (() => {
    try {
      const saved = localStorage.getItem("mizan.active_modules") || localStorage.getItem("vendora.active_modules");
      return saved ? JSON.parse(saved) : DEFAULT_ACTIVE;
    } catch {
      return DEFAULT_ACTIVE;
    }
  })(),
  isLoaded: false,
  isLoading: false,

  fetchModules: async () => {
    try {
      set({ isLoading: true });
      const data = await api.get<{ active_modules: string[] }>("/modules");

      localStorage.setItem("mizan.active_modules", JSON.stringify(data.active_modules));

      set({
        activeModules: data.active_modules,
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

  turnOn: async (moduleId) => {
    const seen = await api.post<{ presses: object[]; changes: { name: string }[] }>("/modules/shape/look", { presses: [{ name: moduleId, on: true }] });
    if (seen.presses.length) await api.put("/modules/shape", { presses: seen.presses, expects: seen.changes.map((c) => c.name) });
    await get().fetchModules();
  },
}));
