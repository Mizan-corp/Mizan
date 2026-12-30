import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, Plus } from "lucide-react";
import { useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { Link } from "react-router-dom";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Button } from "@/components/kit/button";
import { Skeleton } from "@/components/kit/skeleton";
import { ErrorBox } from "@/components/ui";
import { FIELD } from "@app/framework/settings/SettingRow";
import type { SettingsViewProps } from "@app/framework/settings/types";
import { useErpText } from "@app/lib/erpStrings";
import { useTenantNav } from "@app/lib/tenant";
import { NewPerson } from "./NewPerson";
import { STAFF } from "./parts";
import { PersonPage } from "./Person";
import { Roles } from "./Roles";
import { type BranchRef, type JobTitle, type Permission, type Person, type Role, told } from "./work";
import "./strings";

/** From here on the list and the person stand side by side; below it each is a page. */
const BESIDE = "(min-width: 1024px)";
const beside = () => typeof matchMedia !== "function" || matchMedia(BESIDE).matches;
const watch = (heard: () => void) => {
  if (typeof matchMedia !== "function") return () => undefined;
  const media = matchMedia(BESIDE);
  media.addEventListener("change", heard);
  return () => media.removeEventListener("change", heard);
};

/** What every part of the page reads: who works here, and what there is to give them. */
export interface Shop { people: Person[]; roles: Role[]; permissions: Permission[]; titles: JobTitle[]; branches: BranchRef[] }

function useShop() {
  const people = useQuery({ queryKey: ["users"], queryFn: () => api.get<Person[]>("/users", { include_stopped: "true" }) });
  const roles = useQuery({ queryKey: ["authz", "roles"], queryFn: () => api.get<Role[]>("/authz/access/roles") });
  const permissions = useQuery({ queryKey: ["authz", "permissions"], queryFn: () => api.get<Permission[]>("/authz/access/permissions") });
  const titles = useQuery({ queryKey: ["authz", "positions"], queryFn: () => api.get<JobTitle[]>("/authz/access/positions") });
  const branches = useQuery({ queryKey: ["warehouses"], queryFn: () => api.get<BranchRef[]>("/stock/warehouses") });
  const all = [people, roles, permissions, titles, branches];
  // One and the same until something in it changes: what a person's page hands to the bar follows from it.
  const shop = useMemo<Shop | undefined>(() => people.data && roles.data && permissions.data && titles.data && branches.data
    && { people: people.data, roles: roles.data, permissions: permissions.data, titles: titles.data, branches: branches.data },
  [people.data, roles.data, permissions.data, titles.data, branches.data]);
  return { shop, failed: !shop && all.some((q) => q.isError), again: () => all.forEach((q) => { if (q.isError) void q.refetch(); }) };
}

/** Who works here: the list, one of them, and the roles they can have. */
export default function Staff({ path, about, aboutHelp, onWork }: SettingsViewProps) {
  const { t } = useErpText();
  const { tenantTo } = useTenantNav();
  const { shop, failed, again } = useShop();
  const [adding, setAdding] = useState(false);
  const wide = useSyncExternalStore(watch, beside);
  const onRoles = path === "roles";
  // Another person starts at their top; back on a phone, the list is where it was left.
  const before = useRef(path), left = useRef(0);
  useLayoutEffect(() => {
    if (before.current === path) return;
    before.current = path;
    window.scrollTo(0, path || wide ? 0 : left.current);
  }, [path, wide]);
  const opened = shop?.people.find((p) => p.id === path);
  // Beside the list someone is always open: first whoever can't work yet.
  const shown = opened ?? (wide && !path ? shop?.people.find((p) => p.needs_branch) ?? shop?.people.find((p) => p.is_active && !p.owner_account_id) ?? shop?.people[0] : undefined);

  const tab = (to: string, name: string, on: boolean) => (
    <Link to={tenantTo(to)} aria-current={on ? "page" : undefined}
      className={cn("-mb-px flex min-h-11 items-center border-b-2 px-3 text-sm transition-colors focus-visible:outline-2 focus-visible:outline-ring lg:min-h-10",
        on ? "border-primary font-medium text-primary" : "border-transparent text-muted-foreground hover:text-foreground")}>{name}</Link>
  );
  const tabs = (
    <nav aria-label={t("الموظفين والأدوار")} className={cn("flex gap-1 border-b border-border", onRoles ? "max-w-[47.5rem]" : path && "max-lg:hidden")}>
      {tab(STAFF, t("الموظفين"), !onRoles)}
      {tab(`${STAFF}/roles`, t("الأدوار"), onRoles)}
    </nav>
  );

  if (failed) return <div className="space-y-5">{tabs}<div className="max-w-[47.5rem]"><ErrorBox message={t("الموظفين ماتحمّلوش.")} onRetry={again} /></div></div>;
  if (!shop) {
    return (
      <div className="space-y-5">{tabs}
        <div role="status" aria-label={t("جاري التحميل")} className={cn(!onRoles && "gap-6 lg:grid lg:grid-cols-[17rem_minmax(0,1fr)]")}>
          <Skeleton className={cn("h-72 w-full rounded-lg", onRoles && "max-w-[47.5rem]")} />
          {!onRoles && <div className="space-y-5 max-lg:hidden"><Skeleton className="h-32 w-full rounded-lg" /><Skeleton className="h-64 w-full rounded-lg" /></div>}
        </div>
      </div>
    );
  }
  if (onRoles) return <div className="space-y-5">{tabs}<Roles shop={shop} about={about} aboutHelp={aboutHelp} /></div>;
  return (
    <div className="space-y-5">
      {tabs}
      <div className="items-start gap-6 lg:grid lg:grid-cols-[17rem_minmax(0,1fr)]">
        <div className={cn("flex flex-col gap-3 lg:sticky lg:top-20 lg:max-h-[calc(100dvh-6.5rem)]", path && "max-lg:hidden")} onClickCapture={() => { left.current = window.scrollY; }}>
          <Button className="h-11 w-full shrink-0 lg:h-10" onClick={() => setAdding(true)}><Plus className="size-4" aria-hidden />{t("موظف جديد")}</Button>
          <People people={shop.people} roles={shop.roles} one={shop.branches.length < 2} current={shown?.id} />
        </div>
        {shown ? <PersonPage key={shown.id} person={shown} shop={shop} about={about} onWork={onWork} alone={!wide} />
          : path && <Gone />}
      </div>
      <NewPerson shop={shop} open={adding} onClose={() => setAdding(false)} />
    </div>
  );
}

/** An address of someone who isn't here (any more). */
function Gone() {
  const { t } = useErpText();
  const { tenantTo } = useTenantNav();
  return (
    <div className="rounded-lg border border-dashed border-border px-5 py-8 text-center text-sm text-muted-foreground">
      <p>{t("مفيش موظف بالعنوان ده.")}</p>
      <Button variant="outline" className="mt-4 h-11 bg-card lg:hidden" nativeButton={false} render={<Link to={tenantTo(STAFF)} />}>{t("كل الموظفين")}</Button>
    </div>
  );
}

const MANY = 10;

function People({ people, roles, one, current }: { people: Person[]; roles: Role[]; one: boolean; current?: string }) {
  const { t, named, lang, en } = useErpText();
  const { tenantTo } = useTenantNav();
  const [find, setFind] = useState("");
  const Open = en ? ChevronRight : ChevronLeft;
  const typed = find.trim().toLowerCase();
  const here = useRef<HTMLAnchorElement>(null);
  // In braces: some browsers answer with a promise, and an effect may not return one.
  useEffect(() => { here.current?.scrollIntoView({ block: "nearest" }); }, []);
  const listed = people.filter((p) => !typed || p.full_name.toLowerCase().includes(typed) || p.username.toLowerCase().includes(typed));
  /** The role someone works as; one of their own goes by the role it was made from. */
  const roleOf = (p: Person) => {
    const theirs = p.roles?.map((r) => roles.find((x) => x.id === r.id)).find(Boolean);
    const role = roles.find((r) => r.code === theirs?.made_from) ?? theirs;
    const as = role && told(role, one || !!p.all_branches);
    return as ? named(as.name, as.name_en) : t("من غير دور");
  };
  const where = (p: Person) => (p.needs_branch ? <span className="text-warning-ink">{t("من غير فرع")}</span>
    : p.all_branches ? t("كل الفروع") : p.branches?.length ? <bdi>{p.branches.map((b) => b.name).join(t("، "))}</bdi> : null);

  return (
    <>
      {people.length > MANY && <input type="search" aria-label={t("دوّر على موظف")} placeholder={t("دوّر على موظف")} value={find} onChange={(e) => setFind(e.target.value)} className={cn(FIELD, "h-11 shrink-0 lg:h-10")} />}
      {listed.length ? (
        <ul role="list" className="min-h-0 overflow-x-hidden rounded-lg border border-border bg-card lg:overflow-y-auto">
          {listed.map((p) => {
            const at = where(p), role = p.owner_account_id ? t("صاحب المحل") : roleOf(p);
            return (
              <li key={p.id} className="border-t border-border first:border-t-0">
                <Link ref={p.id === current ? here : undefined} to={tenantTo(`${STAFF}/${p.id}`)} aria-current={p.id === current ? "true" : undefined}
                  className={cn("flex min-h-15 items-center gap-3 px-3.5 py-2.5 text-sm transition-colors hover:bg-secondary/40 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring", p.id === current && "lg:bg-secondary lg:hover:bg-secondary")}>
                  <span aria-hidden className={cn("grid size-9 shrink-0 place-items-center rounded-full bg-secondary font-medium", p.id === current && "lg:bg-card", !p.is_active && "bg-muted text-muted-foreground")}>{[...p.full_name.trim()][0]}</span>
                  <span className={cn("min-w-0 flex-1", !p.is_active && "text-muted-foreground")}>
                    {/* Its own direction: a name in the other language is cut at its end, not at its start. */}
                    <span className="flex font-medium"><span dir="auto" className="min-w-0 truncate"><span lang={lang(p.full_name)}>{p.full_name}</span></span></span>
                    <span className="line-clamp-2 text-[13px] leading-snug text-muted-foreground"><span lang={lang(role)}>{role}</span>{at && <> · {at}</>}</span>
                  </span>
                  {!p.is_active && <span className="shrink-0 text-[13px] text-muted-foreground">{t("موقوف")}</span>}
                  <Open className="size-4 shrink-0 text-muted-foreground lg:hidden" aria-hidden />
                </Link>
              </li>
            );
          })}
        </ul>
      ) : <p className="rounded-lg border border-dashed border-border px-4 py-6 text-center text-sm text-muted-foreground">{t("مفيش موظف بالاسم ده.")}</p>}
    </>
  );
}
