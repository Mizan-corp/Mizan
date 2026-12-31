import type { Person } from "./work";

export { HELP, LINE, PANEL, ROW } from "@app/framework/settings/SettingRow";

/** What the pieces of a person's page share. */
export const STAFF = "/settings/staff";
/** The server's (platform/auth/services/logins.py), which also refuses the passwords everyone uses. */
export const SHORTEST_PASSWORD = 8, SHORTEST_NAME = 3;
export const firstName = (p: Pick<Person, "full_name">) => p.full_name.trim().split(/\s+/)[0];

/** What the «مدير» switch gives: the money only to who runs it. */
export const managerSays = (permissions: string[]) => (permissions.includes("finance")
  ? "بيسحب من الخزنة، ويوافق على المرتجعات والخصومات، ويقفل ورديات غيره." : "بيوافق على المرتجعات والخصومات، ويقفل ورديات غيره.");
