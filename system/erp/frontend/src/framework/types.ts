import type { LucideIcon } from "lucide-react";
import type { ComponentType } from "react";
import type { SettingsViewProps } from "./settings/types";

/** A module's kind (ADR-006): business modules, the platform's own, and connectors. */
export type ModuleKind = "business" | "platform" | "integration";

/** `planned`: described (SRS) and laid out, not built; not mounted or offered to workspaces. */
export type ModuleStatus = "active" | "planned";

/**
 * What a module provides to the app (its `index.ts`). Menus come from the backend
 * (`/settings/screens`, built from the manifest's "screens"); `widgets` maps the widget ids the
 * manifest declares to the components a role's dashboard renders (ADR-006 phase 5).
 */
/** A page the module adds to the ERP route table (migration step 2). `perm` and `module` feed the
 * route guard exactly as the hand-written routes in App.tsx did. */
export interface ModuleRoute {
  path: string;
  perm: string;
  /** The page's own module, which must be on in the workspace. Several ("sales|pos"): any of them, for a page more than
   * one has. Left out: a page every workspace has. */
  module?: string;
  component: ComponentType;
  /** Shown instead while `module` is off: the page that switches it on (its screen has `"offer": true`
   * in the manifest). Without it the shell says the module is off. */
  off?: ComponentType;
  /** `own`: the screen has the whole window, with its own way around: no menu, no top bar. For a till. */
  frame?: "own";
}

/** What a module says about its samples: the other half of its backend's `samples.py` (framework/samples.py). */
export interface ModuleSamples {
  /** By table: so many of them, in words. Arabic: one, two, three to ten, more; English: one, more.
   * `rank`: its place when several are read out, the smallest first. */
  counts: Record<string, { rank: number; ar: [string, string, string, string]; en: [string, string] }>;
  /** A line of the removal dialog, from what its backend noted (`Plan.notes`). */
  note?: (note: Record<string, string | number>, say: {
    tf: (ar: string, vars: Record<string, string | number>) => string;
    count: (table: string, n: number) => string;
  }) => string;
}

export interface HomeStart {
  label: string;
  label_en: string;
  icon: LucideIcon;
  to: string;
  perm: string;
  /** Where this business sells, in place of the till: the home's main button, F2 and every «ابدأ البيع». */
  sells?: true;
  /** What it is while a feature of the module is off in the branch. */
  without?: { feature: string; label: string; label_en: string; to: string };
}

/** One of the first things a new shop does, on the home screen. The server says which there are and ticks them (`first_steps.py`). */
export interface FirstStep {
  title: string;
  title_en: string;
  hint: string;
  hint_en: string;
  action: string;
  action_en: string;
  to: string;
}

export interface ModuleDefinition {
  id: string;
  activity: string;
  kind: ModuleKind;
  status: ModuleStatus;
  screens: Record<string, ComponentType>;
  widgets: Record<string, ComponentType>;
  /** What waits on a screen that is some role's first, by the screen's id: one plain line, for the home's card that opens it. */
  waiting?: Record<string, ComponentType>;
  /** What is started from a screen all day, by the screen's id: a button at the top of the home, for whoever has the screen and `perm`. */
  start?: Record<string, HomeStart>;
  /** The words and the screen of each step its `first_steps.py` names. */
  firstSteps?: Record<string, FirstStep>;
  /** Widgets that are rows of one card on a phone, when the layout has them side by side. Each draws its own row below `sm`. */
  phoneRows?: string[];
  /** Routes this module registers in the ERP; App.tsx builds the route table from every module's list. */
  routes?: ModuleRoute[];
  /** What it draws itself on the settings pages, by the name its settings.json gives the page's or the
   * section's `view` ("<owner>.<name>"). Settings of the usual types need nothing here. */
  settings?: Record<string, ComponentType<SettingsViewProps>>;
  /** The page of one of its records, for a list that names records of any module (money paid before an
   * invoice). Without it the record is named and not linked. */
  recordPath?: (record: string) => string;
  /** In the window that turns the module off: what this device still holds of its work, or nothing. What the server
   * knows comes from the module's `open_work.py`. */
  openWork?: ComponentType;
  /** A window of its own once the module is on and saved: what waits in it since it was off. Shows nothing when nothing does. */
  turnedOn?: ComponentType<{ onClose: () => void }>;
  /** The samples its seeder writes, for the sample-data bar and its dialog. */
  samples?: ModuleSamples;
}
