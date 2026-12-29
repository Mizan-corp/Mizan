/**
 * PAGE CONTRACT
 * Page: مين عمل إيه (/audit)
 * User: صاحب المحل أو المدير، يراجع اللي حصل من غير ما يسأل حد
 * Outcome: يعرف مين عمل إيه، إمتى، وفي أنهي فرع، وكان إيه قبلها
 * Data: /audit/activity، مقسومة لصفحات ومتصفّية على الخادم؛ الكلام كله جاي من الوحدات اللي سجلته (platform/audit/actions.py)
 * Permissions: audit؛ والخادم بيخفي فروع مش بتاعته، وحسابات أعلى منه
 * Required states: loading (skeleton), error (retry), filtered-empty (reset), first-use-empty, populated
 */
import { useState, type ReactNode } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { ArrowLeft, ExternalLink, History } from "lucide-react";
import { api } from "@/lib/api";
import { dayHeading, daysFrom, formatTime, today } from "@/lib/format";
import { DateField } from "@/components/app/date-field";
import { ListFilters, ListRow, ListRows, ResponsiveList } from "@/components/app/list";
import { ListState, Money, PageHeader, TablePagination, TableShell } from "@/components/app/shared";
import { Button } from "@/components/kit/button";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/kit/sheet";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/kit/table";
import { Select } from "@/components/ui";
import { ExcelActions } from "@app/components/ExcelActions";
import { useErpText } from "@app/lib/erpStrings";
import { TenantLink } from "@app/lib/tenant";
import type { Activity, ActivityFilters, ActivityPage as Paged, ActivityValue } from "../api";

const LOOK = "look"; // «محتاج مراجعة»
// «المهم», where the page opens: all but a day's routine, as each module declares it. EVERYTHING is the page's own word.
const MAIN = "main", EVERYTHING = "all";
const DAYS = "x"; // the period's two days are picked
const PERIODS: Record<string, [string, string]> = {
  "0": ["النهارده", "Today"], "1": ["امبارح", "Yesterday"], "7": ["آخر 7 أيام", "Last 7 days"], "30": ["آخر 30 يوم", "Last 30 days"],
  [DAYS]: ["من يوم ليوم…", "Choose the days…"],
};
const USUAL = "7";

/** The days a period covers, both included. */
function daysOf(when: string, from: string, to: string): { from_date?: string; to_date?: string } {
  if (when === DAYS) return { from_date: from || undefined, to_date: to || undefined };
  if (when === "1") return { from_date: today(1), to_date: today(1) };
  return { from_date: when === "0" ? today() : today(Number(when) - 1), to_date: today() };
}

function byDay(rows: Activity[]): [string, Activity[]][] {
  const days = new Map<string, Activity[]>();
  for (const r of rows) {
    const day = dayHeading(r.at);
    days.set(day, [...(days.get(day) ?? []), r]);
  }
  return [...days];
}

function Value({ value, quiet, currency = true }: { value: ActivityValue; quiet?: boolean; currency?: boolean }) {
  if (value.money) return <Money value={Number(value.text)} currency={currency} className={quiet ? "font-normal" : undefined} />;
  return <bdi className={value.bad ? "font-semibold text-destructive-ink" : /^-?[\d.]+$/.test(value.text) ? "num" : undefined}>{value.text}</bdi>;
}

/** The action's name. The server marks each thing it filled in (activity.py, _ISOLATE); a code among them is never split over two lines. */
function What({ text }: { text: string }) {
  return <>{text.split(/(\u2068[^\s\u2069]{1,24}\u2069)/).map((part, i) => (i % 2 ? <span key={i} className="whitespace-nowrap">{part}</span> : part))}</>;
}

function Change({ row }: { row: Activity }) {
  const { en } = useErpText(), c = row.change;
  if (!c) return null;
  return (
    <span>
      {c.name && <span className="me-1.5 font-normal text-muted-foreground">{c.name}</span>}
      {c.was && (
        <>
          <span className="text-muted-foreground"><Value value={c.was} quiet currency={false} /></span>
          <ArrowLeft className="mx-1.5 inline size-3.5 text-muted-foreground ltr:rotate-180" aria-label={en ? "now" : "بقى"} />
        </>
      )}
      <Value value={c.now} />
    </span>
  );
}

export default function ActivityPage() {
  const { en, lang } = useErpText();
  const say = (ar: string, e: string) => (en ? e : ar);
  // In the address, so that coming back from a record finds the page as it was left.
  const [q, setQ] = useSearchParams();
  const get = (k: string) => q.get(k) ?? "";
  const set = (next: Record<string, string>) => setQ((p) => {
    for (const [k, v] of Object.entries({ page: "", ...next })) if (v) p.set(k, v); else p.delete(k);
    return p;
  }, { replace: true });
  const who = get("who"), kind = get("kind") || MAIN, branch = get("branch"), when = get("when") in PERIODS ? get("when") : USUAL;
  const from = get("from"), to = get("to"), page = Math.max(1, Number(get("page")) || 1), size = Number(get("size")) || 50;
  const [open, setOpen] = useState<Activity | null>(null);

  const asked = { who: who || undefined, kind: kind === EVERYTHING ? undefined : kind, branch: branch || undefined, ...daysOf(when, from, to) };
  const language = en ? "en" : "ar";
  const filters = useQuery({ queryKey: ["audit", "filters", language], queryFn: () => api.get<ActivityFilters>("/audit/activity/filters", { lang: language }) });
  const list = useQuery({
    queryKey: ["audit", "activity", language, page, size, asked],
    queryFn: () => api.get<Paged>("/audit/activity", { lang: language, page, page_size: size, ...asked }),
    placeholderData: keepPreviousData,
  });
  const rows = list.data?.items ?? [], days = byDay(rows);
  const on = [who, kind !== MAIN, branch, when !== USUAL].filter(Boolean).length;
  const title = say("مين عمل إيه", "Who did what");
  const person = (r: Activity) => r.who ?? say("مش معروف مين", "Not known who");
  const reasons = filters.data?.look ?? [];
  const look = en
    ? reasons.join(", ").replace(/^./, (c) => c.toUpperCase()).replace(/, ([^,]*)$/, ", and $1")
    : reasons.join("، و");

  const choice = (id: string, label: string, value: string, options: ReactNode, onChange: (v: string) => void, width: string) => (
    <div>
      <label htmlFor={`activity-${id}`} className="mb-1 block text-xs font-medium text-muted-foreground">{label}</label>
      <Select id={`activity-${id}`} className={`max-md:h-11 ${width}`} value={value} onChange={(e) => onChange(e.target.value)}>{options}</Select>
    </div>
  );
  const named = (all: string, list: { id: string; name: string }[] = []) => (
    <><option value="">{all}</option>{list.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}</>
  );
  const day = (id: "from" | "to", label: string, value: string, limits: { min?: string; max?: string }) => (
    <div>
      <label htmlFor={`activity-${id}`} className="mb-1 block text-xs font-medium text-muted-foreground">{label}</label>
      <DateField id={`activity-${id}`} className="max-md:h-11 md:w-40" value={value} onChange={(v) => set({ [id]: v })} {...limits} />
    </div>
  );

  return (
    <div className="flex flex-col gap-6">
      <PageHeader title={title} description={say("كل تغيير مهم في المحل: مين عمله، إمتى، وكان إيه قبلها.", "Every change that matters: who made it, when, and what it was before.")}
                  beside actions={<ExcelActions list="activity" params={asked} />} />
      <ListFilters active={on - (who ? 1 : 0)}
                   search={choice("who", say("مين", "Who"), who, named(say("كل الناس", "Everyone"), filters.data?.people), (v) => set({ who: v }), "md:w-44")}>
        {choice("kind", say("النوع", "Kind"), kind,
          <>
            <option value={MAIN}>{say("المهم", "Important")}</option>
            <option value={EVERYTHING}>{say("كل الأنواع", "Everything")}</option>
            <option value={LOOK}>{say("محتاج مراجعة", "Worth a look")}</option>
            {filters.data?.kinds.map((k) => <option key={k.id} value={k.id}>{k.name}</option>)}
          </>, (v) => set({ kind: v === MAIN ? "" : v }), "md:w-44")}
        {(filters.data?.branches.length ?? 0) > 1 && choice("branch", say("الفرع", "Branch"), branch, named(say("كل الفروع", "All branches"), filters.data?.branches), (v) => set({ branch: v }), "md:w-40")}
        {choice("when", say("الفترة", "When"), when, Object.entries(PERIODS).sort(([a], [b]) => Number(a === DAYS) - Number(b === DAYS)).map(([v, name]) => <option key={v} value={v}>{say(...name)}</option>),
          (v) => set({ when: v === USUAL ? "" : v, from: v === DAYS ? daysFrom(today(), -6) : "", to: v === DAYS ? today() : "" }), "md:w-40")}
        {when === DAYS && <>{day("from", say("من", "From"), from, { max: to || today() })}{day("to", say("إلى", "To"), to, { min: from || undefined, max: today() })}</>}
      </ListFilters>
      {kind === LOOK && look && <p className="-mb-2 text-sm text-muted-foreground">{look}.</p>}
      {kind === MAIN && (
        <p className="-my-2 flex flex-wrap items-center gap-x-2 text-sm text-muted-foreground">
          {say("من غير البيع العادي وتسجيل الدخول", "Without ordinary sales and sign-ins")}
          <Button variant="link" className="px-0 max-md:h-11" onClick={() => set({ kind: EVERYTHING })}>{say("ورّي الكل", "Show all")}</Button>
        </p>
      )}

      <ListState status={list.isLoading ? "loading" : list.isError ? "error" : "ready"} isEmpty={rows.length === 0} onRetry={() => list.refetch()} emptyIcon={History}
                 emptyTitle={on ? say("مفيش حاجة بالاختيارات دي", "Nothing matches these choices") : say("مفيش حاجة مهمة في آخر 7 أيام", "Nothing important in the last 7 days")}
                 emptyDescription={on ? say("غيّر الاختيارات أو امسحها.", "Change the choices or clear them.") : say("أي تغيير في الأسعار أو الفلوس أو المخزون أو الصلاحيات هيظهر هنا.", "Any change to prices, money, stock or permissions shows here.")}
                 emptyAction={on ? <Button variant="outline" onClick={() => setQ({}, { replace: true })}>{say("امسح الاختيارات", "Clear the choices")}</Button>
                   : <Button variant="outline" onClick={() => set({ when: "30" })}>{say("آخر 30 يوم", "Last 30 days")}</Button>}>
        <ResponsiveList tableFrom={760} table={
          <div className="flex flex-col gap-6">{days.map(([heading, of], i) => (
            <section key={heading}>
              <h2 className="mb-2 px-1 text-sm font-medium text-muted-foreground">{heading}</h2>
              <TableShell>
                <Table>
                  <TableHeader className={i ? "sr-only" : ""}>
                    <TableRow className="border-b border-border/80 bg-muted/40 text-[11px] font-semibold text-muted-foreground">
                      <TableHead className="w-28 p-3 text-start">{say("الساعة", "Time")}</TableHead>
                      <TableHead className="w-44 p-3 text-start">{say("مين", "Who")}</TableHead>
                      <TableHead className="p-3 text-start">{say("عمل إيه", "What")}</TableHead>
                      <TableHead className="w-60 p-3 text-start">{say("التغيير", "The change")}</TableHead>
                      <TableHead className="w-40 p-3 text-start">{say("الفرع", "Branch")}</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>{of.map((r) => (
                    <TableRow key={r.id} className="cursor-pointer border-b border-border/40 text-sm last:border-0 hover:bg-muted/30" onClick={() => setOpen(r)}>
                      <TableCell className="w-28 whitespace-nowrap p-3 text-muted-foreground">{formatTime(r.at)}</TableCell>
                      <TableCell className={`w-44 p-3 ${r.who ? "font-medium" : "text-muted-foreground"}`}><bdi lang={lang(r.who)}>{person(r)}</bdi></TableCell>
                      <TableCell className="p-3">
                        <button type="button" className="rounded-sm text-start outline-none focus-visible:ring-2 focus-visible:ring-ring" onClick={(e) => { e.stopPropagation(); setOpen(r); }}><What text={r.what} /></button>
                      </TableCell>
                      <TableCell className="w-60 p-3 font-medium"><Change row={r} /></TableCell>
                      <TableCell className="w-40 p-3 text-muted-foreground"><bdi lang={lang(r.branch)}>{r.branch}</bdi></TableCell>
                    </TableRow>))}
                  </TableBody>
                </Table>
              </TableShell>
            </section>))}
          </div>}>
          {days.map(([heading, of]) => (
            <ListRows key={heading} label={title} heading={heading}>
              {of.map((r) => (
                <ListRow key={r.id} title={<What text={r.what} />} wraps onOpen={() => setOpen(r)} amount={r.change && <span className="text-sm font-medium"><Change row={r} /></span>}
                         details={[<bdi className={r.who ? "font-medium text-foreground" : ""} lang={lang(r.who)}>{person(r)}</bdi>, formatTime(r.at), r.branch && <bdi lang={lang(r.branch)}>{r.branch}</bdi>]} />
              ))}
            </ListRows>))}
        </ResponsiveList>
      </ListState>
      {rows.length > 0 && !list.isError && (
        <TablePagination page={page} pages={Math.ceil((list.data?.total ?? 0) / size)} onPage={(n) => set({ page: n > 1 ? String(n) : "" })}
                         pageSize={size} onPageSize={(n) => set({ size: n === 50 ? "" : String(n) })} />
      )}

      <Sheet open={!!open} onOpenChange={(v) => !v && setOpen(null)}>
        <SheetContent side={en ? "right" : "left"} className="w-full overflow-y-auto sm:max-w-lg">
          {open && <Opened row={open} person={person(open)} />}
        </SheetContent>
      </Sheet>
    </div>
  );
}

/** One line opened: who, every value before and after, the reason, and the way to the record. */
function Opened({ row, person }: { row: Activity; person: string }) {
  const { en, lang } = useErpText();
  const say = (ar: string, e: string) => (en ? e : ar);
  const compares = row.details.some((d) => d.was);
  return (
    <>
      <SheetHeader>
        <SheetTitle className="leading-snug"><What text={row.what} /></SheetTitle>
        <SheetDescription>{dayHeading(row.at)}{say("،", ",")} {formatTime(row.at)}{row.branch && <> · <bdi lang={lang(row.branch)}>{row.branch}</bdi></>}</SheetDescription>
      </SheetHeader>
      <div className="flex flex-col gap-5 p-4 pt-0">
        <div className="flex items-baseline justify-between gap-3 border-y border-border/60 py-3">
          <bdi className="font-semibold" lang={lang(row.who)}>{person}</bdi>
          {row.role && <span className="text-sm text-muted-foreground" lang={lang(row.role)}>{row.role}</span>}
        </div>
        {row.details.length > 0 && (
          <table className="w-full text-sm">
            <thead className={compares ? "" : "sr-only"}>
              <tr className="text-xs text-muted-foreground">
                <th className="pb-2 text-start font-medium"><span className="sr-only">{say("إيه", "What")}</span></th>
                {compares && <th className="pb-2 text-start font-medium">{say("كان", "Was")}</th>}
                <th className="pb-2 text-start font-medium">{say("بقى", "Now")}</th>
              </tr>
            </thead>
            <tbody>
              {row.details.map((d, i) => (
                <tr key={`${d.name}-${i}`} className="border-t border-border/50 align-baseline">
                  <th scope="row" className="py-3 pe-3 text-start font-normal text-muted-foreground">{d.name}</th>
                  {compares && <td className="py-3 pe-3 text-muted-foreground">{d.was && <Value value={d.was} quiet />}</td>}
                  <td className="py-3 font-semibold">{d.now ? <Value value={d.now} /> : <span className="font-normal">{say("اتغيّر", "Changed")}</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {row.old && <p className="text-pretty text-sm leading-6 text-muted-foreground">{say("القيمة القديمة مش موجودة: التغيير ده اتعمل قبل ما ميزان يبدأ يحفظها.", "The old value isn’t here: this was changed before Mizan started keeping it.")}</p>}
        {row.reason && <p className="text-sm"><span className="text-muted-foreground">{say("السبب: ", "Reason: ")}</span><bdi lang={lang(row.reason)}>{row.reason}</bdi></p>}
        {row.open && (
          <Button nativeButton={false} render={<TenantLink to={row.open.to} />} variant="outline" className="h-11 self-start"><ExternalLink className="size-4" /> {row.open.name}</Button>
        )}
      </div>
    </>
  );
}
