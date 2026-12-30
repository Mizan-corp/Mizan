// Days whose records aren't in the books because Accounting was off (#794): what each day holds, what posting a month would move each
// account by, and one button that posts them, each on its own day. A closed month waits, and days the shop entered itself are left out.
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQueries, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, Check, Lock, TriangleAlert } from "lucide-react";
import { Skeleton } from "@/components/kit/skeleton";
import { ApiError, api } from "@/lib/api";
import { dayMonth, money, weekday } from "@/lib/format";
import { useAuth } from "@/stores/auth";
import { Button, ConfirmDialog, Empty, ErrorBox, useToast } from "@/components/ui";
import { useTenantNav } from "@app/lib/tenant";
import { monthLabel } from "../lib";
import { addUp, byMonth, type DayTotals, fetchTotals, isOpen, type MissingDay, useMissingDays, useMissingWords } from "../missingDays";
import { PERM } from "../components/shared";

const LINK = "font-semibold text-primary underline underline-offset-4";

/** What posting has come to. The days are as they were when it began: those posted leave the list, not the page. */
interface Run { days: MissingDay[]; posted: string[]; stopped: Record<string, string>; busy: boolean }

export default function MissingDaysPage() {
  const { t, tf, en, locale, many, days: nDays, holds } = useMissingWords();
  const qc = useQueryClient();
  const can = useAuth((s) => s.can);
  const { tenantTo } = useTenantNav();
  const { toast } = useToast();
  const missing = useMissingDays();
  const [run, setRun] = useState<Run | null>(null);
  const [asking, setAsking] = useState(false);
  const stop = useRef(false), gone = useRef(false);  // asked to stop, and off this page: the day being posted ends first
  useEffect(() => { gone.current = false; return () => { gone.current = true; }; }, []);

  const all = missing.data?.days ?? [];
  const open = run?.days ?? all.filter(isOpen);
  const months = byMonth(open), closed = byMonth(all.filter((d) => d.waits_for)), ours = all.filter((d) => d.said_at);
  const totals = useQueries({
    queries: months.map(([month, days]) => ({
      queryKey: ["accounting", "missing-totals", month, days.map((d) => [d.day, d.records])],
      queryFn: () => fetchTotals(days),
      enabled: !run,
    })),
  });
  const known = new Map<string, DayTotals>(totals.flatMap((q) => q.data ?? []).map((d) => [d.day, d]));
  const ready = !run && open.length > 0 && totals.every((q) => q.isSuccess);
  const toPost = open.filter((d) => known.get(d.day)?.token);
  const problem = (day: string) => {
    const p = known.get(day)?.problem;
    if (!p) return undefined;
    if (p.account) return tf("اليوم ده مش هيتسجل: حساب «{name}» موقوف. شغّله، وارجع هنا سجّل اليوم.", { name: (en && p.account.name_en) || p.account.name });
    return tf("اليوم ده ماتسجلش: {why}", { why: p.why });
  };
  const accountStopped = open.some((d) => known.get(d.day)?.problem?.account);
  const dayName = (day: string) => `${weekday(day)} ${dayMonth(day)}`;
  const refresh = () => qc.invalidateQueries({ queryKey: ["accounting"] });

  async function post() {
    const tokens = new Map(toPost.map((d) => [d.day, known.get(d.day)!.token]));
    let now: Run = { days: open, posted: [], stopped: Object.fromEntries(open.flatMap((d) => (problem(d.day) ? [[d.day, problem(d.day)!]] : []))), busy: true };
    const show = (next: Partial<Run>) => { now = { ...now, ...next }; if (!gone.current) setRun(now); };
    stop.current = false;
    show({});
    for (const d of toPost) {
      if (gone.current || stop.current) break;
      try {
        await api.post(`/accounting/missing-days/${d.day}`, { token: tokens.get(d.day) });
        show({ posted: [...now.posted, d.day] });
      } catch (e) {
        if (e instanceof ApiError && e.status === 409) {
          toast("error", tf("اللي متسجل في {day} اتغيّر بعد ما الأرقام اتعرضت، فماسجّلناهوش. راجع الأرقام الجديدة وسجّل تاني.", { day: dayMonth(d.day) }));
          setRun(null);
          return refresh();
        }
        show({ stopped: { ...now.stopped, [d.day]: tf("اليوم ده ماتسجلش: {why}", { why: (e as Error).message }) } });
      }
    }
    show({ busy: false });
    await refresh();
    if (stop.current && !gone.current) setRun(null);  // what is left, with its totals again
  }

  const say = useMutation({
    mutationFn: ({ days, back }: { days: string[]; back: boolean }) => api.put(`/accounting/missing-days${back ? "/back" : ""}`, { days }),
    onSuccess: () => { setAsking(false); refresh(); },
    onError: (e) => { setAsking(false); toast("error", (e as Error).message); },
  });

  const Back = en ? ArrowLeft : ArrowRight;
  const inBooks = run && !run.busy ? run.posted.length : 0, left = run ? run.days.length - run.posted.length : 0;
  const sales = open.reduce((a, d) => a + (d.records.sale ?? 0), 0);
  const others = open.reduce((a, d) => a + Object.values(d.records).reduce((x, n) => x + n, 0), 0) - sales;

  return (
    <div className="flex min-h-[calc(100dvh-8rem)] flex-col gap-4">
      <div className="flex w-full max-w-3xl flex-col gap-4">
        <header>
          <Link to={tenantTo("/accounting/journal")} className="inline-flex items-center gap-1.5 text-sm font-medium text-primary pointer-coarse:min-h-11"><Back className="size-4" aria-hidden /> {t("دفتر اليومية")}</Link>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight">{t("أيام مش في الدفاتر")}</h1>
          <p className="mt-1 text-sm text-muted">{t("المحاسبة كانت مقفولة في الأيام دي. اللي حصل فيها متسجل عندك، ولما تسجّله في الدفاتر بينزل بتاريخ يومه.")}</p>
        </header>

        {missing.isLoading ? <><Skeleton className="h-64 w-full rounded-xl" /><Skeleton className="h-48 w-full rounded-xl" /></>
          : missing.isError ? <ErrorBox message={(missing.error as Error).message} onRetry={() => missing.refetch()} />
          : !all.length && !run ? <Empty text={t("كل الأيام في الدفاتر")} hint={t("مفيش حاجة ناقصة من الدفاتر.")} icon={<Check className="size-10" strokeWidth={1.25} />} /> : null}

        {!run && open.length > 0 && !!missing.data?.entries_by_hand && (
          <p className="flex items-start gap-2 rounded-xl border border-warning/50 bg-warning/10 px-4 py-3 text-sm leading-relaxed text-warning-ink">
            <TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden />
            <span>{tf("{entries} بعد ما المحاسبة وقفت. لو فيه حاجة منهم عن الأيام دي، اعكسه قبل ما تسجّلها عشان ماتتحسبش مرتين.", { entries: many(missing.data.entries_by_hand, "by_hand") })}{" "}
              <Link to={tenantTo("/accounting/journal?source=manual")} className={LINK}>{t("شوف القيود اليدوية")}</Link></span>
          </p>
        )}

        {months.map(([month, days], i) => (
          <div key={month} className="flex flex-col gap-4">
            <Panel title={monthLabel(month, locale)} side={nDays(days.length)}>
              {days.map((d) => (
                <DayRow key={d.day} name={dayName(d.day)} holds={holds(d.records)} posted={run?.posted.includes(d.day)} note={run ? run.stopped[d.day] : problem(d.day)} />
              ))}
            </Panel>
            {!run && <Totals month={monthLabel(month, locale)} query={totals[i]} />}
          </div>
        ))}

        {closed.map(([month, days]) => (
          <Panel key={month} title={monthLabel(month, locale)} side={<span className="inline-flex items-center gap-1.5"><Lock className="size-4" aria-hidden /> {t("مقفول")}</span>}
                 text={<>{t("الشهر المقفول بيفضل زي ما هو. لو عايز الأيام دي تدخل الدفاتر، افتحه الأول من")} <Link to={tenantTo("/accounting/periods")} className={LINK}>{t("إقفال الفترات والسنة")}</Link>.</>}>
            {days.map((d) => (
              <DayRow key={d.day} name={dayName(d.day)} holds={holds(d.records)}
                      note={d.day.slice(0, 7) === month ? undefined : tf("في اليوم ده حاجة بتكمّل حركة من {day}، فبيدخل الدفاتر كله مع {month}.", { day: dayMonth(d.waits_for), month: monthLabel(month, locale) })} />
            ))}
          </Panel>
        ))}

        {ours.length > 0 && (
          <Panel title={t("سجّلتوهم بإيديكم")} side={nDays(ours.length)}
                 text={ours[0].said_by && tf("{who} قال يوم {day} إنكم سجّلتوا الأيام دي بإيديكم، فمش هنسجّلها.", { who: ours[0].said_by, day: dayMonth(ours[0].said_at) })}
                 foot={can(PERM.settings) && <Button variant="outline" disabled={say.isPending} onClick={() => say.mutate({ days: ours.map((d) => d.day), back: true })}>{t("رجّعها للقايمة")}</Button>}>
            {ours.map((d) => <DayRow key={d.day} name={dayName(d.day)} holds={holds(d.records)} />)}
          </Panel>
        )}
      </div>

      {can(PERM.settings) && (run || open.length > 0) && (
        <div className="sticky bottom-0 z-20 -mx-4 -mb-6 mt-auto flex flex-wrap items-center gap-x-4 gap-y-3 border-t border-line bg-card px-4 pt-3 pb-[max(12px,env(safe-area-inset-bottom))] sm:px-8" role="status">
          {run?.busy ? (
            <>
              <div className="min-w-0 flex-1 basis-60">
                <p className="text-sm font-medium">{tf("بنسجّل… {n} من {of}", { n: run.posted.length, of: nDays(run.days.length) })}</p>
                <span aria-hidden className="mt-2 block h-1.5 overflow-hidden rounded-full bg-elevated"><span className="block h-full rounded-full bg-primary transition-all" style={{ width: `${(run.posted.length / run.days.length) * 100}%` }} /></span>
                <p className="mt-1.5 text-xs text-muted">{t("تقدر تسيب الصفحة، واللي فاضل هتلاقيه هنا.")}</p>
              </div>
              <Button variant="outline" onClick={() => { stop.current = true; }}>{t("وقّف")}</Button>
            </>
          ) : run ? (
            <>
              <p className="flex flex-1 flex-wrap items-center gap-x-2 gap-y-1 text-sm font-medium">
                {!left && <Check className="size-4 text-success" aria-hidden />}
                {left ? tf("{done} اتسجلوا، ولسه {left}", { done: nDays(inBooks), left: nDays(left) }) : tf("{days} دخلوا الدفاتر", { days: nDays(inBooks) })}
                {!left && <Link to={tenantTo("/accounting/journal")} className={LINK}>{t("شوف القيود")}</Link>}
              </p>
              {left > 0 && <Button variant="outline" onClick={() => setRun(null)}>{t("جرّب تاني")}</Button>}
              {left > 0 && accountStopped && <Button asChild><Link to={tenantTo("/accounting/accounts")} className="inline-flex h-9 items-center rounded-md px-4 text-sm font-medium pointer-coarse:h-11">{t("افتح دليل الحسابات")}</Link></Button>}
            </>
          ) : (
            <>
              <p className="flex-1 basis-60 text-sm font-medium">
                {sales && others ? tf("{days}: {sales} و{others}", { days: nDays(open.length), sales: many(sales, "sale"), others: many(others, "other") })
                  : tf("{days}: {what}", { days: nDays(open.length), what: sales ? many(sales, "sale") : many(others, "record") })}
              </p>
              <Button variant="ghost" onClick={() => setAsking(true)}>{t("سجّلناهم بإيدينا")}</Button>
              <Button disabled={!ready || !toPost.length} onClick={post}>{t("سجّلهم في الدفاتر")}</Button>
            </>
          )}
        </div>
      )}

      <ConfirmDialog open={asking} onClose={() => setAsking(false)} danger={false} title={t("سجّلتوا الأيام دي في الدفاتر بإيديكم؟")}
                     message={t("مش هنسجّلها، وهتلاقيها هنا لو حبيت ترجّعها للقايمة. اللي هيتسجل على الأيام دي بعد كده هيظهر لوحده.")}
                     confirmLabel={t("أيوه، سجّلناهم")} backLabel={t("لسه")} onConfirm={() => say.mutate({ days: open.map((d) => d.day), back: false })} />
    </div>
  );
}

function Panel({ title, side, text, foot, children }: { title: string; side?: ReactNode; text?: ReactNode; foot?: ReactNode; children: ReactNode }) {
  return (
    <section className="overflow-hidden rounded-xl border border-line bg-card">
      <header className="border-b border-line px-4 py-3 sm:px-5">
        <div className="flex items-center justify-between gap-3"><h2 className="font-semibold">{title}</h2>{side && <span className="shrink-0 text-sm text-muted">{side}</span>}</div>
        {text && <p className="mt-1.5 text-sm leading-relaxed text-muted">{text}</p>}
      </header>
      {children}
      {foot && <div className="border-t border-line px-4 py-3 sm:px-5">{foot}</div>}
    </section>
  );
}

function DayRow({ name, holds, posted, note }: { name: string; holds: string; posted?: boolean; note?: string }) {
  const { t } = useMissingWords();
  return (
    <div className="grid gap-x-4 gap-y-1 border-line px-4 py-3 text-sm sm:grid-cols-[11rem_1fr_auto] sm:px-5 [&+&]:border-t">
      <p className="font-medium">{name}</p>
      <p className="text-muted">{holds}</p>
      {posted && <p className="flex items-center gap-1.5 text-success"><Check className="size-4" aria-hidden /> {t("اتسجل")}</p>}
      {note && <p className="leading-relaxed text-warning-ink sm:col-span-2 sm:col-start-2">{note}</p>}
    </div>
  );
}

function Totals({ month, query }: { month: string; query: { data?: DayTotals[]; isError: boolean; error: unknown; refetch: () => void } }) {
  const { t, tf, en, days } = useMissingWords();
  if (query.isError) return <ErrorBox message={`${tf("مش قادرين نحسب {month}", { month })}: ${(query.error as Error).message}`} onRetry={() => query.refetch()} />;
  if (!query.data) return <Skeleton className="h-72 w-full rounded-xl" />;
  const rows = addUp(query.data), out = query.data.filter((d) => d.problem).length;
  if (!rows.length) return null;
  const sum = (side: "debit" | "credit") => rows.reduce((a, r) => a + Math.round(r[side] * 100), 0) / 100;
  const cell = (v: number) => <td className="num px-2 py-3 align-top sm:px-5">{v ? money(v) : "—"}</td>;
  return (
    <section className="overflow-hidden rounded-xl border border-line bg-card" aria-label={tf("اللي هينزل على كل حساب في {month}", { month })}>
      <header className="border-b border-line px-4 py-3 sm:px-5">
        <h2 className="font-semibold">{tf("اللي هينزل على كل حساب في {month}", { month })}</h2>
        <p className="mt-1.5 text-sm leading-relaxed text-muted">{t("قارنه باللي عندك قبل ما تسجّل. لسه مفيش حاجة نزلت.")}{out > 0 && ` ${tf("من غير {days}: اللي واقف فيها مكتوب جنبها.", { days: days(out) })}`}</p>
      </header>
      <table className="w-full text-sm">
        <thead className="text-xs text-muted"><tr className="border-b border-line">
          <th scope="col" className="px-4 py-2.5 text-start font-medium sm:px-5">{t("الحساب")}</th>
          <th scope="col" className="px-2 py-2.5 text-start font-medium sm:px-5">{t("مدين")}</th><th scope="col" className="px-2 py-2.5 text-start font-medium sm:px-5">{t("دائن")}</th>
        </tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={`${r.code} ${r.name}`} className="border-b border-line/60">
              <td className="px-4 py-3 sm:px-5">
                <span className="flex flex-col items-start sm:flex-row sm:items-baseline sm:gap-3">
                  <span className="num shrink-0 text-xs text-muted sm:text-sm" dir="ltr">{r.code}</span><bdi>{(en && r.name_en) || r.name}</bdi>
                </span>
              </td>
              {cell(r.debit)}{cell(r.credit)}
            </tr>
          ))}
        </tbody>
        <tfoot className="font-semibold"><tr><td className="px-4 py-3 sm:px-5">{t("الإجمالي")}</td>{cell(sum("debit"))}{cell(sum("credit"))}</tr></tfoot>
      </table>
    </section>
  );
}
