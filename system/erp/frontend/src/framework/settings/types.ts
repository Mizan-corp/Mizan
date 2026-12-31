/** What GET /settings/pages answers: the settings pages this person may open, as their owners declare them
 * in settings.json (docs/MODULE_STANDARD.md, "Settings pages"). The frame draws them and names none. */

/** A `fact` may say itself in each language. */
export type SettingValue = string | number | boolean | null | { ar: string; en: string };

export interface SettingOption { value: string; label: string; label_en: string; help?: string; help_en?: string; /** The width of a paper roll, drawn. */ mm?: number }

export interface Setting {
  /** "<owner>.<key>" */
  name: string;
  key: string;
  /** `fact` is shown and can't be changed; `link` opens the screen at `to`; `many` is several of its options
   * ("fri,sat"); `hours` is from when to when ("10:00-18:00"). */
  type: "boolean" | "choice" | "many" | "text" | "long_text" | "image" | "number" | "hours" | "fact" | "notice" | "link";
  order: number;
  label: string;
  label_en: string;
  help?: string;
  help_en?: string;
  words: string;
  options?: SettingOption[];
  min?: number;
  max?: number;
  unit?: string;
  unit_en?: string;
  placeholder?: string;
  /** Words to put in an empty text with a tap. */
  suggest?: string;
  ltr?: boolean;
  to?: string;
  /** The panels of other pages that show it as a link: "<page>/<section>". */
  also_on?: string[];
  /** The full name of the field a switch is about: it stands beside it, in the section's column. */
  beside?: string;
  /** The full name of the switch it does nothing without, or "<name>=<value>" of a choice. */
  needs?: string;
  /** The permission a setting asked about each thing is about, and what is said where that thing hasn't got it. */
  grant?: string;
  not_granted?: string;
  not_granted_en?: string;
  /** What an empty one costs the shop, said under its name until it's written. */
  missing?: string;
  missing_en?: string;
  /** The view its owner draws it with, under its name: "<owner>.<what>". */
  view?: string;
  /** Whoever a notice goes to, or what a switch is about, by name. */
  told?: { ar: string; en: string };
}

/** The column of switches beside a section's fields: its heading, its name on a phone, and each state. */
export interface SettingsColumn { title: string; title_en: string; label: string; label_en: string; on: string; on_en: string; off: string; off_en: string }

export interface SettingsSection {
  page: string;
  id: string;
  order: number;
  /** None on a panel that is clear without one. */
  title?: string;
  title_en?: string;
  /** The first line is what matters; those after it are drawn smaller. */
  note?: string;
  note_en?: string;
  words?: string;
  /** Folded until it's opened. */
  advanced?: boolean;
  view?: string;
  /** What its settings make, in the page's preview: its name, and what isn't real in it. A `view` draws it here;
   * without one the server does, as a page on paper. */
  preview?: { title: string; title_en: string; note: string; note_en: string; view?: string };
  beside?: SettingsColumn;
  /** Its settings are asked about each of these things its page lists: a value for each, "<owner>.<key>@<which>". */
  each?: string;
  /** As a setting's, for all of it: the section isn't there until then. */
  needs?: string;
  settings: Setting[];
}

export interface SettingsPageInfo {
  id: string;
  /** None for what is a person's own: it stands at the foot of the list. */
  group?: string;
  order: number;
  icon: string;
  title: string;
  title_en: string;
  intro: string;
  intro_en: string;
  view?: string;
  /** The screen that is this page for now, outside Settings. */
  to?: string;
  words?: string;
  /** The things it lists that others may ask something about, and where under its address each kind is. */
  each?: Record<string, string>;
  /** The box beside it with what its sections make. `open` shows it on a phone; `source` is the page the rest comes from. */
  preview?: { title: string; title_en: string; open: string; open_en: string; note: string; note_en: string; source: string };
}

export interface SettingsGroup { id: string; order: number; folded?: boolean; title: string; title_en: string }

/** Something a shop has to finish: `title` says what while it isn't done, `name` once it is. */
export interface SettingsCheck {
  page: string;
  done: boolean;
  name: string;
  name_en: string;
  title: string;
  title_en: string;
  help: string;
  help_en: string;
  /** What a shop taps that has none; "" when it isn't offered. */
  none: string;
  none_en: string;
  /** The settings still to write, by full name. */
  missing?: string[];
}

export interface SettingsAnswer {
  groups: SettingsGroup[];
  pages: SettingsPageInfo[];
  sections: SettingsSection[];
  values: Record<string, SettingValue>;
  /** How each page is set, in one line, by the page's id. */
  now: Record<string, { ar: string; en: string }>;
  checks: SettingsCheck[];
}

/** What a view changes that isn't a setting, handed to the page's own bar: it says so, saves it and lets it go. */
export interface Work {
  /** How many things changed. */
  count: number;
  /** What saving will do, for the person to read first. */
  says?: React.ReactNode;
  /** Rejects with why. Once it's done, nothing here is unsaved any more. */
  save: () => Promise<unknown>;
  discard: () => void;
}

/** What a page, section, setting or preview an owner draws itself is given. */
export interface SettingsViewProps {
  /** The setting it draws, as declared, when it is one: its name and help stand over it already. */
  setting?: Setting;
  /** The values as they stand on the page, saved or not, by full name. */
  values: Record<string, SettingValue>;
  /** Change one; the page's own bar saves it. */
  set: (name: string, value: SettingValue) => void;
  /** Why a value was refused, by full name. */
  problems: Record<string, string>;
  /** The rest of the page's address: "mona" at /settings/<page>/mona. */
  path: string;
  /** For a view that saves by itself: whether it holds unsaved work, so that leaving asks first. */
  onDirty: (dirty: boolean) => void;
  /** For a view that changes more than settings: what the page's bar has to save, or null. */
  onWork: (work: Work | null) => void;
  /** What others ask about one of the things this view lists (a page's "each"), drawn beside it: the kind, which
   * one, its name, and whether it is allowed a permission as the page stands now, saved or not. */
  about: (kind: string, which: string, name: string, may?: (permission: string) => boolean) => React.ReactNode;
  /** What those mean, once for the whole list. */
  aboutHelp: (kind: string) => React.ReactNode;
}
