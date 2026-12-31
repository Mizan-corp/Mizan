/**
 * PAGE CONTRACT
 * Page: الورديات (/shifts)
 * User: كاشير يدير درجه في الفرع، ومشرف يراجع الورديات
 * Outcome: فتح وردية، تسجيل حركات الدرج، توريد الإيرادات، تسليم العهدة، إغلاق الوردية بعد مراجعة الملخص
 * Primary information: حالة الوردية، النقدية المتوقعة في الدرج، حركات الدرج، سجل الورديات
 * Permissions: الشاشة لـ shifts، ولـ shifts:own فتح ورديته وإغلاقها فقط؛ إلغاء حركة الدرج لمن يعتمد في الكاشير (supervise، أو مدير يملك shifts)؛
 *   اعتماد الإغلاق والتوريد بكلمة سر مدير؛ ملخص وردية زميل وإغلاقها للمشرف وحده.
 * Required states: loading, error (retry), no open shift (open form), open shift, empty history
 */
import { useEffect, useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useLocation, useNavigate } from "react-router-dom";
import { ArrowLeftRight, Banknote, Clock, CloudOff, LockKeyhole, Printer, ShoppingCart, Undo2, Unlock } from "lucide-react";
import { Button as KitButton } from "@/components/kit/button";
import { Skeleton } from "@/components/kit/skeleton";
import { api } from "@/lib/api";
import { D, dateTime, money, moneyEGP, signedMoney } from "@/lib/format";
import { useAuth } from "@/stores/auth";
import { Badge, Button, Card, ConfirmDialog, Empty, ErrorBox, Input, Select, Spinner, useToast } from "@/components/ui";
import { printDocument } from "@app/lib/documents";
import { type Account, ofBranch } from "@app/components/accounts";
import { useBranch } from "@app/components/AppShell";
import { useAccess } from "@app/lib/access";
import { useConnection } from "@app/lib/connection";
import { useErpText } from "@app/lib/erpStrings";
import { sendWaiting, useSaleQueue } from "@app/lib/saleSync";
import { unbroken } from "@app/lib/unbroken";
import { useModulesStore } from "@app/stores/modules";
import { useSelling } from "@app/lib/selling";
import { TenantLink } from "@app/lib/tenant";
import { useWriteOnce } from "@app/lib/writeOnce";
import { NoBranch } from "../components/NoBranch";
import { OpeningCashSource } from "../components/OpeningCashSource";
import { RED_WHEN_WRONG, Under, wrong } from "../components/Under";
import { useIssues } from "../hooks/useIssues";
import { useOpeningCash } from "../hooks/useOpeningCash";
import { canApprove, canCancelTx, MANUAL_TYPES, TX_LABEL, txIn, txLabel } from "../lib";
import { moneyIssue, readAs } from "../money";
import "../shiftStrings";
import { ShiftBadge } from "../components/ShiftCount";
import {
  CloseShiftModal, HandoverModal, RevenueDeliveryModal, type Shift, ShiftSummaryModal, type ShiftSummary, SummaryView,
} from "../components/ShiftDialogs";

interface Tx {
  id: string; type: string; amount: string; note: string | null; created_at: string; ref_id: string | null;
  category_id: string | null; payment_method: string | null; wallet_id: string | null; cancelled_at: string | null;
  held_payment_id: string | null;
}
interface Category { id: string; name: string; type: string; is_active?: boolean }

const HISTORY_PAGE = 20;
/** Money in that is income under no category the shop made: the server names one. */
const INCOME = "income";

export default function ShiftsPage() {
  const qc = useQueryClient();
  const { toast } = useToast();
  const can = useAuth((s) => s.can);
  const user = useAuth((s) => s.user);
  // Without `shifts` (only `shifts:own`): he opens and closes his own shift, and moves nothing in or out by hand.
  const runsDrawer = can("shifts");
  const approver = canApprove(!!user?.is_manager, can);
  const { t, tf } = useErpText();
  const reachable = useConnection((s) => s.reachable);
  // The trial or the plan ended: an open shift is still closed. One opens only for sales this device has to send.
  // So it is while the shop has the till off (components/TillOff.tsx).
  const tillOff = !useModulesStore((s) => s.hasModule("pos"));
  const ended = !!useAccess()?.ended || tillOff;
  const saved = useSaleQueue().mine.length > 0;
  const canOpen = saved || !ended;
  const supervisor = !!user?.is_manager || can("supervise");
  const { branchId, noBranch, branchError, reloadBranches, warehouses } = useBranch();
  const [tx, setTx] = useState({ type: "expense", amount: "", note: "", method: "cash", wallet_id: "", category_id: "" });
  const [cancelling, setCancelling] = useState<Tx | null>(null);
  const [closing, setClosing] = useState(false);
  const [delivering, setDelivering] = useState(false);
  const [handing, setHanding] = useState(false);
  // A colleague's open shift that a manager closes: from the table, or straight from stopping their access.
  const here = useLocation();
  const nav = useNavigate();
  const { closeShift: asked, viewShift } = (here.state ?? {}) as { closeShift?: Shift; viewShift?: Shift };
  // A past shift: from the log, or straight from what says its drawer wasn't counted (UncountedDrawers).
  const [viewing, setViewing] = useState<Shift | null>(viewShift ?? null);
  const [colleague, setColleague] = useState<Shift | null>(supervisor && asked ? asked : null);
  useEffect(() => { if (asked || viewShift) nav(here.pathname, { replace: true, state: null }); }, [asked, viewShift, here.pathname, nav]); // once, not on a reload
  const theirs = useQuery({
    queryKey: ["shift-summary", colleague?.id],
    queryFn: () => api.get<ShiftSummary>(`/shifts/${colleague!.id}/summary`),
    enabled: !!colleague,
  });
  const [historyPage, setHistoryPage] = useState(0);

  const wid = branchId ?? "";
  const sellAt = useSelling(branchId)?.to ?? "/pos";
  // The branch is chosen in the top bar; another branch starts from its newest shifts.
  useEffect(() => setHistoryPage(0), [wid]);

  const current = useQuery({
    queryKey: ["shift", "current", wid],
    queryFn: () => api.get<Shift | null>("/shifts/current", { warehouse_id: wid }),
    enabled: !!wid,
    retry: false,
  });
  const shift = current.data ?? null;
  const { amount: openAmount, setAmount: setOpenAmount, left: leftInDrawer } = useOpeningCash("open-amount", canOpen && current.isSuccess && !shift ? wid : null);
  const summary = useQuery({
    queryKey: ["shift-summary", shift?.id],
    queryFn: () => api.get<ShiftSummary>(`/shifts/${shift!.id}/summary`),
    enabled: !!shift,
  });
  const txs = useQuery({
    queryKey: ["shift-txs", shift?.id],
    queryFn: () => api.get<Tx[]>(`/shifts/${shift!.id}/transactions`),
    enabled: !!shift,
  });
  const categories = useQuery({
    queryKey: ["financial-categories"],
    queryFn: () => api.get<Category[]>("/financial-categories"),
    enabled: !!shift && runsDrawer,
    retry: false,
  });
  const wallets = useQuery({ queryKey: ["wallets"], queryFn: () => api.get<Account[]>("/wallets"), enabled: !!shift && runsDrawer });
  const history = useQuery({
    queryKey: ["shifts", wid, historyPage],
    queryFn: () => api.get<Shift[]>("/shifts", { warehouse_id: wid, limit: HISTORY_PAGE, offset: historyPage * HISTORY_PAGE }),
    enabled: !!wid,
    placeholderData: keepPreviousData,
  });

  const refresh = () => {
    for (const key of ["shift", "shifts", "shift-txs", "shift-summary", "financial-categories"]) qc.invalidateQueries({ queryKey: [key] });
  };
  const openShift = useMutation({
    mutationFn: () => api.post("/shifts/open", {
      warehouse_id: wid, initial_amount: readAs(openAmount) || "0", ...(tillOff && saved && { for_saved_sales: true }),
    }),
    onSuccess: () => {
      toast("success", t("فُتحت الوردية")); refresh();
      void sendWaiting(); // sales that were waiting for an open shift
    },
  });
  const addTx = useWriteOnce({
    mutationFn: (_: void, once) =>
      once.post(`/shifts/${shift!.id}/transactions`, {
        type: tx.type,
        amount: readAs(tx.amount),
        note: tx.note.trim() || null,
        payment_method: tx.method,
        wallet_id: tx.method === "wallet" ? tx.wallet_id || null : null,
        category_id: tx.type !== "withdrawal" && tx.category_id && tx.category_id !== INCOME ? tx.category_id : null,
        ...(tx.type === "deposit" && tx.category_id === INCOME && { income: true }),
      }),
    onSuccess: () => {
      toast("success", t("سُجِّلت الحركة"));
      movement.reset();
      setTx((v) => ({ ...v, amount: "", note: "", category_id: v.type === "deposit" ? "" : v.category_id }));
      refresh();
    },
  });
  const opening = useIssues({ amount: moneyIssue(openAmount) });
  const movement = useIssues({
    amount: moneyIssue(tx.amount, "اكتب مبلغ أكبر من صفر", true),
    wallet: tx.method === "wallet" && !tx.wallet_id ? { text: "اختار المحفظة" } : null,
  }, shift?.id);
  const cancelTx = useMutation({
    mutationFn: (id: string) => api.del(`/shifts/transactions/${id}`),
    onSuccess: () => { toast("success", t("أُلغيت الحركة")); setCancelling(null); refresh(); },
  });

  const expenseCats = (categories.data ?? []).filter((c) => c.type === "expense" && c.is_active !== false);
  const incomeCats = (categories.data ?? []).filter((c) => c.type === "income" && c.is_active !== false);
  const catName = (id: string | null) => {
    const name = id ? categories.data?.find((c) => c.id === id)?.name : undefined;
    return name && t(name);
  };
  const expected = summary.data?.expected_balance;

  if (noBranch) return <NoBranch title="الورديات" />;
  // The drawer's figures are the server's: opened with no connection, "no open shift" would be wrong. A
  // page already open keeps what it shows, and what is being typed in its dialogs.
  if (!reachable && !summary.data) {
    return (
      <div className="flex flex-col gap-6">
        <h1 className="text-2xl font-semibold tracking-tight">{t("الورديات")}</h1>
        <Empty
          icon={<CloudOff className="size-10" strokeWidth={1.25} />}
          text={t("حركات الدرج وإغلاق الوردية تحتاج إلى اتصال")}
          hint={sellAt === "/pos" ? t("البيع مستمر من نقطة البيع، والفواتير تُحفظ على هذا الجهاز.") : undefined}
          action={sellAt === "/pos" ? <KitButton nativeButton={false} render={<TenantLink to="/pos" />} className="h-11">{t("نقطة البيع")}</KitButton> : undefined}
        />
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">{t("الورديات")}</h1>
          <p className="text-sm text-muted-foreground">{t(runsDrawer ? "درج الكاشير في الفرع: حركاته، توريده، تسليمه وإغلاقه" : "درجك في الفرع: حركاته وإغلاقه")}</p>
        </div>
        {branchError && <ErrorBox message={branchError.message} onRetry={() => reloadBranches()} />}
      </div>

      {current.isLoading || (!wid && !branchError) ? (
        <div className="flex flex-col gap-2" aria-busy="true" aria-label={t("جارٍ التحميل")}>
          <Skeleton className="h-10 w-full" />
          {Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-12 w-full" />)}
        </div>
      ) : current.isError ? (
        <ErrorBox message={(current.error as Error).message} onRetry={() => current.refetch()} />
      ) : !shift ? (
        <Card className="space-y-4 p-4 sm:p-5">
          <p className="flex items-center gap-2 font-bold"><Unlock size={18} /> {t("لا توجد وردية مفتوحة لك في هذا الفرع")}</p>
          {canOpen && <form
            ref={opening.form} noValidate
            onSubmit={(e) => { e.preventDefault(); if (!openShift.isPending && wid && opening.ready()) openShift.mutate(); }}
            className={`flex flex-col gap-3 sm:max-w-sm ${RED_WHEN_WRONG}`}
          >
            <div>
              <label htmlFor="open-amount" className="mb-1 block text-sm font-medium">{t("العهدة الافتتاحية (ج.م)")}</label>
              <Input {...wrong("open-amount", opening.said("amount"))} autoFocus onFocus={(e) => e.currentTarget.select()} className="num h-11 font-bold" inputMode="decimal" value={openAmount}
                     aria-describedby={opening.said("amount") ? "open-amount-wrong" : "open-amount-hint"} onChange={(e) => setOpenAmount(e.target.value)} />
              <Under of="open-amount" text={opening.said("amount")} />
              <div id="open-amount-hint">
                {leftInDrawer ? <OpeningCashSource left={leftInDrawer} />
                  : <p className="mt-1 text-xs text-muted-foreground">{t("النقدية الموجودة في الدرج الآن. اتركها 0 إن كان الدرج فارغًا.")}</p>}
              </div>
            </div>
            <Button type="submit" className="h-11 font-bold" disabled={openShift.isPending || !wid}>
              {openShift.isPending ? <Spinner /> : t("فتح الوردية")}
            </Button>
          </form>}
          {openShift.isError && <ErrorBox message={(openShift.error as Error).message} />}
        </Card>
      ) : (
        <Card className="space-y-5 p-4 sm:p-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <p className="flex items-center gap-2 font-bold text-success-ink"><Clock size={18} /> {t("وردية مفتوحة")}</p>
              <p className="text-xs text-muted-foreground">{tf("منذ {when}", { when: dateTime(shift.started_at) })}{shift.cashier_name ? ` · ${shift.cashier_name}` : ""}</p>
            </div>
            {can("pos") && !ended && (
              <KitButton nativeButton={false} render={<TenantLink to={sellAt} />} className="h-11 font-bold max-sm:w-full">
                <ShoppingCart className="size-4" /> {t("ابدأ البيع")}
              </KitButton>
            )}
          </div>
          <div className="grid grid-cols-2 gap-2 sm:flex sm:flex-wrap">
            <Button variant="outline" className="max-sm:h-11" onClick={() => printDocument(`/print/shift/${shift.id}`)}>
              <Printer size={16} /> {t("تقرير الوردية")}
            </Button>
            {!ended && runsDrawer && <Button variant="outline" className="max-sm:h-11" onClick={() => setDelivering(true)} disabled={!summary.data || D(expected ?? 0).lte(0)}>
              <Banknote size={16} /> {t("توريد إلى خزنة")}
            </Button>}
            {!ended && runsDrawer && <Button variant="outline" className="max-sm:h-11" onClick={() => setHanding(true)} disabled={!summary.data}>
              <ArrowLeftRight size={16} /> {t("تسليم العهدة")}
            </Button>}
            <Button variant="outline" className="border-destructive/40 text-destructive-ink max-sm:h-11" onClick={() => setClosing(true)}>
              <LockKeyhole size={16} /> {t("إغلاق الوردية")}
            </Button>
          </div>

          {summary.isLoading ? (
            <Skeleton className="h-28 w-full" />
          ) : summary.isError ? (
            <ErrorBox message={(summary.error as Error).message} onRetry={() => summary.refetch()} />
          ) : summary.data && <SummaryView s={summary.data} />}

          {!ended && runsDrawer && <div className="rounded-xl border border-line p-3">
            <p className="mb-2 text-sm font-bold">{t("حركة درج جديدة")}</p>
            <form
              ref={movement.form} noValidate
              onSubmit={(e) => { e.preventDefault(); if (!addTx.isPending && movement.ready()) addTx.mutate(); }}
              className={`grid grid-cols-2 items-start gap-3 max-sm:[&_input]:h-11 max-sm:[&_select]:h-11 lg:flex ${RED_WHEN_WRONG}`}
            >
              <div>
                <label htmlFor="tx-type" className="mb-1 block text-xs text-muted-foreground">{t("النوع")}</label>
                <Select id="tx-type" value={tx.type} onChange={(e) => setTx({ ...tx, type: e.target.value, category_id: "" })}>
                  {MANUAL_TYPES.map((type) => <option key={type} value={type}>{t(TX_LABEL[type])}</option>)}
                </Select>
              </div>
              <div>
                <label htmlFor="tx-amount" className="mb-1 block text-xs text-muted-foreground">{t("المبلغ")}</label>
                <Input {...wrong("tx-amount", movement.said("amount"))} className="num font-bold lg:w-32" inputMode="decimal" value={tx.amount}
                       onChange={(e) => setTx({ ...tx, amount: e.target.value })} />
                <Under of="tx-amount" text={movement.said("amount")} className="lg:max-w-52" />
              </div>
              <div>
                <label htmlFor="tx-method" className="mb-1 block text-xs text-muted-foreground">{t(tx.type === "deposit" ? "إلى" : "من")}</label>
                <Select id="tx-method" value={tx.method} onChange={(e) => setTx({ ...tx, method: e.target.value })}>
                  <option value="cash">{t("الدرج (نقدي)")}</option>
                  <option value="wallet">{t("محفظة")}</option>
                </Select>
              </div>
              {tx.method === "wallet" && (
                <div>
                  <label htmlFor="tx-wallet" className="mb-1 block text-xs text-muted-foreground">{t("المحفظة")}</label>
                  <Select {...wrong("tx-wallet", movement.said("wallet"))} value={tx.wallet_id} onChange={(e) => setTx({ ...tx, wallet_id: e.target.value })}>
                    <option value="">{t("— اختر —")}</option>
                    {ofBranch(wallets.data, shift?.warehouse_id).map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
                  </Select>
                  <Under of="tx-wallet" text={movement.said("wallet")} />
                </div>
              )}
              {tx.type === "expense" && !categories.isError && (
                <div>
                  <label htmlFor="tx-cat" className="mb-1 block text-xs text-muted-foreground">{t("بند المصروف")}</label>
                  <Select id="tx-cat" value={tx.category_id} onChange={(e) => setTx({ ...tx, category_id: e.target.value })}
                          disabled={categories.isLoading}>
                    <option value="">{t("بدون بند")}</option>
                    {expenseCats.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                  </Select>
                </div>
              )}
              {tx.type === "deposit" && (
                <div className="col-span-2">
                  <label htmlFor="tx-source" className="mb-1 block text-xs text-muted-foreground">{t("الفلوس دي")}</label>
                  <Select id="tx-source" value={tx.category_id} onChange={(e) => setTx({ ...tx, category_id: e.target.value })}>
                    <option value="">{t("فلوس المحل: فكة، أو من المالك")}</option>
                    {incomeCats.map((c) => <option key={c.id} value={c.id}>{t(c.name)}</option>)}
                    {!incomeCats.some((c) => c.name === "إيرادات أخرى") && <option value={INCOME}>{t("إيراد من غير البيع")}</option>}
                  </Select>
                </div>
              )}
              <div className="col-span-2 lg:flex-1">
                <label htmlFor="tx-note" className="mb-1 block text-xs text-muted-foreground">{t("البيان")}</label>
                <Input id="tx-note" maxLength={1000} value={tx.note} onChange={(e) => setTx({ ...tx, note: e.target.value })} />
              </div>
              <Button type="submit" variant="outline" className="col-span-2 max-sm:h-11 lg:mt-5" disabled={addTx.isPending}>
                {addTx.isPending ? <Spinner /> : t("إضافة")}
              </Button>
            </form>
            {tx.type === "withdrawal" && (
              <p className="mt-2 text-xs text-muted-foreground">{t("السحب مش بيقلّل الربح. لو الفلوس دي اتصرفت على المحل، اختار «مصروف».")}</p>
            )}
            {addTx.isError && <p className="mt-2 text-sm text-destructive-ink">{(addTx.error as Error).message}</p>}
          </div>}

          <div>
            <p className="mb-2 text-sm font-bold">{t("حركات الدرج")}</p>
            {txs.isLoading ? (
              <Skeleton className="h-20 w-full" />
            ) : txs.isError ? (
              <ErrorBox message={(txs.error as Error).message} onRetry={() => txs.refetch()} />
            ) : !txs.data?.length ? (
              <Empty text={t("لا توجد حركات بعد")} hint={t("تظهر هنا المبيعات النقدية والمرتجعات والإيداعات والمصروفات والسحوبات.")} />
            ) : (
              <div className="overflow-x-auto rounded-xl border border-line">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-line bg-muted/40 text-xs text-muted-foreground">
                      <th className="hidden p-2 text-start sm:table-cell">{t("الوقت")}</th>
                      <th className="p-2 text-start">{t("نوع الحركة")}</th>
                      <th className="hidden p-2 text-start sm:table-cell">{t("البيان")}</th>
                      <th className="p-2 text-end">{t("المبلغ")}</th>
                      <th className="p-2" />
                    </tr>
                  </thead>
                  <tbody>
                    {txs.data.map((row) => {
                      const cancelled = !!row.cancelled_at;
                      return (
                        <tr key={row.id} className={`border-b border-line/60 last:border-0 ${cancelled ? "opacity-60" : ""}`}>
                          <td className="num hidden p-2 text-xs text-muted-foreground sm:table-cell">{dateTime(row.created_at)}</td>
                          <td className="p-2">
                            <span className="flex flex-wrap items-center gap-1">
                              <Badge tone={txIn(row.type) ? "success" : "warning"}>{t(txLabel(row))}</Badge>
                              {row.payment_method === "wallet" && <Badge tone="muted">{t("محفظة")}</Badge>}
                              {cancelled && <Badge tone="muted">{t("ملغاة")}</Badge>}
                            </span>
                            <span className="mt-1 block text-xs text-muted-foreground sm:hidden">
                              <bdi>{unbroken([catName(row.category_id), row.note].filter(Boolean).join(" · "))}</bdi>
                              <span className="block"><span className="num">{dateTime(row.created_at)}</span></span>
                            </span>
                          </td>
                          <td className="hidden p-2 text-xs text-muted-foreground sm:table-cell">
                            <bdi>{unbroken([catName(row.category_id), row.note].filter(Boolean).join(" · ") || "—")}</bdi>
                          </td>
                          <td className={`num whitespace-nowrap p-2 text-end font-bold ${cancelled ? "line-through" : ""}`}>
                            {signedMoney(txIn(row.type) ? "+" : "−", row.amount)}
                          </td>
                          <td className="p-2 text-end">
                            {!ended && canCancelTx(row, shift.status === "open", approver) && (
                              <Button variant="ghost" size="sm" className="max-sm:size-11" aria-label={`${t("إلغاء الحركة")} ${money(row.amount)}`} onClick={() => setCancelling(row)}>
                                <Undo2 className="size-4 text-destructive" />
                              </Button>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </Card>
      )}

      <Card className="p-4 sm:p-5">
        <h2 className="mb-3 font-bold">{t("سجل الورديات")}</h2>
        {history.isLoading ? (
          <div className="flex flex-col gap-2" aria-busy="true" aria-label={t("جارٍ التحميل")}>
            {Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-11 w-full" />)}
          </div>
        ) : history.isError ? (
          <ErrorBox message={(history.error as Error).message} onRetry={() => history.refetch()} />
        ) : !history.data?.length ? (
          <Empty text={historyPage ? t("لا توجد ورديات أخرى") : t("لا توجد ورديات بعد في هذا الفرع")} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-line text-xs text-muted-foreground">
                  <th className="p-2 text-start">{t("الكاشير")}</th>
                  <th className="hidden p-2 text-start md:table-cell">{t("الافتتاح")}</th>
                  <th className="hidden p-2 text-start md:table-cell">{t("الإغلاق")}</th>
                  <th className="hidden p-2 text-end md:table-cell">{t("العهدة")}</th>
                  <th className="hidden p-2 text-end md:table-cell">{t("المتوقع")}</th>
                  <th className="hidden p-2 text-end md:table-cell">{t("المعدود")}</th>
                  <th className="p-2 text-end">{t("الفرق")}</th>
                  <th className="p-2 text-start">{t("الحالة")}</th>
                </tr>
              </thead>
              <tbody>
                {history.data.map((s) => {
                  const mine = s.cashier_id === user?.id;
                  const open = mine || supervisor;
                  const diff = s.difference != null ? Number(s.difference) : null;
                  return (
                    <tr key={s.id} className={`border-b border-line/60 last:border-0 ${open ? "cursor-pointer hover:bg-muted/40" : ""}`}
                        onClick={() => open && setViewing(s)}>
                      <td className="p-2">
                        {open
                          ? <button type="button" className="min-h-9 text-start font-medium hover:underline">{s.cashier_name ?? "—"}</button>
                          : s.cashier_name ?? "—"}
                        <span className="block text-xs text-muted-foreground md:hidden"><span className="num">{dateTime(s.started_at)}</span></span>
                      </td>
                      <td className="num hidden p-2 text-xs text-muted-foreground md:table-cell">{dateTime(s.started_at)}</td>
                      <td className="num hidden p-2 text-xs text-muted-foreground md:table-cell">{s.closed_at ? dateTime(s.closed_at) : "—"}</td>
                      <td className="num hidden p-2 text-end md:table-cell">{money(s.initial_amount)}</td>
                      <td className="num hidden p-2 text-end md:table-cell">{s.expected_balance != null ? money(s.expected_balance) : "—"}</td>
                      <td className="num hidden p-2 text-end md:table-cell">{s.closing_balance != null ? money(s.closing_balance) : "—"}</td>
                      <td className={`num p-2 text-end ${diff && diff < 0 ? "text-destructive-ink" : diff ? "text-warning-ink" : ""}`}>
                        {diff == null ? "—" : diff === 0 ? t("مطابق") : `${diff < 0 ? t("عجز") : t("زيادة")} ${money(Math.abs(diff))}`}
                      </td>
                      <td className="p-2">
                        <ShiftBadge shift={s} />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        {(historyPage > 0 || (history.data?.length ?? 0) === HISTORY_PAGE) && (
          <div className="mt-3 flex items-center justify-center gap-3 text-sm">
            <Button variant="outline" disabled={historyPage === 0} onClick={() => setHistoryPage((p) => p - 1)}>{t("الأحدث")}</Button>
            <span className="num text-muted-foreground">{tf("صفحة {n}", { n: historyPage + 1 })}</span>
            <Button variant="outline" disabled={(history.data?.length ?? 0) < HISTORY_PAGE} onClick={() => setHistoryPage((p) => p + 1)}>{t("الأقدم")}</Button>
          </div>
        )}
      </Card>

      <ConfirmDialog
        open={!!cancelling}
        onClose={() => { setCancelling(null); cancelTx.reset(); }}
        onConfirm={() => cancelling && !cancelTx.isPending && cancelTx.mutate(cancelling.id)}
        title={cancelling ? tf("إلغاء حركة {type} {amount}", { type: t(TX_LABEL[cancelling.type] ?? ""), amount: moneyEGP(cancelling.amount) }) : ""}
        message={t("تبقى الحركة في السجل مُعلَّمة ملغاة ولا تدخل في رصيد الدرج؛ تُعكس حركة المحفظة إن وُجدت، ويعود دين العميل إن كانت تحصيلاً.")}
        confirmLabel={t("إلغاء الحركة")}
        backLabel={t("رجوع")}
        error={cancelTx.isError ? (cancelTx.error as Error).message : undefined}
      />
      <CloseShiftModal shift={closing ? shift : null} summary={summary.data} onClose={() => setClosing(false)} />
      <RevenueDeliveryModal shift={delivering ? shift : null} expected={expected} onClose={() => setDelivering(false)} />
      <HandoverModal shift={handing ? shift : null} expected={expected} awaySince={summary.data?.till_away_since} stopped={summary.data?.cashier_stopped} onClose={() => setHanding(false)} />
      <CloseShiftModal shift={colleague} summary={theirs.data} managerId={user?.id} onClose={() => setColleague(null)} />
      <ShiftSummaryModal shift={viewing} onClose={() => setViewing(null)}
        branch={viewing && viewing.warehouse_id !== branchId ? warehouses?.find((w) => w.id === viewing.warehouse_id)?.name : undefined}
        onCloseShift={viewing?.status === "open" && viewing.cashier_id !== user?.id && supervisor
          ? () => { setColleague(viewing); setViewing(null); } : undefined} />
    </div>
  );
}
