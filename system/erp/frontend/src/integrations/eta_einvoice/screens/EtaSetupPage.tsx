/**
 * The tax authority's e-receipt, the set-up (ETA slice R1): five steps a shop finishes before its first
 * receipt, each saying what it still needs. Nothing is sent yet, and the page says so.
 * /eta, in no menu; the server answers 404 to every workspace it isn't on for (ETA_WORKSPACES).
 */
import { useId, useState, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Trash2 } from "lucide-react";
import { Button, Card, ConfirmDialog, Empty, ErrorBox, Input, Select } from "@/components/ui";
import { Skeleton } from "@/components/kit/skeleton";
import { Switch } from "@/components/kit/switch";
import { useTranslation } from "@/i18n";
import { api, ApiError, isUnreachable } from "@/lib/api";
import { date } from "@/lib/format";
import { dataLang } from "@app/lib/erpStrings";
import { TenantLink } from "@app/lib/tenant";

type StepId = "tax_number" | "profile" | "branches" | "tills" | "connection";
const PROFILE = ["trade_name", "activity_code", "start_date"] as const;
const ADDRESS = ["code", "governate", "region_city", "street", "building_number"] as const;
type ProfileField = (typeof PROFILE)[number];
type Address = Record<(typeof ADDRESS)[number], string>;
interface Branch { id: string; name: string; sells: boolean; registered: Address | null }
interface Till { id: string; warehouse_id: string; name: string; serial: string; active: boolean }
interface Connection { state: "none" | "saved" | "ended" | "unreadable"; client_id_end: string | null; expires_on: string | null; days_left: number | null; saved_at: string | null }
interface Setup {
  environment: "preprod" | "production"; sending: boolean; ready: boolean; steps: { id: StepId; done: boolean; missing: string[] }[];
  tax_number: string | null; profile: Record<ProfileField, string | null>; branches: Branch[]; tills: Till[]; connection: Connection;
}

const S = {
  ar: {
    title: "الإيصال الإلكتروني", intro: "الخطوات اللي محلك محتاجها عشان يصدر إيصالات إلكترونية لمصلحة الضرائب.",
    notYet: "ميزان لسه مش بيبعت أي حاجة لمصلحة الضرائب. الصفحة دي بتجهّز بيانات محلك بس، ولو عليك التزام بالإيصال الإلكتروني كمّل بطريقتك الحالية.",
    progress: (done: number, all: number) => `خلص ${done} من ${all} خطوات`, done: "تمت", todo: "ناقصة",
    save: "حفظ", saving: "بيتحفظ…", cancel: "إلغاء", offline: "مفيش اتصال بالسيرفر. اللي كتبته لسه موجود، جرّب تاني.",
    error: "تعذر تحميل بيانات الإيصال الإلكتروني.", missing: "الصفحة دي مش موجودة",
    step: { tax_number: "الرقم الضريبي", profile: "بيانات المحل", branches: "الفروع", tills: "نقط البيع", connection: "بيانات الربط" },
    noTax: "لسه مش مكتوب", taxWhere: "بيتكتب مرة واحدة في الإعدادات، في صفحة", settings: "الضريبة والعملة",
    f: { trade_name: "الاسم التجاري", activity_code: "كود النشاط", start_date: "تاريخ بداية الإصدار", code: "كود الفرع", governate: "المحافظة",
      region_city: "المدينة أو الحي", street: "الشارع", building_number: "رقم المبنى" },
    profileHint: { trade_name: "زي ما هو مسجل في مصلحة الضرائب بالظبط.", activity_code: "4 أرقام، من بياناتك على موقع الضرائب.", start_date: "أول يوم محلك هيصدر فيه إيصالات إلكترونية." },
    branchesHint: "الكود والعنوان لازم يبقوا زي المسجل في مصلحة الضرائب. لو مختلفين الإيصالات ممكن تترفض.",
    noBranches: "مفيش فروع شغالة عندك.", storeOnly: "مفيش بيع من المخزن ده لحد دلوقتي، فمش محتاج تسجيل.", codeIs: "كود", notRegistered: "البيانات لسه ناقصة",
    add: "إضافة", edit: "تعديل", addFor: (b: string) => `إضافة بيانات ${b}`, editFor: (b: string) => `تعديل بيانات ${b}`,
    address: (a: Address) => `${a.building_number} ${a.street}، ${a.region_city}، ${a.governate}`,
    tillsHint: "سجّل نقطة البيع على موقع الضرائب الأول، وبعدها اكتبها هنا بنفس الرقم المسلسل. كل فرع بيبيع محتاج واحدة مفعّلة على الأقل.",
    till: { branch: "الفرع", name: "الاسم", serial: "الرقم المسلسل" }, noTills: "مفيش نقط بيع مكتوبة لسه.", active: "مفعّلة على موقع الضرائب", inactive: "لسه مش مفعّلة على موقع الضرائب",
    activeFor: (t: string) => `${t} مفعّلة على موقع الضرائب`, remove: "شيل", removeFor: (t: string) => `شيل ${t}`,
    removeTill: (t: string) => `هتشيل «${t}» من ميزان. تسجيلها على موقع الضرائب هيفضل زي ما هو.`,
    connectionHint: "سجّل ميزان على موقع الضرائب كنظام محاسبي (ERP)، وانسخ البيانات اللي هتظهرلك هنا بنفسك. متبعتهاش لحد على واتساب أو بالبريد.",
    end: "تاريخ الانتهاء", endHint: "تاريخ انتهاء الـ Client Secret على موقع الضرائب.", replace: "تغيير", removeConnection: "هتشيل بيانات الربط من ميزان. لو احتجتها تاني هتكتبها من جديد.",
    kept: "محفوظة ومشفّرة. محدش يقدر يشوفها تاني من ميزان.", idEnds: "الـ Client ID آخره", endsOn: "بتنتهي",
    test: "البيانات دي لازم تكون من الموقع التجريبي لمصلحة الضرائب.",
    ending: (n: number) => n === 0 ? "بيانات الربط بتنتهي النهاردة. هات بيانات جديدة من موقع الضرائب واكتبها هنا." : n === 1 ? "بيانات الربط بتنتهي بكرة. هات بيانات جديدة من موقع الضرائب واكتبها هنا."
      : `بيانات الربط بتنتهي ${n === 2 ? "بعد يومين" : n <= 10 ? `بعد ${n} أيام` : `بعد ${n} يوم`}. هات بيانات جديدة من موقع الضرائب واكتبها هنا.`,
    ended: "بيانات الربط انتهت. هات بيانات جديدة من موقع الضرائب واكتبها هنا.", unreadable: "بيانات الربط المحفوظة مش بتتفتح. اكتبها من جديد.",
  },
  en: {
    title: "E-receipts", intro: "What your shop needs before it can issue e-receipts to the tax authority.",
    notYet: "Mizan doesn't send anything to the tax authority yet. This page only prepares your shop's details. If you're already required to issue e-receipts, keep using your current way.",
    progress: (done: number, all: number) => `${done} of ${all} steps done`, done: "Done", todo: "To do",
    save: "Save", saving: "Saving…", cancel: "Cancel", offline: "Can't reach the server. What you wrote is still here, try again.",
    error: "Couldn't load the e-receipt details.", missing: "This page doesn't exist",
    step: { tax_number: "Tax number", profile: "Shop details", branches: "Branches", tills: "Points of sale", connection: "Connection details" },
    noTax: "Not written yet", taxWhere: "It's written once in Settings, under", settings: "Tax and currency",
    f: { trade_name: "Trade name", activity_code: "Activity code", start_date: "First day of issuing", code: "Branch code", governate: "Governorate",
      region_city: "City or district", street: "Street", building_number: "Building number" },
    profileHint: { trade_name: "Exactly as registered with the tax authority.", activity_code: "4 digits, from your details on the tax authority's site.", start_date: "The first day your shop will issue e-receipts." },
    branchesHint: "The code and address must match what is registered with the tax authority. If they differ, receipts may be refused.",
    noBranches: "You have no branches in use.", storeOnly: "No sales from this store so far, so it doesn't need registering.", codeIs: "Code", notRegistered: "Details still missing",
    add: "Add", edit: "Edit", addFor: (b: string) => `Add details for ${b}`, editFor: (b: string) => `Edit details for ${b}`,
    address: (a: Address) => `${a.building_number} ${a.street}, ${a.region_city}, ${a.governate}`,
    tillsHint: "Register the point of sale on the tax authority's site first, then write it here with the same serial number. Each branch that sells needs at least one active.",
    till: { branch: "Branch", name: "Name", serial: "Serial number" }, noTills: "No points of sale written yet.", active: "Active on the tax authority's site", inactive: "Not active on the tax authority's site yet",
    activeFor: (t: string) => `${t} is active on the tax authority's site`, remove: "Remove", removeFor: (t: string) => `Remove ${t}`,
    removeTill: (t: string) => `This removes "${t}" from Mizan. Its registration on the tax authority's site stays as it is.`,
    connectionHint: "Register Mizan on the tax authority's site as an accounting system (ERP), then copy the details it shows you here yourself. Don't send them to anyone by WhatsApp or email.",
    end: "End date", endHint: "When the Client Secret ends, as on the tax authority's site.", replace: "Replace", removeConnection: "This removes the connection details from Mizan. If you need them again, you'll have to write them again.",
    kept: "Saved, encrypted. No one can see them again from Mizan.", idEnds: "Client ID ending in", endsOn: "Ends on",
    test: "These details must come from the tax authority's test site.",
    ending: (n: number) => `The connection ${n === 0 ? "ends today" : n === 1 ? "ends tomorrow" : `ends in ${n} days`}. Get new details from the tax authority's site and write them here.`,
    ended: "The connection has ended. Get new details from the tax authority's site and write them here.", unreadable: "The saved connection details can't be opened. Write them again.",
  },
};
type Words = typeof S.en;
const WARN_DAYS = 30;
const KEY = ["eta-setup"];

/** One change: the server answers with the whole set-up as it is after it. */
function useChange(s: Words, lang: "ar" | "en") {
  const qc = useQueryClient();
  const m = useMutation({
    mutationFn: ({ method, path, body }: { method: "put" | "post" | "delete"; path: string; body?: object }) => {
      const url = `/eta/${path}?lang=${lang}`;
      return method === "delete" ? api.del<Setup>(url) : api[method]<Setup>(url, body);
    },
    onSuccess: (data) => qc.setQueryData(KEY, data),
  });
  const problem = m.isError ? (isUnreachable(m.error) ? s.offline : (m.error as Error).message) : null;
  return { run: m.mutate, busy: m.isPending, reset: m.reset, problem: problem && <p role="alert" className="m-0 text-sm text-destructive-ink">{problem}</p> };
}

function Field({ label, hint, children }: { label: string; hint?: string; children: (p: { id: string; "aria-describedby"?: string }) => ReactNode }) {
  const id = useId();
  return (
    <div className="min-w-0">
      <label htmlFor={id} className="mb-1 block text-xs font-semibold text-foreground">{label}</label>
      {children({ id, "aria-describedby": hint ? `${id}-hint` : undefined })}
      {hint && <p id={`${id}-hint`} className="m-0 mt-1 text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}

function Step({ n, title, done, s, hint, children }: { n: number; title: string; done: boolean; s: Words; hint?: string; children: ReactNode }) {
  return (
    <Card className="p-5 sm:p-6">
      <section aria-label={title}>
        <div className="mb-4 flex items-center gap-3">
          <span aria-hidden className={`grid size-8 shrink-0 place-items-center rounded-full text-sm font-semibold ${done ? "bg-success/12 text-success-ink" : "bg-muted text-muted-foreground"}`}>
            {done ? <Check className="size-4" /> : n}
          </span>
          <h2 className="m-0 min-w-0 flex-1 text-base font-semibold text-foreground">{title}</h2>
          <span className={`text-xs ${done ? "text-success-ink" : "text-muted-foreground"}`}>{done ? s.done : s.todo}</span>
        </div>
        {hint && <p className="m-0 mb-4 text-sm text-muted-foreground">{hint}</p>}
        {children}
      </section>
    </Card>
  );
}

function ProfileStep({ data, s, lang }: { data: Setup; s: Words; lang: "ar" | "en" }) {
  const [changed, setChanged] = useState<Partial<Record<ProfileField, string>>>({});
  const { run, busy, problem } = useChange(s, lang);
  const write = (f: ProfileField, v: string) => {
    const next = { ...changed, [f]: v };
    if (v === (data.profile[f] ?? "")) delete next[f];
    setChanged(next);
  };
  const dirty = Object.keys(changed).length > 0;
  const body = () => ({ ...changed, ...(changed.start_date === "" ? { start_date: null } : {}) });
  return (
    <form className="grid gap-4" onSubmit={(e) => { e.preventDefault(); if (dirty) run({ method: "put", path: "profile", body: body() }, { onSuccess: () => setChanged({}) }); }}>
      <div className="grid gap-4 sm:grid-cols-2">
        {PROFILE.map((f) => (
          <div key={f} className={f === "trade_name" ? "sm:col-span-2" : undefined}>
            <Field label={s.f[f]} hint={s.profileHint[f]}>
              {(p) => <Input {...p} type={f === "start_date" ? "date" : "text"} dir={f === "trade_name" ? "auto" : "ltr"} inputMode={f === "activity_code" ? "numeric" : undefined}
                value={changed[f] ?? data.profile[f] ?? ""} onChange={(e) => write(f, e.target.value)} />}
            </Field>
          </div>
        ))}
      </div>
      {problem}
      <div><Button type="submit" disabled={!dirty || busy}>{busy ? s.saving : s.save}</Button></div>
    </form>
  );
}

function BranchRow({ branch, s, lang }: { branch: Branch; s: Words; lang: "ar" | "en" }) {
  const [writing, setWriting] = useState<Address | null>(null);
  const { run, busy, problem, reset } = useChange(s, lang);
  const at = branch.registered;
  const close = () => { setWriting(null); reset(); };
  return (
    <li className="py-3 first:pt-0 last:pb-0">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <div className="min-w-0 flex-1">
          <p className="m-0 text-sm font-semibold text-foreground"><bdi lang={dataLang(lang, branch.name)}>{branch.name}</bdi></p>
          {at ? <p className="m-0 mt-0.5 text-sm text-muted-foreground">{s.codeIs} <bdi>{at.code}</bdi> · <bdi lang={dataLang(lang, s.address(at))}>{s.address(at)}</bdi></p>
            : <p className="m-0 mt-0.5 text-sm text-muted-foreground">{branch.sells ? s.notRegistered : s.storeOnly}</p>}
        </div>
        {!writing && (branch.sells || at) && (
          <Button type="button" variant="outline" size="sm" aria-label={(at ? s.editFor : s.addFor)(branch.name)}
            onClick={() => setWriting(at ?? { code: "", governate: "", region_city: "", street: "", building_number: "" })}>{at ? s.edit : s.add}</Button>
        )}
      </div>
      {writing && (
        <form className="mt-3 grid gap-4 rounded-lg bg-muted/50 p-4"
          onSubmit={(e) => { e.preventDefault(); run({ method: "put", path: `branches/${branch.id}`, body: writing }, { onSuccess: close }); }}>
          <div className="grid gap-4 sm:grid-cols-2">
            {ADDRESS.map((f) => (
              <Field key={f} label={s.f[f]}>
                {(p) => <Input {...p} dir={f === "code" ? "ltr" : "auto"} required value={writing[f]} onChange={(e) => setWriting({ ...writing, [f]: e.target.value })} />}
              </Field>
            ))}
          </div>
          {problem}
          <div className="flex gap-2">
            <Button type="submit" disabled={busy}>{busy ? s.saving : s.save}</Button>
            <Button type="button" variant="ghost" onClick={close}>{s.cancel}</Button>
          </div>
        </form>
      )}
    </li>
  );
}

function TillsStep({ data, s, lang }: { data: Setup; s: Words; lang: "ar" | "en" }) {
  const branches = data.branches.filter((b) => b.sells);
  const [writing, setWriting] = useState({ warehouse_id: "", name: "", serial: "" });
  const [removing, setRemoving] = useState<Till | null>(null);
  const add = useChange(s, lang);
  const change = useChange(s, lang);
  const at = writing.warehouse_id || branches[0]?.id || "";
  const branchOf = (t: Till) => data.branches.find((b) => b.id === t.warehouse_id)?.name;
  return (
    <div className="grid gap-4">
      {data.tills.length === 0 ? <p className="m-0 text-sm text-muted-foreground">{s.noTills}</p> : (
        <ul className="m-0 list-none divide-y divide-border p-0">
          {data.tills.map((t) => (
            <li key={t.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3 first:pt-0">
              <div className="min-w-0 flex-1 basis-40">
                <p className="m-0 text-sm font-semibold text-foreground"><bdi lang={dataLang(lang, t.name)}>{t.name}</bdi></p>
                <p className="m-0 mt-0.5 break-words text-sm text-muted-foreground"><bdi lang={dataLang(lang, branchOf(t))}>{branchOf(t)}</bdi> · <bdi>{t.serial}</bdi></p>
              </div>
              <div className="flex items-center gap-2">
                <Switch checked={t.active} disabled={change.busy} aria-label={s.activeFor(t.name)}
                  onCheckedChange={(active) => change.run({ method: "put", path: `tills/${t.id}`, body: { active } })} />
                <span aria-hidden className="text-xs text-muted-foreground">{t.active ? s.active : s.inactive}</span>
              </div>
              <Button type="button" variant="ghost" className="px-2.5" aria-label={s.removeFor(t.name)} onClick={() => setRemoving(t)}><Trash2 className="size-4" /></Button>
            </li>
          ))}
        </ul>
      )}
      {change.problem}
      {branches.length > 0 && (
        <form className="grid gap-4 rounded-lg bg-muted/50 p-4"
          onSubmit={(e) => { e.preventDefault(); add.run({ method: "post", path: "tills", body: { ...writing, warehouse_id: at } }, { onSuccess: () => setWriting({ warehouse_id: at, name: "", serial: "" }) }); }}>
          <div className="grid gap-4 sm:grid-cols-3">
            <Field label={s.till.branch}>{(p) => (
              <Select {...p} value={at} onChange={(e) => setWriting({ ...writing, warehouse_id: e.target.value })}>
                {branches.map((b) => <option key={b.id} value={b.id} lang={dataLang(lang, b.name)}>{b.name}</option>)}
              </Select>
            )}</Field>
            <Field label={s.till.name}>{(p) => <Input {...p} dir="auto" required maxLength={64} value={writing.name} onChange={(e) => setWriting({ ...writing, name: e.target.value })} />}</Field>
            <Field label={s.till.serial}>{(p) => <Input {...p} dir="ltr" required maxLength={100} value={writing.serial} onChange={(e) => setWriting({ ...writing, serial: e.target.value })} />}</Field>
          </div>
          {add.problem}
          <div><Button type="submit" variant="outline" disabled={add.busy}>{add.busy ? s.saving : s.add}</Button></div>
        </form>
      )}
      <ConfirmDialog open={!!removing} onClose={() => setRemoving(null)} title={removing ? s.removeFor(removing.name) : ""} message={removing ? s.removeTill(removing.name) : ""} confirmLabel={s.remove}
        onConfirm={() => { if (removing) change.run({ method: "delete", path: `tills/${removing.id}` }); setRemoving(null); }} />
    </div>
  );
}

const NO_CONNECTION = { client_id: "", client_secret: "", expires_on: "" };

function ConnectionStep({ data, s, lang }: { data: Setup; s: Words; lang: "ar" | "en" }) {
  const c = data.connection;
  const [replacing, setReplacing] = useState(false);
  const [removing, setRemoving] = useState(false);
  const [writing, setWriting] = useState(NO_CONNECTION);
  const { run, busy, problem, reset } = useChange(s, lang);
  const close = () => { setReplacing(false); setWriting(NO_CONNECTION); reset(); };
  const warning = c.state === "unreadable" ? s.unreadable : c.state === "ended" ? s.ended
    : c.state === "saved" && c.days_left !== null && c.days_left <= WARN_DAYS ? s.ending(c.days_left) : null;
  const set = (f: keyof typeof writing) => (e: { target: { value: string } }) => setWriting({ ...writing, [f]: e.target.value });
  return (
    <div className="grid gap-4">
      {warning && <p role="alert" className="m-0 rounded-lg bg-warning/14 p-3 text-sm text-warning-ink">{warning}</p>}
      {c.state !== "none" && !replacing ? (
        <>
          <p className="m-0 text-sm text-foreground">{s.kept}</p>
          <p className="m-0 text-sm text-muted-foreground">
            {c.client_id_end && <>{s.idEnds} <bdi>{c.client_id_end}</bdi>{c.expires_on && " · "}</>}{c.expires_on && <>{s.endsOn} {date(c.expires_on)}</>}
          </p>
          {problem}
          <div className="flex gap-2">
            <Button type="button" variant="outline" onClick={() => setReplacing(true)}>{s.replace}</Button>
            <Button type="button" variant="ghost" disabled={busy} onClick={() => setRemoving(true)}>{s.remove}</Button>
          </div>
        </>
      ) : (
        <form className="grid gap-4" autoComplete="off" onSubmit={(e) => {
          e.preventDefault();
          run({ method: "put", path: "connection", body: { ...writing, expires_on: writing.expires_on || null } }, { onSuccess: close });
        }}>
          {data.environment === "preprod" && <p className="m-0 text-sm text-foreground">{s.test}</p>}
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Client ID">{(p) => <Input {...p} dir="ltr" required autoComplete="off" spellCheck={false} value={writing.client_id} onChange={set("client_id")} />}</Field>
            <Field label="Client Secret">{(p) => <Input {...p} dir="ltr" type="password" required autoComplete="new-password" value={writing.client_secret} onChange={set("client_secret")} />}</Field>
            <Field label={s.end} hint={s.endHint}>{(p) => <Input {...p} dir="ltr" type="date" required value={writing.expires_on} onChange={set("expires_on")} />}</Field>
          </div>
          {problem}
          <div className="flex gap-2">
            <Button type="submit" disabled={busy}>{busy ? s.saving : s.save}</Button>
            {replacing && <Button type="button" variant="ghost" onClick={close}>{s.cancel}</Button>}
          </div>
        </form>
      )}
      <ConfirmDialog open={removing} onClose={() => setRemoving(false)} title={s.step.connection} message={s.removeConnection} confirmLabel={s.remove}
        onConfirm={() => { setRemoving(false); run({ method: "delete", path: "connection" }); }} />
    </div>
  );
}

export default function EtaSetupPage() {
  const { locale } = useTranslation();
  const lang = locale === "en" ? "en" : "ar";
  const s = S[lang];
  const q = useQuery({ queryKey: KEY, queryFn: () => api.get<Setup>("/eta/setup"), retry: (n, e) => n < 2 && isUnreachable(e) });

  if (q.isPending) return <div className="mx-auto max-w-4xl space-y-4 p-4" aria-busy="true"><Skeleton className="h-10 w-48" /><Skeleton className="h-64 w-full" /></div>;
  if (q.isError) return <div className="mx-auto max-w-4xl p-4">{q.error instanceof ApiError && q.error.status === 404 ? <Empty text={s.missing} /> : <ErrorBox message={s.error} onRetry={() => q.refetch()} />}</div>;
  const data = q.data;
  const of = (id: StepId) => ({ n: data.steps.findIndex((x) => x.id === id) + 1, title: s.step[id], done: data.steps.some((x) => x.id === id && x.done), s });

  return (
    <div className="mx-auto max-w-4xl space-y-5 p-4">
      <header>
        <h1 className="m-0 text-2xl font-bold text-foreground">{s.title}</h1>
        <p className="m-0 mt-1 text-sm text-muted-foreground">{s.intro}</p>
        <p className="m-0 mt-3 rounded-lg bg-accent p-3 text-sm text-foreground">{s.notYet}</p>
        <p role="status" className="m-0 mt-3 text-sm font-semibold text-foreground">{s.progress(data.steps.filter((x) => x.done).length, data.steps.length)}</p>
      </header>

      <Step {...of("tax_number")}>
        <p className="m-0 text-sm font-semibold text-foreground">{data.tax_number ? <bdi>{data.tax_number}</bdi> : s.noTax}</p>
        <p className="m-0 mt-1 text-sm text-muted-foreground">{s.taxWhere} <TenantLink to="/settings/tax" className="font-semibold text-primary underline underline-offset-4">{s.settings}</TenantLink>.</p>
      </Step>
      <Step {...of("profile")}><ProfileStep data={data} s={s} lang={lang} /></Step>
      <Step {...of("branches")} hint={s.branchesHint}>
        {data.branches.length === 0 ? <p className="m-0 text-sm text-muted-foreground">{s.noBranches}</p>
          : <ul className="m-0 list-none divide-y divide-border p-0">{data.branches.map((b) => <BranchRow key={b.id} branch={b} s={s} lang={lang} />)}</ul>}
      </Step>
      <Step {...of("tills")} hint={s.tillsHint}><TillsStep data={data} s={s} lang={lang} /></Step>
      <Step {...of("connection")} hint={s.connectionHint}><ConnectionStep data={data} s={s} lang={lang} /></Step>
    </div>
  );
}
