// The shifts screen's dialogs (POS-8): closing (alone or with a manager who receives the cash),
// revenue delivery to a safe with a manager's approval, handing the drawer to a colleague, and a
// shift's summary. Approvers and colleagues come from /shifts/{id}/people (the server's rules).
import type Decimal from "decimal.js";
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronDown } from "lucide-react";
import { api } from "@/lib/api";
import { D, date, dateTime, money, moneyEGP, pound, signedMoney } from "@/lib/format";
import { Button, ErrorBox, Input, Modal, Select, Spinner, useToast } from "@/components/ui";
import { type Account, cashSafeOf, useAccountPlaces } from "@app/components/accounts";
import { useErpText } from "@app/lib/erpStrings";
import { unbroken } from "@app/lib/unbroken";
import { useWriteOnce } from "@app/lib/writeOnce";
import { closeDifference, HELD_LABEL, nextDayIssue } from "../lib";
import { type Issue, moneyIssue, readAs } from "../money";
import { useIssues } from "../hooks/useIssues";
import { type Owed, StillOwed } from "./StillOwed";
import { RED_WHEN_WRONG, Under, wrong } from "./Under";
import "../shiftStrings";
import { UnsentNotice, useUnsentSales } from "./SavedSales";
import { type Places, type Rest, RestLine, RestQuestion, restTo } from "./RestOfDrawer";
import { ShiftBadge, ShiftCount } from "./ShiftCount";
import { TillAway, useTillAway } from "./TillAway";

export interface Shift {
  id: string;
  cashier_id: string | null;
  cashier_name?: string | null;
  warehouse_id: string | null;
  status: "open" | "closed";
  initial_amount: string;
  closing_balance: string | null;
  expected_balance: string | null;
  difference: string | null;
  next_day_drawer: string | null;
  deposit_amount: string | null;
  notes: string | null;
  started_at: string;
  closed_at: string | null;
  /** Empty when the nightly job closed it: nobody counted the drawer. */
  closed_by?: string | null;
}

/** Money taken before there is a bill, and given back, by method. */
export interface HeldByMethod { method: string; wallet_name: string | null; safe_name?: string | null; taken: string; back: string }
/** One of its payments. `corrected`: typed wrong, and another line replaced it. */
export interface HeldLine {
  kind: "taken" | "back" | "corrected"; method: string; wallet_name: string | null; safe_name?: string | null; amount: string; label: string; reason: string | null;
  name: string | null; at: string;
}

export interface PaymentLine { method: string; wallet_name: string | null; safe_name?: string | null; count: number; total: string | number }

/** What went into a safe or a bank account somebody named: not in the drawer. */
export interface Elsewhere { method: string; wallet_name: string | null; safe_name: string | null; amount: string }

export interface ShiftSummary {
  shift_id: string;
  initial_amount: string;
  sales_total: string;
  returns_total: string;
  expenses_total: string;
  deposits_total: string;
  withdrawals_total: string;
  revenue_delivery_total: string;
  /** Taken before there was a bill, less what was given back (below zero when an earlier shift took it); nothing when there was neither. */
  held_cash?: string | null;
  discounts_total?: string;
  rounding_total?: string;
  /** Sales made before it closed that arrived after, and their cash: already in the expected and the variance. */
  late_count?: number;
  late_cash?: string;
  /** How the drawer was left; none for a shift closed before that was asked. */
  rest?: Rest | null;
  /** Refused sales deleted from the device, and the cash it said was in them: in none of the figures. */
  deleted_count?: number;
  deleted_cash?: string;
  /** Its till was last heard from then, and may hold sales not sent yet. */
  till_away_since?: string | null;
  /** The cashier can't sign in any more: a manager sends what their till holds, from it. */
  cashier_stopped?: boolean;
  /** The manager who opened it in the cashier's name. */
  opened_by_name?: string | null;
  corrections?: { amount: string; on: string; customer: string | null }[];
  expected_balance: string;
  wallet_total: string | null;
  closing_balance: string | null;
  /** Counted after the closing: when and by whom. */
  counted_at?: string | null;
  counted_by_name?: string | null;
  variance: string | null;
  transaction_count: number;
  payment_breakdown: PaymentLine[];
  held_breakdown?: HeldByMethod[];
  held_lines?: HeldLine[];
  elsewhere?: Elsewhere[];
  elsewhere_total?: string;
  still_owed?: Owed[];
}

interface Person { id: string; full_name: string }
interface People extends Places { receivers: Person[] }
interface SafeRow extends Account { safe_type: string; is_active?: boolean }

const METHOD_LABEL: Record<string, string> = { cash: "كاش", wallet: "محفظة", credit: "آجل", bank: "تحويل بنكي", card: "كارت", cheque: "شيك", held: "مدفوع قبل كده", cod: "عند الاستلام، لسه ما اتحصّلش" };

/** A way of paying and the safe or bank account named with it. Cash in a safe is said so: it isn't in this drawer. */
function wayInto(t: (key: string) => string, p: { method: string; safe_name?: string | null }): string {
  const name = t(p.safe_name && p.method === "cash" ? "كاش دخل خزنة تانية" : METHOD_LABEL[p.method] ?? p.method);
  return p.safe_name ? `${name} — ${p.safe_name}` : name;
}

/** Cash that went into a safe that was named isn't in the drawer, and the note under a list of payments says so. */
const inAnotherSafe = (rows: { method: string; safe_name?: string | null }[]) => rows.some((p) => p.method === "cash" && !!p.safe_name);

function usePeople(shiftId: string | null) {
  return useQuery({
    queryKey: ["shift-people", shiftId],
    queryFn: () => api.get<People>(`/shifts/${shiftId}/people`),
    enabled: !!shiftId,
  });
}

function refreshShift(qc: ReturnType<typeof useQueryClient>) {
  for (const key of ["shift", "shifts", "shift-txs", "shift-summary", "safes", "shift-people"]) qc.invalidateQueries({ queryKey: [key] });
}

/** Sales that arrived after their shift closed changed its difference: how many, their cash, and what it was. */
export function LateSales({ s, counted }: { s: ShiftSummary; counted: boolean }) {
  const { t, tf } = useErpText();
  if (!s.late_count) return null;
  const was = D(s.variance).plus(D(s.late_cash));
  const words = (v: Decimal) => v.isZero() ? t("مطابق") : tf(v.lt(0) ? "عجز {amount}" : "زيادة {amount}", { amount: moneyEGP(v.abs()) });
  return (
    <p className="rounded-lg border border-line bg-muted/40 p-2.5 text-xs leading-5 text-muted-foreground">
      {tf("فواتير بيعت في هذه الوردية ووصلت بعد إغلاقها: {n}، نقديتها {cash}. حُسبت في المتوقع.", { n: s.late_count, cash: moneyEGP(s.late_cash ?? 0) })}
      {counted && D(s.late_cash).gt(0) && <> {tf("كان الفرق {before}، وأصبح {now}.", { before: words(was), now: words(D(s.variance)) })}</>}
    </p>
  );
}

/** What the shift took before there was a bill for it, and gave back: by method, then each payment with its reason. */
function HeldMoney({ s }: { s: ShiftSummary }) {
  const { t, tf, lang } = useErpText();
  const lines = s.held_lines ?? [];
  const way = (p: { method: string; wallet_name: string | null; safe_name?: string | null }) => p.wallet_name ?? wayInto(t, p);
  const totals = (["taken", "back"] as const).flatMap((kind) => (s.held_breakdown ?? []).filter((p) => D(p[kind]).gt(0)).map((p) => ({ kind, way: way(p), amount: p[kind] })));
  return (
    <section aria-label={t("فلوس قبل الفاتورة")} className="rounded-lg border border-line p-2.5">
      <p className="mb-1.5 text-xs font-semibold text-muted-foreground">{t("فلوس قبل الفاتورة")}</p>
      <ul className="flex flex-col gap-1 text-sm">
        {totals.map((p) => (
          <li key={`${p.kind} ${p.way}`} className="flex items-center justify-between gap-2">
            <span>{p.kind === "back" ? tf("اترجع: {way}", { way: p.way }) : p.way}</span>
            <span className="num shrink-0 whitespace-nowrap font-semibold">{signedMoney(p.kind === "taken" ? "+" : "−", p.amount)} {pound()}</span>
          </li>
        ))}
      </ul>
      <p className="mt-1.5 text-[11px] text-muted-foreground">
        {t(inAnotherSafe(s.held_breakdown ?? []) ? "النقدي منه في الدرج، إلا اللي دخل خزنة تانية. مش مبيعات لسه: بيتخصم من الفاتورة لما تتعمل."
          : "النقدي منه في الدرج. مش مبيعات لسه: بيتخصم من الفاتورة لما تتعمل.")}
      </p>
      <details className="group mt-1 text-sm">
        <summary className="flex min-h-11 cursor-pointer list-none items-center gap-1 text-xs font-semibold text-primary sm:min-h-8">
          {tf("كل دفعة وسببها ({n})", { n: lines.length })} <ChevronDown className="size-3.5 transition-transform group-open:rotate-180" aria-hidden />
        </summary>
        <ul className="divide-y divide-line/60">
          {lines.map((line, i) => (
            <li key={i} className="flex items-start justify-between gap-3 py-2">
              <div className="min-w-0">
                <p className="wrap-anywhere"><bdi lang={lang(line.label)}>{unbroken(line.label)}</bdi></p>
                <p className="text-xs text-muted-foreground wrap-anywhere">
                  {[line.name, way(line), line.kind === "back" ? t(HELD_LABEL.back) : null, line.kind === "corrected" ? t("اتصحّحت") : null, line.reason]
                    .filter(Boolean).join(" · ")}
                </p>
                <p className="num text-xs text-muted-foreground">{dateTime(line.at)}</p>
              </div>
              <span className={`num shrink-0 font-semibold ${line.kind === "corrected" ? "text-muted-foreground line-through" : ""}`}>
                {signedMoney(line.kind === "back" ? "−" : "+", line.amount)}
              </span>
            </li>
          ))}
        </ul>
      </details>
    </section>
  );
}

/** Money of the shift that is in other safes and bank accounts, as the printed report has it. */
function OtherAccounts({ rows }: { rows: Elsewhere[] }) {
  const { t } = useErpText();
  return (
    <section aria-label={t("حسابات وخزن تانية (مش في الدرج)")} className="rounded-lg border border-line p-2.5">
      <p className="mb-1.5 text-xs font-semibold text-muted-foreground">{t("حسابات وخزن تانية (مش في الدرج)")}</p>
      <ul className="flex flex-col gap-1 text-sm">
        {rows.map((p) => (
          <li key={`${p.method} ${p.wallet_name} ${p.safe_name}`} className="flex items-center justify-between gap-2">
            <span className="min-w-0 wrap-anywhere">{p.wallet_name ?? wayInto(t, p)}</span>
            <span className="num shrink-0 whitespace-nowrap font-semibold">{moneyEGP(p.amount)}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Payments found never taken since: the shortage keeps its figure, and this says what of it was explained. */
export function Corrections({ s }: { s: ShiftSummary }) {
  const { tf } = useErpText();
  const rows = (s.corrections ?? []).filter((c) => !D(c.amount).isZero());
  if (!rows.length) return null;
  return (
    <ul className="rounded-lg border border-line bg-muted/40 p-2.5 text-xs leading-5 text-muted-foreground">
      {rows.map((c, i) => (
        <li key={i}>{tf("اتصحّح {amount} من العجز ده يوم {on}: دفعة {customer} ما اتاخدتش.", { amount: moneyEGP(c.amount), on: date(c.on), customer: c.customer ?? "—" })}</li>
      ))}
    </ul>
  );
}

/** What may explain a surplus: sales the server never had, deleted from the device. */
export function DeletedSales({ s }: { s: ShiftSummary }) {
  const { tf } = useErpText();
  if (!s.deleted_count) return null;
  return (
    <p className="rounded-lg border border-line bg-muted/40 p-2.5 text-xs leading-5 text-muted-foreground">
      {tf("فواتير ما اتسجّلتش واتحذفت من الجهاز: {n}، والجهاز قال إن فيها كاش {cash}. مش محسوبة في الأرقام دي، وتفاصيلها في «مين عمل إيه».", { n: s.deleted_count, cash: moneyEGP(s.deleted_cash) })}
    </p>
  );
}

/** The figures of a shift: what came in and out of the drawer and how its sales were paid. */
export function SummaryView({ s }: { s: ShiftSummary }) {
  const { t, tf } = useErpText();
  const sold = s.payment_breakdown.length > 0, held = !!s.held_lines?.length, elsewhere = s.elsewhere ?? [];
  // They add up to the cash expected: whoever counts the drawer adds them.
  const before = s.held_cash ?? null;
  const tiles: [string, string | number, ("+" | "−")?][] = [
    [t("العهدة الافتتاحية"), s.initial_amount],
    [t("مبيعات نقدي"), s.sales_total, "+"],
    ...(before === null ? [] : [[t("كاش قبل الفاتورة"), before, "+"] as [string, string, "+"]]),
    [t("الإيداعات"), s.deposits_total, "+"],
    [t("المرتجعات"), s.returns_total, "−"],
    [t("المصروفات"), s.expenses_total, "−"],
    [t("السحوبات"), s.withdrawals_total, "−"],
    [t("المورَّد إلى الخزنة"), s.revenue_delivery_total, "−"],
  ];
  return (
    <div className="flex flex-col gap-3">
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {tiles.map(([label, value, sign]) => (
          <div key={label} className="rounded-lg border border-line p-2.5">
            <p className="text-[11px] text-muted-foreground">{label}</p>
            <p className="num text-sm font-semibold">{sign && !D(value).isZero() ? signedMoney(sign, value) : money(value)}</p>
          </div>
        ))}
        <div className={`rounded-lg border border-primary/40 bg-primary/5 p-2.5 ${before === null ? "" : "col-span-full"}`}>
          <p className="text-[11px] font-semibold text-primary">{t("النقدية المتوقعة في الدرج")}</p>
          <p className="num text-base font-bold">{moneyEGP(s.expected_balance)}</p>
        </div>
      </div>
      {D(s.discounts_total).gt(0) && (
        <p className="text-xs text-muted-foreground">
          {tf("خصومات الوردية: {amount}، مخصومة بالفعل من المبيعات ومن المتوقع في الدرج.", { amount: moneyEGP(s.discounts_total) })}
          {D(s.rounding_total).gt(0) && <> {tf("منها خصم تقريب {amount}.", { amount: moneyEGP(s.rounding_total) })}</>}
        </p>
      )}
      {elsewhere.length > 0 && (
        <p className="text-xs text-muted-foreground">
          {D(s.elsewhere_total).gt(0) ? tf("المتوقع هو الدرج بس، من غير {amount} دخلت حسابات وخزن تانية.", { amount: moneyEGP(s.elsewhere_total ?? 0) })
            : t("المتوقع هو الدرج بس، من غير الحسابات والخزن التانية.")}
        </p>
      )}
      {(sold || held || elsewhere.length > 0) && (
        <div className={`grid items-start gap-3 ${sold && held ? "sm:grid-cols-2" : ""}`}>
          {sold && (
            <div className="rounded-lg border border-line p-2.5">
              <p className="mb-1.5 text-xs font-semibold text-muted-foreground">{t("المبيعات حسب طريقة الدفع")}</p>
              <ul className="flex flex-col gap-1 text-sm">
                {s.payment_breakdown.map((p, i) => (
                  <li key={i} className="flex items-center justify-between gap-2">
                    <span>{wayInto(t, p)}{p.wallet_name ? ` — ${p.wallet_name}` : ""}
                      <span className="ms-1 text-xs text-muted-foreground">({p.count === 1 ? t("فاتورة واحدة") : tf("{n} فاتورة", { n: p.count })})</span>
                    </span>
                    <span className="num shrink-0 whitespace-nowrap font-semibold">{moneyEGP(p.total)}</span>
                  </li>
                ))}
              </ul>
              <p className="mt-1.5 text-[11px] text-muted-foreground">
                {t(inAnotherSafe(s.payment_breakdown) ? "النقدي وحده في الدرج، إلا اللي دخل خزنة تانية؛ المحافظ والبنك والآجل خارجه."
                  : "النقدي وحده في الدرج؛ المحافظ والبنك والآجل خارجه.")}
              </p>
            </div>
          )}
          {held && <HeldMoney s={s} />}
          {elsewhere.length > 0 && <OtherAccounts rows={elsewhere} />}
        </div>
      )}
    </div>
  );
}

const managerIssues = (managerId: string, password: string): { manager: Issue | null; password: Issue | null } => ({
  manager: managerId ? null : { text: "اختار المدير" }, password: password ? null : { text: "المدير يكتب كلمة سره" },
});

function ManagerFields({ people, managerId, setManagerId, password, setPassword, idPrefix, said }: {
  people: ReturnType<typeof usePeople>; managerId: string; setManagerId: (v: string) => void;
  password: string; setPassword: (v: string) => void; idPrefix: string; said: (k: "manager" | "password") => string | null;
}) {
  const { t } = useErpText();
  if (people.isError) return <ErrorBox message={(people.error as Error).message} onRetry={() => people.refetch()} />;
  const none = people.isSuccess && !people.data.approvers.length;
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <div>
        <label htmlFor={`${idPrefix}-mgr`} className="mb-1 block text-xs font-semibold text-muted-foreground">{t("المدير المعتمِد *")}</label>
        <Select {...wrong(`${idPrefix}-mgr`, said("manager"))} value={managerId} onChange={(e) => setManagerId(e.target.value)} disabled={people.isLoading || none}>
          <option value="">{people.isLoading ? t("جارٍ التحميل…") : none ? t("لا يوجد من يعتمد") : t("— اختر المدير —")}</option>
          {people.data?.approvers.map((p) => <option key={p.id} value={p.id}>{p.full_name}</option>)}
        </Select>
        <Under of={`${idPrefix}-mgr`} text={said("manager")} />
      </div>
      <div>
        <label htmlFor={`${idPrefix}-pw`} className="mb-1 block text-xs font-semibold text-muted-foreground">{t("كلمة سر المدير *")}</label>
        <Input {...wrong(`${idPrefix}-pw`, said("password"))} type="password" autoComplete="off" maxLength={256} value={password} onChange={(e) => setPassword(e.target.value)} />
        <Under of={`${idPrefix}-pw`} text={said("password")} />
      </div>
    </div>
  );
}

// ── Close ─────────────────────────────────────────────────────────────────────────────────────

/** `managerId`: the manager who closes a colleague's shift; approving it with their password isn't a choice then. */
export function CloseShiftModal({ shift, summary, managerId: closer, onClose }: {
  shift: Shift | null; summary: ShiftSummary | undefined; managerId?: string; onClose: () => void;
}) {
  const qc = useQueryClient();
  const { t, tf } = useErpText();
  const { toast } = useToast();
  const [counted, setCounted] = useState("");
  const [keep, setKeep] = useState("");
  const [notes, setNotes] = useState("");
  const [withManager, setWithManager] = useState(false);
  const [managerId, setManagerId] = useState("");
  const [password, setPassword] = useState("");
  const [said, setSaid] = useState("");
  const inDrawer = readAs(counted), toLeave = readAs(keep) || inDrawer;
  const rest = inDrawer && !moneyIssue(counted, "") && !nextDayIssue(counted, keep) ? D(inDrawer).minus(D(toLeave)) : D(0);
  const people = usePeople(shift && (withManager || rest.gt(0)) ? shift.id : null);
  // With a manager and one safe it can be, it is that one, as it always was.
  const where = said || (withManager && people.data?.safe ? `safe:${people.data.safe}` : "");

  useEffect(() => {
    setSaid(""); setCounted(""); setKeep(""); setNotes(""); setWithManager(!!closer); setManagerId(closer ?? ""); setPassword("");
  }, [shift?.id, closer]);

  const diff = summary ? closeDifference(counted, summary.expected_balance) : null;
  const keepIssue = nextDayIssue(counted, keep);
  const form = useIssues({
    counted: moneyIssue(counted, "عِدّ اللي في الدرج واكتبه. لو فاضي اكتب 0."),
    keep: keepIssue ? { text: keepIssue, now: true } : null,
    ...(withManager ? managerIssues(managerId, password) : { manager: null, password: null }),
  }, shift?.id);
  const { unsent, sends } = useUnsentSales(shift?.warehouse_id, shift?.cashier_id);
  const away = useTillAway(summary?.till_away_since, shift);
  const close = useMutation({
    mutationFn: () => {
      const body = { closing_balance: readAs(counted), next_day_drawer: readAs(keep) || null, notes: notes.trim() || null, ...(rest.gt(0) && { rest: restTo(where) }) };
      return withManager
        ? api.post<{ variance: number }>(`/shifts/${shift!.id}/close-with-manager`, { ...body, manager_id: managerId, manager_password: password })
        : api.post<{ variance: number }>(`/shifts/${shift!.id}/close`, body);
    },
    onSuccess: (r) => {
      const v = Number(r?.variance ?? 0);
      toast(v === 0 ? "success" : "warning", v === 0 ? t("أُغلقت الوردية، والدرج مطابق") : tf(v < 0 ? "أُغلقت الوردية بعجز {amount}" : "أُغلقت الوردية بزيادة {amount}", { amount: moneyEGP(Math.abs(v)) }));
      refreshShift(qc);
      onClose();
    },
  });
  const blocked = close.isPending || (sends && unsent.length > 0);

  return (
    <Modal open={!!shift} onClose={onClose} title={closer ? tf("إغلاق وردية {name}", { name: shift?.cashier_name ?? "—" }) : t("إغلاق الوردية")} wide>
      <form className={`flex flex-col gap-4 max-sm:[&_input:not([type=checkbox])]:h-11 max-sm:[&_select]:h-11 ${RED_WHEN_WRONG}`} onSubmit={(e) => { e.preventDefault(); if (!blocked && form.ready()) close.mutate(); }} ref={form.form} noValidate>
        <UnsentNotice warehouseId={shift?.warehouse_id} cashierId={shift?.cashier_id} />
        <TillAway since={away} stopped={summary?.cashier_stopped} />
        <StillOwed owed={summary?.still_owed} />
        {summary ? <SummaryView s={summary} /> : <p className="text-xs text-muted-foreground">{t("جارٍ حساب ملخص الوردية…")}</p>}
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label htmlFor="close-counted" className="mb-1 block text-xs font-semibold text-muted-foreground">{t("النقدية المعدودة في الدرج *")}</label>
            <Input {...wrong("close-counted", form.said("counted"))} autoFocus className="num text-lg font-bold" inputMode="decimal" value={counted} onChange={(e) => setCounted(e.target.value)} />
            <Under of="close-counted" text={form.said("counted")} />
            {diff && (
              <p className={`mt-1 text-xs font-semibold ${diff.value.isZero() ? "text-success-ink" : diff.value.lt(0) ? "text-destructive-ink" : "text-warning-ink"}`}>
                {t(diff.label)}{diff.value.isZero() ? "" : ` ${moneyEGP(diff.value.abs())}`}
              </p>
            )}
          </div>
          <div>
            <label htmlFor="close-keep" className="mb-1 block text-xs font-semibold text-muted-foreground">{t("يُترك في الدرج للوردية التالية")}</label>
            <Input {...wrong("close-keep", form.said("keep"))} className="num" inputMode="decimal" placeholder={t("كل المعدود")} value={keep} onChange={(e) => setKeep(e.target.value)} />
            <Under of="close-keep" text={form.said("keep")} />
          </div>
        </div>
        {rest.gt(0) && <RestQuestion counted={money(inDrawer)} left={money(toLeave)} amount={money(rest)} places={people.data} manager={withManager} value={where} onChange={setSaid} />}
        <div>
          <label htmlFor="close-notes" className="mb-1 block text-xs font-semibold text-muted-foreground">{t("ملاحظات")}</label>
          <Input id="close-notes" maxLength={1000} value={notes} onChange={(e) => setNotes(e.target.value)} />
        </div>
        {closer ? <p className="text-sm">{t("بتعتمد القفل بكلمة سرك.")}</p> : (
          <label className="flex min-h-11 items-center gap-2 text-sm">
            <input type="checkbox" checked={withManager} onChange={(e) => setWithManager(e.target.checked)} />
            {t("الإغلاق بحضور مدير يعتمد بكلمة سره")}
          </label>
        )}
        {withManager && (
          <>
            <ManagerFields people={people} managerId={managerId} setManagerId={setManagerId} password={password} setPassword={setPassword} idPrefix="close" said={form.said} />
            <p className="text-[11px] text-muted-foreground">
              {t("الفرق بيفضل على الوردية، ومابيتخصمش من مرتب حد لوحده.")}
            </p>
          </>
        )}
        {close.isError && <ErrorBox message={(close.error as Error).message} />}
        <div className="flex gap-2">
          <Button type="submit" variant="danger" className="h-11 flex-1 font-bold" disabled={blocked}>
            {close.isPending ? <Spinner /> : t("إغلاق الوردية")}
          </Button>
          <Button type="button" variant="ghost" className="h-11 flex-1" onClick={onClose}>{t("إلغاء")}</Button>
        </div>
      </form>
    </Modal>
  );
}

// ── Revenue delivery ──────────────────────────────────────────────────────────────────────────

export function RevenueDeliveryModal({ shift, expected, onClose }: { shift: Shift | null; expected: string | undefined; onClose: () => void }) {
  const qc = useQueryClient();
  const { t, tf } = useErpText();
  const { byPlace, named } = useAccountPlaces();
  const { toast } = useToast();
  const [safeId, setSafeId] = useState("");
  const [amount, setAmount] = useState("");
  const [notes, setNotes] = useState("");
  const [managerId, setManagerId] = useState("");
  const [password, setPassword] = useState("");
  const people = usePeople(shift?.id ?? null);
  const branch = shift?.warehouse_id ?? undefined;
  const safes = useQuery({ queryKey: ["safes", { branch }], queryFn: () => api.get<SafeRow[]>("/safes", { branch }), enabled: !!shift });
  const active = (safes.data ?? []).filter((s) => s.is_active !== false);

  useEffect(() => {
    setSafeId(""); setAmount(""); setNotes(""); setManagerId(""); setPassword("");
    deliver.reset();
  }, [shift?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const own = cashSafeOf(safes.data, branch);
  useEffect(() => { if (own) setSafeId((was) => was || own); }, [own, shift?.id]);

  const over = expected !== undefined && D(readAs(amount) || "0").gt(D(expected));
  const form = useIssues({
    safe: safeId ? null : { text: "اختار الخزنة" },
    amount: over ? { text: "المبلغ أكبر من النقدية المتوقعة في الدرج", now: true } : moneyIssue(amount, "اكتب مبلغ أكبر من صفر", true),
    ...managerIssues(managerId, password),
  }, shift?.id);
  const deliver = useWriteOnce({
    mutationFn: (_: void, once) => once.post<{ doc_number: string; safe: string; received_by: string }>(`/shifts/${shift!.id}/revenue-delivery`, {
      amount: readAs(amount), safe_id: safeId, manager_id: managerId, manager_password: password, notes: notes.trim() || null,
    }),
    onSuccess: (r) => {
      toast("success", tf("وصل المبلغ إلى {safe}. مستند {doc}، استلمه {who}", { safe: r.safe, doc: r.doc_number, who: r.received_by }));
      refreshShift(qc);
      onClose();
    },
  });

  return (
    <Modal open={!!shift} onClose={onClose} title={t("توريد إيرادات من الدرج إلى خزنة")}>
      <form className={`flex flex-col gap-4 max-sm:[&_input:not([type=checkbox])]:h-11 max-sm:[&_select]:h-11 ${RED_WHEN_WRONG}`} onSubmit={(e) => { e.preventDefault(); if (!deliver.isPending && form.ready()) deliver.mutate(); }} ref={form.form} noValidate>
        {expected !== undefined && (
          <p className="rounded-lg border border-line bg-secondary/30 p-2.5 text-sm">
            {t("النقدية المتوقعة في الدرج الآن:")} <strong className="num">{moneyEGP(expected)}</strong>
          </p>
        )}
        <div>
          <label htmlFor="rd-safe" className="mb-1 block text-xs font-semibold text-muted-foreground">{t("الخزنة *")}</label>
          {safes.isError ? (
            <ErrorBox message={(safes.error as Error).message} onRetry={() => safes.refetch()} />
          ) : (
            <Select {...wrong("rd-safe", form.said("safe"))} value={safeId} onChange={(e) => setSafeId(e.target.value)} disabled={safes.isLoading}>
              <option value="">{safes.isSuccess && !active.length ? t("لا توجد خزائن — أضفها من شاشة المالية") : t("— اختر الخزنة —")}</option>
              {(byPlace(active, branch) ?? [{ label: "", rows: active }]).map((p) => {
                const rows = p.rows.map((s) => <option key={s.id} value={s.id}>{named(s, branch)}</option>);
                return p.label ? <optgroup key={p.label} label={p.label}>{rows}</optgroup> : rows;
              })}
            </Select>
          )}
          <Under of="rd-safe" text={form.said("safe")} />
        </div>
        <div>
          <label htmlFor="rd-amount" className="mb-1 block text-xs font-semibold text-muted-foreground">{t("المبلغ (ج.م) *")}</label>
          <Input {...wrong("rd-amount", form.said("amount"))} className="num text-lg font-bold" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} />
          <Under of="rd-amount" text={form.said("amount")} />
        </div>
        <ManagerFields people={people} managerId={managerId} setManagerId={setManagerId} password={password} setPassword={setPassword} idPrefix="rd" said={form.said} />
        <div>
          <label htmlFor="rd-notes" className="mb-1 block text-xs font-semibold text-muted-foreground">{t("ملاحظات")}</label>
          <Input id="rd-notes" maxLength={1000} value={notes} onChange={(e) => setNotes(e.target.value)} />
        </div>
        {deliver.isError && <ErrorBox message={(deliver.error as Error).message} />}
        <Button type="submit" className="h-11 w-full font-bold" disabled={deliver.isPending}>
          {deliver.isPending ? <Spinner /> : t("توريد المبلغ")}
        </Button>
      </form>
    </Modal>
  );
}

// ── Handover ──────────────────────────────────────────────────────────────────────────────────

export function HandoverModal({ shift, expected, awaySince, stopped, onClose }: { shift: Shift | null; expected: string | undefined; awaySince?: string | null; stopped?: boolean; onClose: () => void }) {
  const qc = useQueryClient();
  const { t, tf } = useErpText();
  const { toast } = useToast();
  const [toUser, setToUser] = useState("");
  const [amount, setAmount] = useState("");
  const [notes, setNotes] = useState("");
  const people = usePeople(shift?.id ?? null);

  useEffect(() => {
    setToUser(""); setNotes("");
    setAmount(expected !== undefined ? D(expected).toFixed(2) : "");
  }, [shift?.id, expected]);

  const diff = expected !== undefined ? closeDifference(amount, expected) : null;
  const form = useIssues({ to: toUser ? null : { text: "اختار اللي هيستلم" }, amount: moneyIssue(amount, "اكتب المبلغ اللي هيستلمه. لو مفيش اكتب 0.") }, shift?.id);
  const { unsent, sends } = useUnsentSales(shift?.warehouse_id, shift?.cashier_id);
  const away = useTillAway(awaySince, shift);
  const handover = useMutation({
    mutationFn: () => api.post<Shift>(`/shifts/${shift!.id}/transfer`, { to_user_id: toUser, amount: readAs(amount), notes: notes.trim() || null }),
    onSuccess: (r) => {
      toast("success", r.cashier_name ? tf("سُلِّمت العهدة إلى {name}، وأُغلقت ورديتك", { name: r.cashier_name }) : t("سُلِّمت العهدة، وأُغلقت ورديتك"));
      refreshShift(qc);
      onClose();
    },
  });
  const receivers = people.data?.receivers ?? [];
  const blocked = handover.isPending || (sends && unsent.length > 0);

  return (
    <Modal open={!!shift} onClose={onClose} title={t("تسليم العهدة لزميل")}>
      <form className={`flex flex-col gap-4 max-sm:[&_input:not([type=checkbox])]:h-11 max-sm:[&_select]:h-11 ${RED_WHEN_WRONG}`} onSubmit={(e) => { e.preventDefault(); if (!blocked && form.ready()) handover.mutate(); }} ref={form.form} noValidate>
        <UnsentNotice warehouseId={shift?.warehouse_id} cashierId={shift?.cashier_id} />
        <TillAway since={away} stopped={stopped} />
        <p className="text-xs text-muted-foreground">
          {t("ورديتك بتتقفل بالمبلغ اللي سلّمته، وبتتفتح لزميلك وردية بيه في الفرع ده، وبيتسجّل مستند تسليم. والفرق بيفضل على ورديتك، ومابيتخصمش من مرتبك لوحده.")}
        </p>
        <div>
          <label htmlFor="ho-user" className="mb-1 block text-xs font-semibold text-muted-foreground">{t("المستلم *")}</label>
          {people.isError ? (
            <ErrorBox message={(people.error as Error).message} onRetry={() => people.refetch()} />
          ) : (
            <Select {...wrong("ho-user", form.said("to"))} value={toUser} onChange={(e) => setToUser(e.target.value)} disabled={people.isLoading}>
              <option value="">{people.isLoading ? t("جارٍ التحميل…") : receivers.length ? t("— اختر الزميل —") : t("لا يوجد زميل متاح في هذا الفرع")}</option>
              {receivers.map((p) => <option key={p.id} value={p.id}>{p.full_name}</option>)}
            </Select>
          )}
          <Under of="ho-user" text={form.said("to")} />
        </div>
        <div>
          <label htmlFor="ho-amount" className="mb-1 block text-xs font-semibold text-muted-foreground">{t("المبلغ المسلَّم فعلاً (ج.م) *")}</label>
          <Input {...wrong("ho-amount", form.said("amount"))} className="num text-lg font-bold" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} />
          <Under of="ho-amount" text={form.said("amount")} />
          {diff && !diff.value.isZero() && (
            <p className="mt-1 text-xs text-warning-ink">{tf(diff.value.lt(0) ? "عجز {amount} عن المتوقع" : "زيادة {amount} عن المتوقع", { amount: moneyEGP(diff.value.abs()) })}</p>
          )}
        </div>
        <div>
          <label htmlFor="ho-notes" className="mb-1 block text-xs font-semibold text-muted-foreground">{t("ملاحظات")}</label>
          <Input id="ho-notes" maxLength={1000} value={notes} onChange={(e) => setNotes(e.target.value)} />
        </div>
        {handover.isError && <ErrorBox message={(handover.error as Error).message} />}
        <Button type="submit" className="h-11 w-full font-bold" disabled={blocked}>
          {handover.isPending ? <Spinner /> : t("تسليم العهدة")}
        </Button>
      </form>
    </Modal>
  );
}

// ── A past shift ──────────────────────────────────────────────────────────────────────────────

/** `branch`: its name, when it isn't the branch the page is about. */
export function ShiftSummaryModal({ shift, branch, onCloseShift, onClose }: { shift: Shift | null; branch?: string; onCloseShift?: () => void; onClose: () => void }) {
  const { t, tf, lang } = useErpText();
  const summary = useQuery({
    queryKey: ["shift-summary", shift?.id],
    queryFn: () => api.get<ShiftSummary>(`/shifts/${shift!.id}/summary`),
    enabled: !!shift,
  });
  return (
    <Modal open={!!shift} onClose={onClose} title={shift ? tf("وردية {name}، {when}", { name: shift.cashier_name ?? "—", when: dateTime(shift.started_at) }) : ""} wide>
      {shift && (
        <div className="flex flex-col gap-4">
          <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
            <ShiftBadge shift={shift} />
            {branch && <span className="font-semibold text-foreground" lang={lang(branch)}>{branch}</span>}
            {shift.closed_at && <span>{tf("أُغلقت {when}", { when: dateTime(shift.closed_at) })}</span>}
            {summary.data?.opened_by_name && <span>{shift.closed_at ? "· " : ""}{tf("فتحها {name} باسم الكاشير", { name: `\u2068${summary.data.opened_by_name}\u2069` })}</span>}
            {shift.notes && <span>· {shift.notes}</span>}
          </div>
          {summary.isLoading ? (
            <div className="grid place-items-center p-8"><Spinner /></div>
          ) : summary.isError ? (
            <ErrorBox message={(summary.error as Error).message} onRetry={() => summary.refetch()} />
          ) : summary.data && (
            <>
              <SummaryView s={summary.data} />
              {summary.data.closing_balance != null && (
                <p className="text-sm">
                  {t(summary.data.counted_at ? "النقدية المعدودة" : "المعدود عند الإغلاق")} <strong className="num">{moneyEGP(summary.data.closing_balance)}</strong>
                  {summary.data.variance != null && Number(summary.data.variance) !== 0 && (
                    <span className={Number(summary.data.variance) < 0 ? "text-destructive-ink" : "text-warning-ink"}>
                      {" "}· {t(Number(summary.data.variance) < 0 ? "عجز" : "زيادة")} <span className="num">{money(Math.abs(Number(summary.data.variance)))}</span>
                    </span>
                  )}
                </p>
              )}
              <RestLine rest={summary.data.rest} />
              {shift.status === "closed" && <ShiftCount key={shift.id} shift={shift} s={summary.data} onCounted={onClose} />}
              <LateSales s={summary.data} counted={summary.data.closing_balance != null} />
              <Corrections s={summary.data} />
              <DeletedSales s={summary.data} />
              {onCloseShift && <Button variant="outline" className="h-11 self-start" onClick={onCloseShift}>{t("عدّ الدرج وإغلاق الوردية")}</Button>}
            </>
          )}
        </div>
      )}
    </Modal>
  );
}
