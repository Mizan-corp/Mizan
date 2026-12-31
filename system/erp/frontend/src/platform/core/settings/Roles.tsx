import { UsersRound } from "lucide-react";
import { countForm } from "@app/lib/countForm";
import { useErpText } from "@app/lib/erpStrings";
import type { SettingsViewProps } from "@app/framework/settings/types";
import type { Shop } from "./Staff";
import { type Role, told } from "./work";

const MOST = 6;

/** What each role does, who has it, and what others ask about a role (a limit). */
export function Roles({ shop: { roles, people, branches }, about, aboutHelp }: { shop: Shop } & Pick<SettingsViewProps, "about" | "aboutHelp">) {
  const { t, tf, named, lang, en } = useErpText();
  const roleById = new Map(roles.map((r) => [r.id, r]));
  /** Who has it, as it is or as the start of a role of their own. */
  const holders = (role: Role) => people.filter((p) => p.is_active).flatMap((p) => {
    const theirs = (p.roles ?? []).map((r) => roleById.get(r.id));
    if (theirs.some((r) => r?.id === role.id)) return [`\u2068${p.full_name}\u2069`];
    return theirs.some((r) => r?.made_from === role.code) ? [tf("{name} (بصلاحيات خاصة)", { name: `\u2068${p.full_name}\u2069` })] : [];
  });
  const listed = roles.filter((r) => !r.made_from).map((role) => ({ role, who: holders(role) })).filter(({ role, who }) => role.here || who.length > 0);

  return (
    <div className="max-w-[47.5rem] space-y-3.5">
      <ul role="list" className="overflow-hidden rounded-lg border border-border bg-card">
        {listed.map(({ role, who }) => {
          const as = told(role, branches.length < 2 || null), name = named(as.name, as.name_en), asked = about("role", role.code, name);
          const rest = who.length - MOST;
          return (
            <li key={role.id} className="flex flex-col gap-x-6 gap-y-3 border-t border-border px-4 py-3.5 text-sm leading-relaxed first:border-t-0 sm:flex-row sm:items-center sm:justify-between sm:px-5">
              <div className="min-w-0">
                <p className="font-medium" lang={lang(name)}>{name}</p>
                <p className="text-[13px] text-muted-foreground">{(en ? as.about_en : as.about) ?? describe(role, tf)}</p>
                <p className="text-[13px] text-muted-foreground">
                  {who.length ? <><UsersRound className="me-1.5 inline size-3.5 align-[-2px]" role="img" aria-label={t("معاه")} />{who.slice(0, MOST).join(t("، "))}{rest > 0 && ` ${tf("و{n} كمان", { n: rest })}`}</> : t("محدش واخده دلوقتي")}
                </p>
              </div>
              <div className="shrink-0 empty:hidden">{asked}</div>
            </li>
          );
        })}
      </ul>
      {aboutHelp("role")}
    </div>
  );
}

/** A role the shop made has no sentence of its own. */
export const describe = (role: Role, tf: (ar: string, values: Record<string, string | number>) => string) =>
  tf(["دور عمله المحل، فيه صلاحية واحدة.", "دور عمله المحل، فيه صلاحيتين.", "دور عمله المحل، فيه {n} صلاحيات.", "دور عمله المحل، فيه {n} صلاحية."][countForm(role.grants.length)], { n: role.grants.length });
