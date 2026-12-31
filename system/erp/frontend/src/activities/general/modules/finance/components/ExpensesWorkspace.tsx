// Expenses and their approval: a paged, filtered list; a draft is edited, approved (the money leaves
// its safe or wallet) or rejected; after a decision only the notes and the recurrence change; an
// approved expense is cancelled (its money goes back), never deleted. A recurring expense makes its
// next draft by itself each night when it is due (FIN-9).
import { useEffect, useMemo, useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Ban, Check, Pencil, Plus, ReceiptText, Repeat, Trash2, X } from "lucide-react";
import { Skeleton } from "@/components/kit/skeleton";
import { ListFilters, ListRow, ListRows, ResponsiveList } from "@/components/app/list";
import { Money } from "@/components/app/shared";
import { ExcelActions } from "@app/components/ExcelActions";
import { api, ApiError } from "@/lib/api";
import { D, date as fmtDate, readAmount } from "@/lib/format";
import { AmountInput, StillNeeded } from "@app/components/AmountInput";
import { sound } from "@/lib/sound";
import { useAuth } from "@/stores/auth";
import { Badge, Button, ConfirmDialog, Empty, ErrorBox, Input, Modal, Select, Spinner, useToast } from "@/components/ui";
import { AwayNote, useAway, useOwnBranches } from "@app/components/BranchNote";
import { PaySourceSelect, sourceFields } from "@app/components/PaySourceSelect";
import { countForm, type CountForms } from "@app/lib/countForm";
import { moneyIn, useCurrency } from "@app/lib/currency";
import { useErpText } from "@app/lib/erpStrings";
import { useVat } from "@app/lib/vat";
import {
  EXPENSE_STATUS, expenseActions, expenseStatus, type ExpenseForm, type ExpenseStatus, INTERVAL_LABEL, pageCount,
  recurrenceBody, type RecurringInterval,
} from "../lib";

interface Expense {
  id: string;
  amount: string;
  tax_amount?: string;
  description: string;
  status: ExpenseStatus;
  date: string;
  is_recurring: boolean;
  recurring_interval: RecurringInterval | null;
  recurring_end_date: string | null;
  recurred_from: string | null;
  payment_method: string | null;
  safe_id: string | null;
  wallet_id: string | null;
  category_id: string | null;
  vendor_id: string | null;
  warehouse_id: string | null;
  notes: string | null;
  category_name?: string | null;
  vendor_name?: string | null;
  warehouse_name?: string | null;
  created_by_name?: string | null;
  /** What a customer's payment never taken owes the cashier who left: his name, and whose payment it was. */
  correction_id?: string | null;
  owed_to?: string | null;
  owed_for?: string | null;
}

/** `within_balance`: a safe pays no more than it holds (the finance setting). */
interface ExpensePage { data: Expense[]; total: number; page: number; page_size: number; within_balance: boolean }
interface Named { id: string; name: string; type?: string; is_active?: boolean }

const PAGE_SIZE = 25;
const EXPENSES: CountForms = ["مصروف واحد", "مصروفين", "{n} مصروفات", "{n} مصروف"];
const sourceOf = (e: Expense) => (e.wallet_id ? `wallet:${e.wallet_id}` : e.safe_id ? `safe:${e.safe_id}` : "");

const emptyForm = (): ExpenseForm => ({
  description: "", amount: "", tax_amount: "", date: "", category_id: "", vendor_id: "", warehouse_id: "",
  payment_method: "cash", source: "", notes: "", is_recurring: false, recurring_interval: "monthly", recurring_end_date: "",
});

const formOf = (e: Expense): ExpenseForm => ({
  description: e.description, amount: D(e.amount).toFixed(2), tax_amount: D(e.tax_amount ?? 0).gt(0) ? D(e.tax_amount!).toFixed(2) : "",
  date: e.date ?? "", category_id: e.category_id ?? "", vendor_id: e.vendor_id ?? "", warehouse_id: e.warehouse_id ?? "",
  payment_method: e.payment_method ?? "cash", source: sourceOf(e), notes: e.notes ?? "", is_recurring: e.is_recurring,
  recurring_interval: e.recurring_interval ?? "monthly", recurring_end_date: e.recurring_end_date ?? "",
});

/** `linked`: an expense to open on, from another page: it alone is listed, and its approval is asked if it waits for it. */
export function ExpensesWorkspace({ start, linked }: { start?: Partial<ExpenseForm> | null; linked?: string | null }) {
  const { t, tf, lang } = useErpText();
  const qc = useQueryClient();
  const { toast } = useToast();
  const cur = useCurrency();
  const vat = useVat();
  const manage = useAuth((s) => s.can("finance"));
  const away = useAway();
  const [filters, setFilters] = useState({ status: "", search: "", date_from: "", date_to: "", expense_id: linked ?? "" });
  const [page, setPage] = useState(1);
  const [editing, setEditing] = useState<{ row: Expense | null; form: ExpenseForm } | null>(
    start ? { row: null, form: { ...emptyForm(), ...start } } : null);
  const [picked, setApproving] = useState<Expense | null>(null);
  const [opened, setOpened] = useState(linked);
  const [approveSource, setApproveSource] = useState("");
  const [rejecting, setRejecting] = useState<Expense | null>(null);
  const [rejectNote, setRejectNote] = useState("");
  const [cancelling, setCancelling] = useState<Expense | null>(null);
  const [cancelReason, setCancelReason] = useState("");
  const [deleting, setDeleting] = useState<Expense | null>(null);
  /** On a phone: the expense whose details and actions are open. */
  const [shown, setShown] = useState<Expense | null>(null);

  const list = useQuery({
    queryKey: ["expenses", filters, page],
    queryFn: () => api.get<ExpensePage>("/expenses", { ...filters, page, page_size: PAGE_SIZE }),
    placeholderData: keepPreviousData,
  });
  const cats = useQuery({ queryKey: ["fin-cats"], queryFn: () => api.get<Named[]>("/financial-categories") });
  const vendors = useQuery({ queryKey: ["fin-vendors"], queryFn: () => api.get<Named[]>("/expense-vendors"), enabled: manage });

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["expenses"] });
    qc.invalidateQueries({ queryKey: ["safes"] });
    qc.invalidateQueries({ queryKey: ["wallets"] });
  };
  const done = (msg: string) => {
    sound.success();
    toast("success", msg);
    refresh();
  };

  const save = useMutation({
    mutationFn: ({ row, form }: { row: Expense | null; form: ExpenseForm }) => {
      const notesOnly = row && expenseActions(row).edit === "notes";
      if (notesOnly) return api.put(`/expenses/${row.id}`, { notes: form.notes || null, ...(!row.correction_id && recurrenceBody(form)) });
      const src = sourceFields(form.source);
      const body = {
        description: form.description.trim(),
        amount: readAmount(form.amount, 2)?.toFixed(2),
        tax_amount: (vat.data?.vat_registered && readAmount(form.tax_amount, 2)?.toFixed(2)) || "0",
        date: form.date || undefined,
        category_id: form.category_id || null,
        vendor_id: form.vendor_id || null,
        warehouse_id: form.warehouse_id || null,
        payment_method: src.wallet_id ? "wallet" : form.payment_method,
        ...src,
        notes: form.notes || null,
        ...recurrenceBody(form),
      };
      return row ? api.put(`/expenses/${row.id}`, body) : api.post("/expenses", body);
    },
    onSuccess: (_r, v) => {
      setEditing(null);
      done(v.row ? t("حُفظ المصروف") : t("سُجّل المصروف مسودةً بانتظار الاعتماد"));
    },
    onError: () => sound.error(),
  });

  const approve = useMutation({
    mutationFn: (today: boolean) => api.post(`/expenses/${approving!.id}/approve`,
      { approved: true, ...sourceFields(approveSource), ...(today && { date_today: true }) }),
    onSuccess: (_r, today) => {
      closeApproval();
      done(today ? t("اعتُمد المصروف بتاريخ النهارده وصُرف المبلغ") : t("اعتُمد المصروف وصُرف المبلغ"));
    },
    onError: () => sound.error(),
  });
  // Its month is closed: the button records it as of today instead.
  const offersToday = approve.error instanceof ApiError && !!(approve.error.body as { can_date_today?: boolean } | undefined)?.can_date_today;
  const reject = useMutation({
    mutationFn: () => api.post(`/expenses/${rejecting!.id}/approve`, { approved: false, notes: rejectNote || null }),
    onSuccess: () => {
      setRejecting(null);
      setRejectNote("");
      done(t("رُفض المصروف"));
    },
    onError: () => sound.error(),
  });
  const cancel = useMutation({
    mutationFn: () => api.post(`/expenses/${cancelling!.id}/cancel`, { reason: cancelReason || null }),
    onSuccess: () => {
      setCancelling(null);
      setCancelReason("");
      done(t("أُلغي المصروف وعاد المبلغ إلى مصدره"));
    },
    onError: () => sound.error(),
  });
  const remove = useMutation({
    mutationFn: (e: Expense) => api.del(`/expenses/${e.id}`),
    onSuccess: () => {
      setDeleting(null);
      done(t("حُذف المصروف"));
    },
    onError: (e) => {
      setDeleting(null);
      sound.error();
      toast("error", (e as Error).message);
    },
  });

  const rows = list.data?.data ?? [];
  const approving = picked ?? rows.find((e) => e.id === opened && e.status === "draft") ?? null;
  const closeApproval = () => { setApproving(null); setOpened(null); };
  const statusName = (s: ExpenseStatus) => (s === "approved" ? "معتمد" : EXPENSE_STATUS[s].label);
  const clearFilters = () => { setFilters({ status: "", search: "", date_from: "", date_to: "", expense_id: "" }); setPage(1); };
  const actions = (e: Expense, phone = false) => {
    const can = expenseActions(e);
    const size = phone ? "h-11 text-sm" : "h-8 text-xs";
    const icon = phone ? "h-11 gap-1.5 text-sm" : "size-8 px-0!";
    const act = (what: () => void) => () => { setShown(null); what(); };
    return (
      <>
        {can.approve && (
          <Button variant={phone ? "default" : "outline"} size="sm" className={`${size} font-bold`} onClick={act(() => { setApproving(e); setApproveSource(sourceOf(e)); })}>
            <Check className="size-3.5" /> {t("اعتماد")}
          </Button>
        )}
        {can.reject && (
          <Button variant="ghost" size="sm" className={`${size} text-danger`} onClick={act(() => { setRejecting(e); setRejectNote(""); })}>{t("رفض")}</Button>
        )}
        {can.cancel && (
          <Button variant="ghost" size="sm" className={`${size} gap-1 text-danger`} onClick={act(() => setCancelling(e))}>
            <Ban className="size-3.5" /> {t("إلغاء")}
          </Button>
        )}
        {e.payment_method !== "payroll" && (
          <Button variant="ghost" size={phone ? "sm" : "icon"} aria-label={tf("تعديل {name}", { name: e.description })} className={icon}
                  onClick={act(() => setEditing({ row: e, form: formOf(e) }))}>
            <Pencil className="size-4" /> {phone && t("تعديل")}
          </Button>
        )}
        {can.remove && (
          <Button variant="ghost" size={phone ? "sm" : "icon"} aria-label={tf("حذف {name}", { name: e.description })} className={`${icon} text-danger`}
                  onClick={act(() => setDeleting(e))}>
            <Trash2 className="size-4" /> {phone && t("حذف")}
          </Button>
        )}
      </>
    );
  };
  const owed = (e: Expense | null, said = "ده حق {name} من تصحيح دفعة {customer}.") =>
    e?.correction_id ? tf(said, { name: e.owed_to ?? "", customer: e.owed_for ?? "" }) : null;
  const pages = pageCount(list.data?.total ?? 0, PAGE_SIZE);
  const setFilter = (k: keyof typeof filters, v: string) => {
    setFilters({ ...filters, [k]: v });
    setPage(1);
  };
  const filtered = useMemo(() => Object.values(filters).some(Boolean), [filters]);
  const [back, toSource] = t("سيعود مبلغ {amount} إلى الخزنة أو المحفظة التي صُرف منها، ويبقى المصروف في السجل بحالة ملغى.").split(" {amount} ");

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-base font-bold text-ink">{t("سجل المصروفات واعتمادها")}</h2>
          <p className="text-xs text-muted">
            {t("يخرج المبلغ من الخزنة أو المحفظة عند الاعتماد. المصروف المعتمد لا يُحذف: يُلغى فيعود المبلغ إلى مصدره. المصروف الدوري يُنشئ مسودته التالية تلقائياً عند حلول موعدها.")}
          </p>
        </div>
        {manage && (
          <div className="flex flex-wrap items-center gap-2">
            <ExcelActions list="expenses" params={{ search: filters.search, status: filters.status, from_date: filters.date_from, to_date: filters.date_to }} />
            <Button onClick={() => setEditing({ row: null, form: emptyForm() })} className="gap-1.5 font-bold text-xs h-9 rounded-xl">
              <Plus className="size-4" /> {t("تسجيل مصروف جديد")}
            </Button>
          </div>
        )}
      </div>

      <div className="md:rounded-xl md:border md:border-line md:bg-card md:p-3">
      <ListFilters active={[filters.status, filters.date_from, filters.date_to].filter(Boolean).length}
                   said={<span className="flex flex-wrap items-center justify-between gap-x-3">
                     <span>{[filters.status && t(statusName(filters.status as ExpenseStatus)), filters.date_from && `${t("من تاريخ")} ${fmtDate(filters.date_from)}`,
                             filters.date_to && `${t("إلى تاريخ")} ${fmtDate(filters.date_to)}`].filter(Boolean).join(" · ")}</span>
                     <button type="button" className="min-h-11 font-medium text-ink underline underline-offset-4" onClick={clearFilters}>{t("مسح الفلاتر")}</button>
                   </span>}
                   search={<>
          <label htmlFor="exp-search" className="mb-1 block text-xs font-medium text-muted max-md:sr-only">{t("بحث")}</label>
          <Input id="exp-search" className="max-md:h-11 md:w-52" maxLength={128} value={filters.search} placeholder={t("البيان أو الجهة")}
                 onChange={(e) => setFilter("search", e.target.value)} />
        </>}>
        <div>
          <label htmlFor="exp-status" className="mb-1 block text-xs font-medium text-muted">{t("الحالة")}</label>
          <Select id="exp-status" className="max-md:h-11 md:w-44" value={filters.status} onChange={(e) => setFilter("status", e.target.value)}>
            <option value="">{t("كل الحالات")}</option>
            {(Object.keys(EXPENSE_STATUS) as ExpenseStatus[]).map((s) => <option key={s} value={s}>{t(statusName(s))}</option>)}
          </Select>
        </div>
        <div>
          <label htmlFor="exp-from" className="mb-1 block text-xs font-medium text-muted">{t("من تاريخ")}</label>
          <Input id="exp-from" type="date" className="num max-md:h-11 md:w-40" value={filters.date_from} onChange={(e) => setFilter("date_from", e.target.value)} />
        </div>
        <div>
          <label htmlFor="exp-to" className="mb-1 block text-xs font-medium text-muted">{t("إلى تاريخ")}</label>
          <Input id="exp-to" type="date" className="num max-md:h-11 md:w-40" value={filters.date_to} onChange={(e) => setFilter("date_to", e.target.value)} />
        </div>
        {filtered && (
          <Button variant="ghost" size="sm" className="max-md:hidden" onClick={clearFilters}>
            <X className="size-4" /> {t("مسح الفلاتر")}
          </Button>
        )}
      </ListFilters>
      </div>

      {list.isLoading ? (
        <div className="space-y-2" aria-busy="true" aria-label={t("جارٍ التحميل")}>
          <Skeleton className="h-12 w-full rounded-xl" />
          {Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-14 w-full rounded-xl" />)}
        </div>
      ) : list.isError ? (
        <ErrorBox message={(list.error as Error).message} onRetry={() => list.refetch()} />
      ) : !rows.length ? (
        <Empty text={filtered ? t("لا توجد مصروفات تطابق الفلاتر") : t("لا توجد مصروفات مسجلة بعد")}
               hint={filtered ? t("غيّر الفلاتر أو امسحها") : t("سجّل مصروفاً ثم اعتمده ليُصرف من الخزنة أو المحفظة")}
               icon={<ReceiptText className="size-10" />}
               action={manage && !filtered ? <Button onClick={() => setEditing({ row: null, form: emptyForm() })}><Plus className="size-4" /> {t("تسجيل مصروف")}</Button> : undefined} />
      ) : (
        <div className="flex flex-col gap-3">
        <ResponsiveList tableFrom={820} table={<div className="rounded-2xl border border-line bg-card overflow-hidden shadow-xs">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-line bg-elevated/50 text-xs font-bold text-muted">
                  <th className="p-3 text-start">{t("التاريخ")}</th>
                  <th className="p-3 text-start">{t("البيان")}</th>
                  <th className="p-3 text-end">{t("المبلغ")}</th>
                  <th className="p-3 text-start">{t("التصنيف / الجهة")}</th>
                  <th className="p-3 text-start">{t("الحالة")}</th>
                  <th className="p-3 text-end">{t("إجراءات")}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line/60">
                {rows.map((e) => {
                  return (
                    <tr key={e.id} className="hover:bg-elevated/40 transition-colors">
                      <td className="p-3 text-xs text-muted whitespace-nowrap">{fmtDate(e.date)}</td>
                      <td className="p-3">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className={`font-semibold ${e.status === "cancelled" ? "line-through text-muted" : "text-ink"}`} lang={lang(e.description)}>{e.description}</span>
                          {e.is_recurring && (
                            <Badge tone="brand"><Repeat className="size-3" /> {t(INTERVAL_LABEL[e.recurring_interval ?? "monthly"])}</Badge>
                          )}
                          {e.recurred_from && <span className="text-[11px] text-muted">{t("تكرار تلقائي")}</span>}
                        </div>
                        {(e.warehouse_name || e.notes) && (
                          <div className="mt-0.5 text-[11px] text-muted" lang={lang(`${e.warehouse_name ?? ""}${e.notes ?? ""}`)}>{[e.warehouse_name, e.notes].filter(Boolean).join(" · ")}</div>
                        )}
                      </td>
                      <td className="num p-3 text-end font-bold whitespace-nowrap">
                        {moneyIn(e.amount, cur)}
                        {D(e.tax_amount ?? 0).gt(0) && <div className="text-[10px] font-normal text-muted"><bdi>{tf("منها ضريبة {amount}", { amount: moneyIn(e.tax_amount!, cur) })}</bdi></div>}
                      </td>
                      <td className="p-3 text-xs text-muted" lang={lang(`${e.category_name ?? ""}${e.vendor_name ?? ""}`)}>{[e.category_name, e.vendor_name].filter(Boolean).join(" · ") || "—"}</td>
                      <td className="p-3"><Badge tone={expenseStatus(e).tone}>{t(expenseStatus(e).label)}</Badge></td>
                      <td className="p-3">
                        {manage && <div className="flex items-center justify-end gap-1">{actions(e)}</div>}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>}>
          <ListRows label={t("المصروفات")}>
            {rows.map((e) => {
              const { label, tone } = expenseStatus(e);
              const gone = e.status === "cancelled" || e.status === "rejected";
              return (
                <ListRow key={e.id} wholeName title={<span lang={lang(e.description)} className={gone ? "text-muted" : ""}>{e.description}</span>}
                         openLabel={`${e.description} · ${t("التفاصيل")}`} onOpen={() => setShown(e)}
                         amount={<Money value={e.amount} currency={cur} className={gone ? "text-muted line-through" : ""} />}
                         details={[fmtDate(e.date), e.category_name && <span lang={lang(e.category_name)}>{e.category_name}</span>]}
                         aside={tone !== "success" && <span className={tone === "warning" ? "text-warning-ink" : ""}>{t(label)}</span>} />
              );
            })}
          </ListRows>
        </ResponsiveList>
          <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-1 text-xs text-muted">
            <bdi>{tf(EXPENSES[countForm(list.data?.total ?? 0)], { n: list.data?.total ?? 0 })}</bdi>
            {pages > 1 && (
              <div className="flex items-center gap-2">
                <Button variant="outline" size="sm" disabled={page <= 1 || list.isFetching} onClick={() => setPage(page - 1)}>{t("السابق")}</Button>
                <bdi>{tf("صفحة {page} من {pages}", { page, pages })}</bdi>
                <Button variant="outline" size="sm" disabled={page >= pages || list.isFetching} onClick={() => setPage(page + 1)}>{t("التالي")}</Button>
              </div>
            )}
          </div>
        </div>
      )}

      <Modal open={!!shown} onClose={() => setShown(null)} title={shown?.description ?? ""}>
        {shown && (
          <div className="flex flex-col gap-4">
            <Money value={shown.amount} currency={cur} className="text-xl font-semibold" />
            <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-sm">
              {([[t("الحالة"), t(expenseStatus(shown).label)], [t("التاريخ"), fmtDate(shown.date)],
                 [t("منها ضريبة القيمة المضافة"), D(shown.tax_amount ?? 0).gt(0) && moneyIn(shown.tax_amount!, cur)],
                 [t("التصنيف"), shown.category_name], [t("الجهة"), shown.vendor_name], [t("الفرع"), shown.warehouse_name],
                 [t("بيتكرر"), shown.is_recurring && t(INTERVAL_LABEL[shown.recurring_interval ?? "monthly"])], [t("ملاحظات"), shown.notes]] as const)
                .filter(([, value]) => value).map(([name, value]) => (
                  <div key={name} className="contents"><dt className="text-muted">{name}</dt><dd><bdi lang={lang(value as string)}>{value}</bdi></dd></div>
                ))}
            </dl>
            <Owed text={owed(shown)} />
            {manage && <div className="flex flex-wrap gap-2 border-t border-line pt-4">{actions(shown, true)}</div>}
          </div>
        )}
      </Modal>

      <Modal open={!!approving} onClose={() => { closeApproval(); approve.reset(); }} title={tf("اعتماد صرف — {name}", { name: approving?.description ?? "" })}>
        <form className="flex flex-col gap-4" onSubmit={(ev) => { ev.preventDefault(); if (!approve.isPending && approveSource) approve.mutate(offersToday); }}>
          <div className="rounded-xl border border-line bg-elevated/40 p-3 text-xs">
            <span className="text-muted">{t("المبلغ:")} </span>
            <strong className="num text-sm font-bold">{moneyIn(approving?.amount ?? 0, cur)}</strong>
          </div>
          <Owed text={owed(approving, "ده حق {name} من تصحيح دفعة {customer}. اعتمده لما تسلّمهوله.")} />
          <div>
            <label htmlFor="approve-source" className="mb-1 block text-xs font-semibold text-muted">{t("يُصرف من *")}</label>
            <PaySourceSelect people id="approve-source" branch={approving?.warehouse_id} value={approveSource} onChange={setApproveSource} />
            {list.data?.within_balance && <p className="mt-1 text-[11px] text-muted">{t("مش هينفع تصرف أكتر من اللي في الخزنة.")}</p>}
          </div>
          {approve.isError ? <ErrorBox message={(approve.error as Error).message} /> : <AwayNote what="المصروف ده" branches={[approving?.warehouse_id]} />}
          <Button type="submit" className="w-full h-11 font-bold text-xs rounded-xl" disabled={approve.isPending || !approveSource}>
            {approve.isPending ? <Spinner /> : offersToday ? t("سجّله بتاريخ النهارده") : t("اعتماد وصرف المبلغ")}
          </Button>
        </form>
      </Modal>

      <Modal open={!!rejecting} onClose={() => setRejecting(null)} title={tf("رفض مصروف — {name}", { name: rejecting?.description ?? "" })}>
        <form className="flex flex-col gap-4" onSubmit={(ev) => { ev.preventDefault(); if (!reject.isPending) reject.mutate(); }}>
          <Owed text={owed(rejecting)} />
          <p className="text-xs text-muted leading-relaxed">
            {t("لا يخرج أي مبلغ. المصروف المرفوض مغلق: لا يُعتمد بعد ذلك، ويمكن حذفه أو تسجيله من جديد كمسودة.")}
          </p>
          <div>
            <label htmlFor="reject-note" className="mb-1 block text-xs font-semibold text-muted">{t("سبب الرفض")}</label>
            <Input id="reject-note" maxLength={2000} value={rejectNote} onChange={(ev) => setRejectNote(ev.target.value)} />
          </div>
          {reject.isError ? <ErrorBox message={(reject.error as Error).message} /> : <AwayNote what="المصروف ده" branches={[rejecting?.warehouse_id]} />}
          <Button type="submit" variant="danger" className="w-full h-11 font-bold text-xs rounded-xl" disabled={reject.isPending}>
            {reject.isPending ? <Spinner /> : t("تأكيد الرفض")}
          </Button>
        </form>
      </Modal>

      <Modal open={!!cancelling} onClose={() => { setCancelling(null); setCancelReason(""); cancel.reset(); }} title={tf("إلغاء مصروف — {name}", { name: cancelling?.description ?? "" })}>
        <form className="flex flex-col gap-4" onSubmit={(ev) => { ev.preventDefault(); if (!cancel.isPending) cancel.mutate(); }}>
          <Owed text={owed(cancelling, "ده حق {name} من تصحيح دفعة {customer}، فهيتسجّل تاني مصروف مسودة لحد ما ياخده.")} />
          <p className="text-xs text-muted leading-relaxed">
            {back} <strong className="num text-ink">{moneyIn(cancelling?.amount ?? 0, cur)}</strong> {toSource}
          </p>
          <div>
            <label htmlFor="cancel-reason" className="mb-1 block text-xs font-semibold text-muted">{t("سبب الإلغاء")}</label>
            <Input id="cancel-reason" maxLength={500} value={cancelReason} onChange={(ev) => setCancelReason(ev.target.value)} />
          </div>
          {cancel.isError ? <ErrorBox message={(cancel.error as Error).message} /> : <AwayNote what="المصروف ده" branches={[cancelling?.warehouse_id]} />}
          <Button type="submit" variant="danger" className="w-full h-11 font-bold text-xs rounded-xl" disabled={cancel.isPending}>
            {cancel.isPending ? <Spinner /> : t("تأكيد الإلغاء وإرجاع المبلغ")}
          </Button>
        </form>
      </Modal>

      <ConfirmDialog
        open={!!deleting}
        onClose={() => setDeleting(null)}
        onConfirm={() => deleting && !remove.isPending && remove.mutate(deleting)}
        title={deleting ? tf("حذف {name}", { name: deleting.description }) : ""}
        message={away("المصروف ده", deleting?.warehouse_id) ?? [owed(deleting), t("يُحذف المصروف نهائياً (لم يُصرف منه شيء). لا يمكن التراجع.")].filter(Boolean).join(" ")}
        confirmLabel={t("حذف")}
      />

      {editing && (
        <ExpenseFormModal
          editing={editing}
          onChange={(form) => setEditing({ ...editing, form })}
          onClose={() => setEditing(null)}
          onSubmit={() => !save.isPending && save.mutate(editing)}
          pending={save.isPending}
          error={save.isError ? (save.error as Error).message : null}
          owed={owed(editing.row, "ده حق {name} من تصحيح دفعة {customer}. مبلغه ما بيتغيّرش، والخزنة بتختارها وإنت بتعتمده.")}
          vatRegistered={!!vat.data?.vat_registered}
          categories={(cats.data ?? []).filter((c) => c.type !== "income")}
          vendors={vendors.data ?? []}
          currency={cur}
        />
      )}
    </div>
  );
}

function Owed({ text }: { text: string | null }) {
  return text ? <p className="rounded-xl border border-warning/40 bg-warning/10 p-3 text-xs leading-relaxed">{text}</p> : null;
}

function ExpenseFormModal({ editing, onChange, onClose, onSubmit, pending, error, owed, vatRegistered, categories, vendors, currency }: {
  editing: { row: Expense | null; form: ExpenseForm };
  onChange: (f: ExpenseForm) => void;
  onClose: () => void;
  onSubmit: () => void;
  pending: boolean;
  error: string | null;
  owed: string | null;
  vatRegistered: boolean;
  categories: Named[];
  vendors: Named[];
  currency: string;
}) {
  const { t, tf, lang } = useErpText();
  const { row, form } = editing;
  const notesOnly = !!row && expenseActions(row).edit === "notes";
  const set = (patch: Partial<ExpenseForm>) => onChange({ ...form, ...patch });
  // Who works in some branches records what those spend; the company's own expense is the general manager's.
  const { company, mine } = useOwnBranches(), only = !company && !row && mine.length === 1 ? mine[0].id : "";
  useEffect(() => { if (only && !form.warehouse_id) onChange({ ...form, warehouse_id: only }); }, [only, form, onChange]);
  const needs = notesOnly ? [] : [!form.description.trim() && "البيان", !readAmount(form.amount, 2)?.gt(0) && "المبلغ", !company && !form.warehouse_id && "الفرع",
    vatRegistered && !!form.tax_amount.trim() && !readAmount(form.tax_amount, 2) && "الضريبة"].filter(Boolean) as string[];
  const valid = !needs.length;
  return (
    <Modal open onClose={onClose} title={row ? tf("تعديل مصروف — {name}", { name: row.description }) : t("تسجيل مصروف جديد")} wide>
      <form className="flex flex-col gap-4" onSubmit={(e) => { e.preventDefault(); if (valid) onSubmit(); }}>
        <AwayNote what="المصروف ده" branches={[row?.warehouse_id]} />
        <Owed text={owed} />
        {notesOnly && !owed && (
          <p className="rounded-xl border border-warning/40 bg-warning/10 p-3 text-xs">
            {tf("{status}: لا يتغير المبلغ ولا المصدر بعد القرار. يمكن تعديل الملاحظات وإيقاف التكرار أو تحديد نهايته.", { status: t(expenseStatus(row!).label) })}
          </p>
        )}
        {!notesOnly && (
          <>
            <div>
              <label htmlFor="ex-desc" className="mb-1 block text-xs font-semibold text-muted">{t("البيان *")}</label>
              <Input id="ex-desc" autoFocus maxLength={1000} value={form.description} onChange={(e) => set({ description: e.target.value })}
                     placeholder={t("مثال: فاتورة كهرباء المقر الرئيسي")} />
            </div>
            <div className="grid gap-3 sm:grid-cols-3">
              <div>
                <label htmlFor="ex-amount" className="mb-1 block text-xs font-semibold text-muted">{tf("المبلغ ({currency}) *", { currency })}</label>
                <AmountInput id="ex-amount" className="font-bold" positive value={form.amount} onChange={(amount) => set({ amount })} />
              </div>
              {vatRegistered && (
                <div>
                  <label htmlFor="ex-tax" className="mb-1 block text-xs font-semibold text-muted">{t("منها ضريبة القيمة المضافة")}</label>
                  <AmountInput id="ex-tax" value={form.tax_amount} onChange={(tax_amount) => set({ tax_amount })} />
                </div>
              )}
              <div>
                <label htmlFor="ex-date" className="mb-1 block text-xs font-semibold text-muted">{t("التاريخ")}</label>
                <Input id="ex-date" type="date" className="num" value={form.date} onChange={(e) => set({ date: e.target.value })} />
              </div>
            </div>
            <div className="grid gap-3 sm:grid-cols-3">
              <div>
                <label htmlFor="ex-cat" className="mb-1 block text-xs font-semibold text-muted">{t("التصنيف")}</label>
                <Select id="ex-cat" value={form.category_id} onChange={(e) => set({ category_id: e.target.value })}>
                  <option value="">{t("— بدون تصنيف —")}</option>
                  {categories.map((c) => <option key={c.id} value={c.id} lang={lang(c.name)}>{c.name}</option>)}
                </Select>
              </div>
              <div>
                <label htmlFor="ex-vendor" className="mb-1 block text-xs font-semibold text-muted">{t("الجهة المستفيدة")}</label>
                <Select id="ex-vendor" value={form.vendor_id} onChange={(e) => set({ vendor_id: e.target.value })}>
                  <option value="">{t("— جهة عامة —")}</option>
                  {vendors.map((v) => <option key={v.id} value={v.id} lang={lang(v.name)}>{v.name}</option>)}
                </Select>
              </div>
              <div>
                <label htmlFor="ex-branch" className="mb-1 block text-xs font-semibold text-muted">{t("الفرع")}</label>
                <Select id="ex-branch" value={form.warehouse_id} onChange={(e) => set({ warehouse_id: e.target.value })}>
                  <option value="">{t(company ? "— مصروف عام للشركة —" : "— اختار الفرع —")}</option>
                  {mine.map((b) => <option key={b.id} value={b.id} lang={lang(b.name)}>{b.name}</option>)}
                </Select>
                {form.warehouse_id !== (row?.warehouse_id ?? "") && <div className="mt-1"><AwayNote branches={[form.warehouse_id]} /></div>}
              </div>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label htmlFor="ex-method" className="mb-1 block text-xs font-semibold text-muted">{t("طريقة الدفع")}</label>
                <Select id="ex-method" value={form.payment_method} onChange={(e) => set({ payment_method: e.target.value })}>
                  <option value="cash">{t("كاش")}</option>
                  <option value="bank">{t("تحويل بنكي")}</option>
                  <option value="cheque">{t("شيك")}</option>
                  <option value="card">{t("كارت")}</option>
                  <option value="wallet">{t("محفظة إلكترونية")}</option>
                </Select>
              </div>
              <div>
                <label htmlFor="ex-source" className="mb-1 block text-xs font-semibold text-muted">{t("يُصرف من")}</label>
                <PaySourceSelect people id="ex-source" branch={form.warehouse_id} value={form.source} onChange={(v) => set({ source: v })} emptyLabel={t("— يُحدد عند الاعتماد —")} />
              </div>
            </div>
          </>
        )}
        <div>
          <label htmlFor="ex-notes" className="mb-1 block text-xs font-semibold text-muted">{t("ملاحظات")}</label>
          <Input id="ex-notes" maxLength={2000} value={form.notes} onChange={(e) => set({ notes: e.target.value })} />
        </div>
        <fieldset hidden={!!owed} className="rounded-xl border border-line p-3">
          <label className="flex items-center gap-2 text-xs font-semibold">
            <input type="checkbox" checked={form.is_recurring} onChange={(e) => set({ is_recurring: e.target.checked })} />
            {t("مصروف دوري (تُنشأ مسودته التالية تلقائياً كل فترة)")}
          </label>
          {form.is_recurring && (
            <div className="mt-3 grid gap-3 sm:grid-cols-2">
              <div>
                <label htmlFor="ex-interval" className="mb-1 block text-xs font-medium text-muted">{t("يتكرر")}</label>
                <Select id="ex-interval" value={form.recurring_interval} onChange={(e) => set({ recurring_interval: e.target.value as RecurringInterval })}>
                  {(Object.keys(INTERVAL_LABEL) as RecurringInterval[]).map((k) => <option key={k} value={k}>{t(INTERVAL_LABEL[k])}</option>)}
                </Select>
              </div>
              <div>
                <label htmlFor="ex-end" className="mb-1 block text-xs font-medium text-muted">{t("حتى تاريخ (اختياري)")}</label>
                <Input id="ex-end" type="date" className="num" value={form.recurring_end_date} onChange={(e) => set({ recurring_end_date: e.target.value })} />
              </div>
            </div>
          )}
        </fieldset>
        {error && <ErrorBox message={error} />}
        <StillNeeded items={needs} />
        <Button type="submit" className="w-full h-11 font-bold text-xs rounded-xl" disabled={pending || !valid}>
          {pending ? <Spinner /> : row ? t("حفظ التعديل") : t("حفظ المصروف")}
        </Button>
      </form>
    </Modal>
  );
}
