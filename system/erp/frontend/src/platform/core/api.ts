// Base & Core System: this module's API calls (paths under /modules/core), used by its screens.

// «مين عمل إيه»: what /audit/activity answers (platform/audit/schemas.py on the server). Its words are
// already in the reader's language.
export interface ActivityValue { text: string; money: boolean; bad: boolean }
export interface Activity {
  id: string;
  at: string;
  /** null: it isn't known who. */
  who: string | null;
  role: string | null;
  what: string;
  change: { name: string | null; was: ActivityValue | null; now: ActivityValue } | null;
  branch: string | null;
  /** `hidden`: it changed, and its value is private. */
  details: { name: string; was: ActivityValue | null; now: ActivityValue | null; hidden: boolean }[];
  /** Saved before old values were kept. */
  old: boolean;
  reason: string | null;
  open: { to: string; name: string } | null;
}
/** `in_file`: how many of `total` its Excel file holds. */
export interface ActivityPage { items: Activity[]; total: number; in_file: number; page: number; page_size: number }
export interface ActivityFilters {
  kinds: { id: string; name: string }[];
  /** What «محتاج مراجعة» lists, in words. */
  look: string[];
  people: { id: string; name: string }[];
  branches: { id: string; name: string }[];
}
