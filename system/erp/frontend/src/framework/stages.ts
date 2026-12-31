// Stages (ERP-GAPS G3) as the screens read them: a record's stage as the workspace names it
// (Settings › Stages), its history, and the words both write the same way. Shared by website orders
// and repair tickets; the rules are the server's (app/framework/stages.py).

import { writeWhen } from "@/lib/format";

export { writeWhen };

/** Where a record may go from its stage: each visible one the rules allow, and how. */
export type StageMove = { id: string; how: "forward" | "back" | "cancel" };

export type Stage = {
  id: string;
  name: string;
  name_en: string | null;
  kind: "open" | "active" | "waiting" | "done" | "cancelled";
  hidden: boolean;
  /** The customer is told when a record gets here (repair tickets). */
  notify?: boolean;
  /** Hidden, yet a ticket still stands at it (the repair tickets list). */
  in_use?: boolean;
};

/** One move in a record's stage history, newest first. */
export type StageEvent = {
  to: string;
  from: string | null;
  name: string;
  name_en: string | null;
  public_note: string | null;
  internal_note?: string | null;
  user_name?: string | null;
  at: string | null;
};

/** A record's moves; `since`: when this database began recording them; `older`: the record is older,
 * so its moves before that aren't listed; `time_zone`: the workspace's, which times are read in. */
export type StageHistory = { items: StageEvent[]; since?: string | null; older?: boolean; time_zone?: string | null };

/** A stage's name in the screen's language: the English one on an English screen when it has one.
 * `fallback`: the names for an answer that carries no such stage. */
export function stageName(stages: readonly Stage[] | undefined, id: string, lang: "ar" | "en",
  fallback: Record<string, string> = {}): string {
  const stage = stages?.find((s) => s.id === id);
  if (stage) return (lang === "en" && stage.name_en) || stage.name;
  return fallback[id] ?? id;
}

/** When a record's stage history starts, and when each of its moves happened, in the screen's
 * language with Latin digits and the workspace's time zone: «25 ديسمبر 2026، 11:40 ص», "25 December
 * 2026, 11:40 AM" ("" when unknown). */
export function historyStart(iso: string | null | undefined, lang: "ar" | "en", timeZone?: string | null): string {
  return writeWhen(iso, lang, "long", timeZone);
}
