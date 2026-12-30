import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronDown, CircleAlert, ExternalLink, KeyRound } from "lucide-react";
import { useEffect, useId, useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError } from "@/lib/api";
import { appUrl } from "@/lib/urls";
import { cn } from "@/lib/utils";
import { useAuth } from "@/stores/auth";
import { Button, buttonVariants } from "@/components/kit/button";
import { Skeleton } from "@/components/kit/skeleton";
import { Spinner } from "@/components/kit/spinner";
import { ErrorBox, useToast } from "@/components/ui";
import { Editor } from "@app/framework/settings/Editor";
import { useWithin } from "@app/framework/settings/place";
import { EDGE, FIELD } from "@app/framework/settings/SettingRow";
import type { SettingsViewProps } from "@app/framework/settings/types";
import { IS_ON_PREMISE } from "@app/lib/deployment";
import { useErpText } from "@app/lib/erpStrings";
import { useTenantNav } from "@app/lib/tenant";
import { Chips } from "./Chips";
import { EveryBranch } from "./EveryBranch";
import { firstName, HELP, PANEL, ROW, SHORTEST_PASSWORD, STAFF } from "./parts";
import { Rights } from "./Rights";
import { describe } from "./Roles";
import { Says } from "./Says";
import type { Shop } from "./Staff";
import { StopAccessDialog } from "./StopAccess";
import { after, changes, type Draft, everywhere, held, manages, type Person, type PersonFile, type Role, told, UNTOUCHED, type Work, worksInBranch } from "./work";

/** One person: where they work, as what, what they may do, their password, and stopping them. `alone`: on a
 * page of its own, with the list one step back. */
export function PersonPage({ person, shop, about, onWork, alone }: { person: Person; shop: Shop; alone: boolean } & Pick<SettingsViewProps, "about" | "onWork">) {
  const { t, tf } = useErpText();
  const work = useQuery({ queryKey: ["user-work", person.id], queryFn: () => api.get<Work>(`/users/${person.id}/work`) });
  useWithin(alone ? person.full_name : undefined, STAFF);

  if (work.isPending) return <div role="status" aria-label={t("جاري التحميل")} className="max-w-[47.5rem] space-y-5 lg:max-w-none"><Skeleton className="h-32 w-full rounded-lg" /><Skeleton className="h-20 w-full rounded-lg" /><Skeleton className="h-72 w-full rounded-lg" /></div>;
  if (work.isError) return <div className="max-w-[47.5rem]"><ErrorBox message={tf("بيانات {name} ماتحمّلتش.", { name: `\u2068${person.full_name}\u2069` })} onRetry={() => work.refetch()} /></div>;
  return <PersonWork person={person} shop={shop} now={work.data} about={about} onWork={onWork} />;
}

function PersonWork({ person, shop, now, about, onWork }: { person: Person; shop: Shop; now: Work } & Pick<SettingsViewProps, "about" | "onWork">) {
  const { t, tf } = useErpText();
  const { tenantTo } = useTenantNav();
  const qc = useQueryClient();
  const me = useAuth((s) => s.user?.id === person.id);
  const { roles } = shop;
  const [draft, setDraft] = useState<Draft>(UNTOUCHED);
  const change = (more: Partial<Draft>) => setDraft((d) => ({ ...d, ...more }));
  const next = after(now, draft, roles, shop.permissions), diff = changes(now, next);
  const role = roles.find((r) => r.id === next.role_id);
  const owner = !!person.owner_account_id, locked = now.locked || !person.is_active;
  const all = everywhere(next, shop.permissions), managing = manages(next, shop.permissions);
  const anywhere = held(next, roles), marked = next.all_branches && !next.one_place;
  // Only who has every branch gives them all; the rest put people in their own.
  const gives = useAuth((s) => !!s.user?.all_branches) && !now.one_place && manages({ permissions: anywhere, is_manager: next.is_manager }, shop.permissions);
  const branches = shop.branches.filter((b) => b.mine !== false || next.warehouse_ids.includes(b.id));

  // The page's own bar says what changes, and saves it.
  useEffect(() => {
    onWork(!diff.count ? null : {
      count: diff.count,
      says: <Says person={person} shop={shop} now={now} next={next} />,
      save: async () => {
        const { locked: _, role_code: __, one_place: ___, file: ____, ...body } = next;
        try {
          qc.setQueryData(["user-work", person.id], await api.put<Work>(`/users/${person.id}/work`, body));
          setDraft(UNTOUCHED);
        } catch (e) {
          // Someone else changed them: what is said to change has to be over how they are now.
          if (e instanceof ApiError && e.status === 409) await qc.invalidateQueries({ queryKey: ["user-work", person.id] });
          throw e;
        }
      },
      discard: () => setDraft(UNTOUCHED),
    });
    // What it says and saves follows from these alone.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [draft, now, person, shop, onWork]);
  useEffect(() => () => onWork(null), [onWork]);

  const head = (
    <div className="flex items-baseline justify-between gap-4 px-4 pt-3.5 pb-2.5 sm:px-5">
      <h2 className="min-w-0 text-base font-semibold"><bdi>{person.full_name}</bdi></h2>
      <span className="min-w-0 truncate text-[13px] text-muted-foreground"><bdi dir="ltr">{person.username}</bdi></span>
    </div>
  );
  return (
    <div className="max-w-[47.5rem] space-y-5 lg:max-w-none">
      {!person.is_active && !now.locked && <p role="status" className="flex items-start gap-2.5 rounded-lg border border-border bg-muted px-4 py-3 text-sm"><CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden />{t("دخوله متوقف. اللي تحت ده يرجع له زي ما هو لما ترجّع دخوله.")}</p>}
      {now.locked && !owner && <p role="status" className="flex items-start gap-2.5 rounded-lg border border-border bg-muted px-4 py-3 text-sm"><CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden />{t("صلاحياته أكتر من صلاحياتك، فتقدر تشوفها بس. اللي يغيّرها المدير العام.")}</p>}

      <section className={PANEL}>
        {head}
        {owner ? (
          <div className={cn(ROW, "space-y-3")}>
            <p>{t("ده صاحب المحل: معاه كل الصلاحيات في كل الفروع.")} {!IS_ON_PREMISE && t("بياناته وكلمة سره من لوحة المالك.")}</p>
            {me && !IS_ON_PREMISE && <Button variant="outline" className="h-11 bg-card md:h-10" nativeButton={false} render={<a href={appUrl("owner", "/")} />}>{t("افتح لوحة المالك")}<ExternalLink className="size-4" aria-hidden /></Button>}
          </div>
        ) : (
          <div role="group" aria-label={t("الفرع")} className={cn(ROW, "grid gap-x-6 gap-y-2.5 md:grid-cols-[11rem_minmax(0,1fr)]")}>
            <div><p className="font-medium">{t("الفرع")}</p>{!all && <p className={HELP}>{t(managing ? "بيدير الفروع اللي تختارها بس." : "مكان البيع وفتح الوردية.")}</p>}</div>
            <div className="space-y-2.5">
              {gives && <EveryBranch permissions={anywhere} checked={next.all_branches} disabled={locked} onChange={(every) => change({ every })} />}
              {all && !next.other_role_ids.length ? !gives && <p className="md:pt-0.5">{t("بيشتغل في كل الفروع.")}</p> : <>
                {all && <p className={HELP}>{t("دوره بيوصّله لكل الفروع. اللي تختاره هنا يمشي لما يشتغل بدور تاني.")}</p>}
                {!all && marked && <p className={HELP}>{t("«كل الفروع» لما يشتغل بدور بيدير. في دوره ده بيشتغل في اللي تختاره هنا.")}</p>}
                {!all && worksInBranch(next.permissions) && !next.warehouse_ids.length && shop.branches.length > 0 && (
                  <p className="flex items-start gap-2.5 rounded-lg bg-warning/10 px-3 py-2.5 text-warning-ink"><CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden />{t("من غير فرع مفيش بيع ولا وردية. اختار فرع أو أكتر.")}</p>
                )}
                {shop.branches.length ? <Chips options={branches} value={next.warehouse_ids} disabled={locked} onChange={(branches) => change({ branches })} />
                  : <p>{t("لسه مفيش فروع. أول فرع تضيفه هيشتغل فيه على طول.")} <Link to={tenantTo("/settings/branches")} className="font-medium text-primary underline underline-offset-4">{t("الفروع والمخازن")}</Link></p>}
              </>}
            </div>
          </div>
        )}
        {now.file && (!owner || now.file.name) && <File file={now.file} />}
      </section>

      {!owner && <RolePanel role={role} every={all} asked={!now.one_place} chosen={next.role_id} roles={roles} locked={locked} onChoose={(id) => setDraft((d) => ({ ...d, role: id === now.role_id && sameGrants(now, roles) ? undefined : id, flips: {} }))} />}
      {!owner && <Rights person={person} shop={shop} now={now} next={next} draft={draft} role={role} locked={locked} onDraft={setDraft} limits={draft.role || !role || role.code === now.role_code ? null : about("role", now.role_code!, person.full_name, (p) => next.permissions.includes(p))} />}
      {(!owner || me) && <More shop={shop} next={next} role={role} locked={locked} onChange={change} />}
      {!owner && !now.locked && <Access person={person} sells={next.permissions.includes("pos")} me={me} />}
      {owner && !me && !now.locked && <p className={HELP}>{tf("بيانات {name} بيغيّرها هو بس.", { name: firstName(person) })}</p>}
    </div>
  );
}

function File({ file }: { file: PersonFile }) {
  const { named, lang } = useErpText();
  const { tenantTo } = useTenantNav();
  const can = useAuth((s) => s.can);
  return (
    <div className={cn(ROW, "flex items-center justify-between gap-5")}>
      <div className="min-w-0">
        <p className="font-medium">{named(file.title, file.title_en)}</p>
        <p className={HELP}>{file.name ? <><bdi lang={lang(file.name)}>{file.name}</bdi>{file.about && <> · <bdi lang={lang(file.about)}>{file.about}</bdi></>}</> : named(file.none, file.none_en)}</p>
      </div>
      {can(file.permission) && <Link to={tenantTo(file.to)} className={buttonVariants({ variant: "outline", className: "h-11 shrink-0 bg-card md:h-10" })}>{named(file.action, file.action_en)}</Link>}
    </div>
  );
}

/** Their permissions are their role's, no more and no less. */
const sameGrants = (work: Work, roles: Role[]) => roles.find((r) => r.id === work.role_id)?.code === work.role_code;

/** `every`: they work in all the branches. `asked`: the shop has more than one, so a manager may be one's or all of theirs. */
function RolePanel({ role, every, asked, chosen, roles, locked, onChoose }: { role?: Role; every: boolean; asked: boolean; chosen: string | null; roles: Role[]; locked: boolean; onChoose: (id: string) => void }) {
  const { t, tf, named, lang, en } = useErpText();
  const id = useId();
  const [open, setOpen] = useState(!role);
  const as = (r: Role) => told(r, r.id === chosen ? every : asked ? null : true);
  const says = (r: Role) => { const a = as(r); return (en ? a.about_en : a.about) ?? describe(r, tf); };
  const offered = roles.filter((r) => !r.made_from && (r.here || r.id === chosen));
  const name = role ? named(as(role).name, as(role).name_en) : t("من غير دور");
  return (
    <section className={PANEL} aria-labelledby={`${id}-role`}>
      <div className="flex items-center justify-between gap-4 px-4 py-3.5 sm:px-5">
        <div className="min-w-0">
          <h2 id={`${id}-role`} className="text-base font-semibold">{t("الدور:")} <span lang={lang(name)}>{name}</span></h2>
          {role && <p className={HELP}>{says(role)}</p>}
        </div>
        {!locked && <Button type="button" variant="outline" aria-expanded={open} aria-controls={`${id}-roles`} className="h-11 shrink-0 bg-card md:h-10" onClick={() => setOpen(!open)}>{t(open ? "خلاص" : "غيّره")}</Button>}
      </div>
      {open && !locked && (
        <div id={`${id}-roles`} role="radiogroup" aria-labelledby={`${id}-role`} className="border-t border-border">
          {offered.map((r) => {
            const label = named(as(r).name, as(r).name_en), off = r.id !== chosen && !r.may_give;
            return (
              <label key={r.id} className={cn(ROW, "relative flex items-start gap-3 has-focus-visible:outline-2 has-focus-visible:-outline-offset-2 has-focus-visible:outline-ring", off ? "opacity-60" : "cursor-pointer hover:bg-secondary/40", r.id === chosen && "bg-secondary/50")}>
                <input type="radio" name={`${id}-is`} checked={r.id === chosen} disabled={off} onChange={() => onChoose(r.id)} className="mt-1 size-4 shrink-0 accent-primary" />
                <span className="min-w-0"><span className="block font-medium" lang={lang(label)}>{label}</span><span className={cn("block", HELP)}>{off ? t("فيه صلاحيات مش مع دورك إنت.") : says(r)}</span></span>
              </label>
            );
          })}
        </div>
      )}
    </section>
  );
}

/** What few people need: a job title, and more than one role. */
function More({ shop, next, role, locked, onChange }: { shop: Shop; next: Work; role?: Role; locked: boolean; onChange: (more: Partial<Draft>) => void }) {
  const { t, tf, named, lang } = useErpText();
  const id = useId();
  const [open, setOpen] = useState(false);
  const title = shop.titles.find((x) => x.id === next.position_id);
  const others = shop.roles.filter((r) => r.id !== next.role_id && (next.other_role_ids.includes(r.id) || (!r.made_from && r.here)));
  const called = (r: Role) => { const as = told(r, next.all_branches || next.one_place); return { name: named(as.name, as.name_en) }; };
  const suggested = title && !title.suggested_role_ids.includes(next.role_id ?? "") ? shop.roles.find((r) => r.id === title.suggested_role_ids[0] && r.here && r.may_give) : undefined;
  const group = (label: string, titles: typeof shop.titles) => titles.length > 0 && (
    <optgroup label={label}>{titles.map((x) => <option key={x.id} value={x.id} lang={lang(named(x.name, x.name_en))}>{named(x.name, x.name_en)}</option>)}</optgroup>
  );
  const now = [title && named(title.name, title.name_en), next.other_role_ids.length > 0 && t("أكتر من دور")].filter(Boolean).join(t("، "));
  return (
    <section className={PANEL}>
      <button type="button" aria-expanded={open} aria-controls={`${id}-more`} onClick={() => setOpen(!open)}
        className="flex min-h-14 w-full items-center justify-between gap-4 px-4 text-start focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring sm:px-5">
        <span className="shrink-0 text-base font-semibold">{t("متقدّم")}</span>
        <span className="flex min-w-0 items-center gap-2.5 text-muted-foreground">
          {!open && <span className="truncate text-[13px]">{now || t("المسمى الوظيفي، أكتر من دور")}</span>}
          <ChevronDown className={cn("size-4 shrink-0 transition-transform", open && "rotate-180")} aria-hidden />
        </span>
      </button>
      {open && (
        <div id={`${id}-more`} className="border-t border-border">
          <div className={cn(ROW, "grid gap-x-6 gap-y-2.5 md:grid-cols-[11rem_minmax(0,1fr)]")}>
            <div><label htmlFor={`${id}-title`} className="font-medium">{t("المسمى الوظيفي")}</label><p className={HELP}>{t("اسم وظيفته بس. الصلاحيات من الدور.")}</p></div>
            <div>
              <select id={`${id}-title`} value={next.position_id ?? ""} disabled={locked} onChange={(e) => onChange({ position: e.target.value || null })} className={cn(FIELD, "h-11 md:h-10")}>
                <option value="">{t("من غير مسمى")}</option>
                {group(t("وظايف نشاطك"), shop.titles.filter((x) => x.here && x.standard && x.activity !== "general"))}
                {group(t("وظايف عامة"), shop.titles.filter((x) => x.standard && x.activity === "general"))}
                {group(t("وظايف ضافها المحل"), shop.titles.filter((x) => !x.standard))}
                {group(t("مش من نشاطك"), shop.titles.filter((x) => !x.here && x.id === next.position_id))}
              </select>
              {suggested && !locked && (
                <button type="button" onClick={() => onChange({ role: suggested.id, flips: {} })} className={cn("mt-2 block min-h-11 w-full rounded-lg border border-dashed px-3 py-2 text-start text-[13px] transition-colors hover:bg-secondary/50 focus-visible:outline-2 focus-visible:outline-ring md:min-h-0", EDGE)}>
                  {tf("دوره غالبًا «{role}». اضغط هنا لو عايز تدّيهوله.", { role: named(suggested.name, suggested.name_en) })}
                </button>
              )}
            </div>
          </div>
          <div role="group" aria-labelledby={`${id}-others`} className={cn(ROW, "grid gap-x-6 gap-y-2.5 md:grid-cols-[11rem_minmax(0,1fr)]")}>
            <div><p id={`${id}-others`} className="font-medium">{t("أدوار تانية")}</p><p className={HELP}>{t("بيشتغل بواحد في المرة، وبيبدّل من اسمه فوق.")}</p></div>
            <Chips options={others.map((r) => ({ id: r.id, ...called(r), disabled: !next.other_role_ids.includes(r.id) && !r.may_give }))} value={next.other_role_ids} disabled={locked || !role} onChange={(ids) => onChange({ others: ids })} />
          </div>
        </div>
      )}
    </section>
  );
}

/** Signing in: a new password, and stopping them or letting them back in. These act at once. */
function Access({ person, sells, me }: { person: Person; sells: boolean; me: boolean }) {
  const { t, tf } = useErpText();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [naming, setNaming] = useState(false);
  const [stopping, setStopping] = useState(false);
  const back = useMutation({
    mutationFn: () => api.put(`/users/${person.id}/access`, { active: true }),
    onSuccess: () => { toast("success", tf("{name} يقدر يدخل دلوقتي.", { name: person.full_name })); void qc.invalidateQueries(); },
  });
  return (
    <section className={PANEL}>
      <div className={cn(ROW, "flex items-center justify-between gap-5")}>
        <div className="min-w-0"><p className="font-medium">{t("كلمة السر")}</p><p className={HELP}>{t("لو نسيها، أو عايز تخرّجه من كل الأجهزة.")}</p></div>
        <Button variant="outline" className="h-11 shrink-0 bg-card md:h-10" onClick={() => setNaming(true)}><KeyRound className="size-4 max-sm:hidden" aria-hidden />{t("كلمة سر جديدة")}</Button>
      </div>
      {!me && (
        <div className={cn(ROW, "flex items-center justify-between gap-5")}>
          <div className="min-w-0"><p className="font-medium">{t(person.is_active ? "وقف الدخول" : "الدخول متوقف")}</p><p className={HELP}>{t("فواتيره وورديته بتفضل محفوظة باسمه.")}</p>
            {back.isError && <p role="alert" className="text-[13px] text-destructive-ink">{(back.error as Error).message}</p>}</div>
          {person.is_active ? <Button variant="outline" className="h-11 shrink-0 bg-card text-destructive-ink hover:text-destructive-ink md:h-10" onClick={() => setStopping(true)}>{t("وقّف دخوله")}</Button>
            : <Button variant="outline" className="h-11 shrink-0 bg-card md:h-10" disabled={back.isPending} onClick={() => back.mutate()}>{back.isPending ? <Spinner /> : t("رجّع دخوله")}</Button>}
        </div>
      )}
      <Editor title={tf("كلمة سر جديدة: {name}", { name: person.full_name })} open={naming} onClose={() => setNaming(false)}><NewPassword person={person} onDone={() => setNaming(false)} /></Editor>
      {stopping && <StopAccessDialog user={person} sells={sells} onClose={() => setStopping(false)} />}
    </section>
  );
}

function NewPassword({ person, onDone }: { person: Person; onDone: () => void }) {
  const { t, tf } = useErpText();
  const { toast } = useToast();
  const id = useId();
  const [password, setPassword] = useState("");
  const [short, setShort] = useState(false);
  const save = useMutation({
    mutationFn: (new_password: string) => api.post(`/users/${person.id}/reset-password`, { new_password }),
    onSuccess: () => { toast("success", tf("كلمة سر {name} اتغيّرت.", { name: person.full_name })); onDone(); },
  });
  return (
    <form noValidate className="space-y-4" onSubmit={(e) => {
      e.preventDefault();
      if (password.length < SHORTEST_PASSWORD) { setShort(true); document.getElementById(id)?.focus(); return; }
      if (!save.isPending) save.mutate(password);
    }}>
      <div>
        <label htmlFor={id} className="mb-1.5 block text-sm font-medium">{t("كلمة السر الجديدة")}</label>
        <input id={id} dir="ltr" autoFocus autoComplete="off" autoCapitalize="none" spellCheck={false} maxLength={128} value={password} onChange={(e) => { setPassword(e.target.value); setShort(false); }}
          aria-invalid={short || undefined} aria-describedby={`${id}-says`} className={cn(FIELD, "h-11 rtl:text-right md:h-10")} />
        <p id={`${id}-says`} role={short ? "alert" : undefined} className={cn("mt-1.5 text-[13px]", short ? "text-destructive-ink" : "text-muted-foreground")}>
          {short ? t("8 حروف أو أرقام على الأقل.") : t("بتقولها له عشان يدخل بيها، وبيخرج دلوقتي من كل الأجهزة.")}
        </p>
      </div>
      {save.isError && <p role="alert" className="text-[13px] text-destructive-ink">{(save.error as Error).message || t("ماتحفظش. جرّب تاني.")}</p>}
      <div className="flex gap-2 pt-1">
        <Button type="submit" className="h-11 px-7 max-sm:flex-1 md:h-10 md:px-5" disabled={save.isPending}>{t(save.isPending ? "بنحفظ…" : "احفظ")}</Button>
        <Button type="button" variant="outline" className="h-11 bg-card px-6 max-sm:flex-1 md:h-10 md:px-4" onClick={onDone}>{t("إلغاء")}</Button>
      </div>
    </form>
  );
}
