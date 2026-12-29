import type { Person } from "./work";

/** What the pieces of a person's page share. */
export const PANEL = "overflow-hidden rounded-lg border border-border bg-card";
export const ROW = "border-t border-border px-4 py-3.5 text-sm leading-relaxed first:border-t-0 sm:px-5";
export const HELP = "text-[13px] leading-relaxed text-muted-foreground";
export const STAFF = "/settings/staff";
/** The server's (platform/auth/services/logins.py), which also refuses the passwords everyone uses. */
export const SHORTEST_PASSWORD = 8, SHORTEST_NAME = 3;
export const ACCOUNTS = "بيشوف حسابات كل الفروع، وبيضيف ويعدّل في اللي تختاره بس.";
export const firstName = (p: Pick<Person, "full_name">) => p.full_name.trim().split(/\s+/)[0];
