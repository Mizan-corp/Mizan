// The opening entry wizard (ADR-014 D10): pick the start date, review the lines built from today's
// balances (and the products skipped for having no cost), then post it (accounting:settings).
import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, TriangleAlert } from "lucide-react";
import { api } from "@/lib/api";
import { date as fmtDate, qty } from "@/lib/format";
import { ListRow, ListRows, ListSummary, ResponsiveList } from "@/components/app/list";
import { Badge, Button, ConfirmDialog, Empty, ErrorBox, Input, Spinner } from "@/components/ui";
import { useErpText } from "@app/lib/erpStrings";
import { useTenantNav } from "@app/lib/tenant";
import type { EntryRef, OpeningPreview } from "../api";
import { todayCairo } from "../lib";
import { NotCounted, TakenOutOfDrawers } from "../components/OpeningNotes";
import { AccountingHeader, ExportButtons, Money, SkeletonRows, useAccountingState } from "../components/shared";

const SECTION: Record<string, string> = {
  customers: "العملاء", customer_deposits: "فلوس مدفوعة قبل الفاتورة", goods_unpriced: "بضاعة سعرها لسه مش معروف", suppliers: "الموردون", employees: "سلف الموظفين", salaries: "مرتبات لسه ماتصرفتش", safes: "الخزائن والبنوك", wallets: "المحافظ", drawers: "أدراج الكاشير",
  inventory: "المخزون", equity: "رصيد أول المدة",
};

const STEPS = ["تاريخ البداية", "مراجعة السطور", "الترحيل"];

export default function OpeningPage() {
  const { t, tf, named, lang } = useErpText();
  const qc = useQueryClient();
  const { tenantTo } = useTenantNav();
  const state = useAccountingState();
  const [date, setDate] = useState(todayCairo());
  const [asked, setAsked] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [posted, setPosted] = useState<EntryRef | null>(null);
  const preview = useQuery({
    queryKey: ["accounting", "opening-preview", asked],
    queryFn: () => api.get<OpeningPreview>("/accounting/opening/preview", { date: asked! }),
    enabled: !!asked,
  });
  const post = useMutation({
    mutationFn: () => api.post<OpeningPreview & { entry: EntryRef | null }>("/accounting/opening", { date: asked }),
    onSuccess: (r) => { setConfirming(false); setPosted(r.entry); qc.invalidateQueries({ queryKey: ["accounting"] }); },
    onError: () => setConfirming(false),
  });
  const p = preview.data;
  const existing = state.data?.opening_entry;
  const step = posted ? 3 : asked ? 2 : 1;

  return (
    <div className="flex flex-col gap-6">
      <AccountingHeader title={t("القيد الافتتاحي")} subtitle={t("بداية الدفاتر من الأرصدة الحالية: المستندات السابقة لا يُعاد ترحيلها، والفرق يذهب إلى رصيد أول المدة.")} />
      <ol className="flex flex-wrap gap-2 text-xs font-semibold" aria-label={t("الخطوات")}>
        {STEPS.map((s, i) => (
          <li key={s} className={`rounded-full px-3 py-1 ${step === i + 1 ? "bg-primary text-primary-foreground" : step > i + 1 ? "bg-success/20" : "bg-elevated text-muted"}`}>
            {i + 1}. {t(s)}
          </li>
        ))}
      </ol>

      {posted ? (
        <div className="flex flex-col items-start gap-3 rounded-xl border border-success/40 bg-success/10 p-5">
          <p className="flex items-center gap-2 font-bold"><CheckCircle2 className="size-5" /> {tf("سُجِّل القيد الافتتاحي {number} بتاريخ {date}", { number: posted.number, date: fmtDate(posted.date) })}</p>
          <p className="text-sm">{t("من الآن تُرحَّل كل المستندات تلقائياً. راجع ميزان المراجعة والمطابقة للتأكد.")}</p>
          <div className="flex gap-2">
            <Button asChild><Link to={tenantTo("/accounting/reports?tab=trial")} className="inline-flex h-9 items-center rounded-md px-4 text-sm">{t("ميزان المراجعة")}</Link></Button>
            <Button variant="outline" asChild><Link to={tenantTo("/accounting/reports?tab=reconciliation")} className="inline-flex h-9 items-center rounded-md px-4 text-sm">{t("المطابقة")}</Link></Button>
          </div>
          <NotCounted />
        </div>
      ) : existing && !asked ? (
        <Empty text={tf("القيد الافتتاحي مسجل بالفعل ({number}، {date})", { number: existing.number, date: fmtDate(existing.date) })}
               hint={t("لإعادته: اعكسه من دفتر اليومية أولاً، ثم عد إلى هنا.")} />
      ) : (
        <form className="flex flex-wrap items-end gap-3 rounded-xl border border-line bg-card p-4"
              onSubmit={(e) => { e.preventDefault(); setAsked(date); }}>
          <div>
            <label htmlFor="op-date" className="mb-1 block text-sm font-medium">{t("تاريخ بداية الدفاتر *")}</label>
            <Input id="op-date" type="date" required max={todayCairo()} value={date} onChange={(e) => setDate(e.target.value)} className="w-44" />
          </div>
          <Button type="submit" variant={asked ? "outline" : "default"}>{asked ? t("تحديث المعاينة") : t("معاينة القيد")}</Button>
          <p className="basis-full text-xs text-muted">
            {t("يكون في أو قبل تاريخ أول قيد في الدفاتر، وفي شهر مفتوح. الأرصدة تؤخذ كما هي الآن.")}
          </p>
        </form>
      )}

      {asked && !posted && (
        preview.isLoading ? <SkeletonRows n={8} /> : preview.isError ? (
          <ErrorBox message={(preview.error as Error).message} onRetry={() => preview.refetch()} />
        ) : p ? (
          <div className="flex flex-col gap-4">
            {p.blockers.length > 0 && (
              <ul className="list-inside list-disc rounded-xl border border-warning/40 bg-warning/10 p-3 text-sm">
                {p.blockers.map((b) => <li key={b}>{b}</li>)}
              </ul>
            )}
            {p.taken_out && <TakenOutOfDrawers out={p.taken_out} />}
            <ListSummary figures={[{ label: t("إجمالي المدين"), value: <Money value={p.total_debit} /> }, { label: t("إجمالي الدائن"), value: <Money value={p.total_credit} /> }]}
                         notes={Object.entries(p.sections).map(([k, s]) => <>{t(SECTION[k] ?? k)} ({s.count}) <Money value={s.debit || s.credit} /> {t(s.debit ? "مدين" : "دائن")}</>)} />
            <div className="hidden gap-3 md:grid md:grid-cols-2 lg:grid-cols-4">
              {Object.entries(p.sections).map(([k, s]) => (
                <div key={k} className="rounded-xl border border-line bg-card p-3">
                  <p className="text-xs text-muted">{t(SECTION[k] ?? k)} ({s.count})</p>
                  <p className="font-bold"><Money value={s.debit || s.credit} /> <span className="text-xs font-normal text-muted">{s.debit ? t("مدين") : t("دائن")}</span></p>
                </div>
              ))}
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2">
              {p.balanced ? <Badge tone="success"><CheckCircle2 className="size-3.5" /> {t("متوازن")}</Badge> : <Badge tone="warning">{t("غير متوازن")}</Badge>}
              <ExportButtons filename="opening-entry" title={t("القيد الافتتاحي (معاينة)")} subtitle={fmtDate(p.date)}
                             columns={[t("القسم"), t("البيان"), t("الحساب"), t("مدين"), t("دائن")]}
                             rows={p.lines.map((l) => [t(SECTION[l.section] ?? l.section), named(l.label, l.label_en), l.account ? `${l.account.code} ${named(l.account.name, l.account.name_en)}` : t("حساب جديد"), l.debit, l.credit])} />
            </div>
            {!p.lines.length ? (
              <Empty text={t("لا توجد أرصدة لترحيلها")} hint={t("لا عملاء ولا موردون ولا خزائن ولا مخزون بأرصدة")} />
            ) : (
              <ResponsiveList tableFrom={600} table={<div className="overflow-x-auto rounded-xl border border-line bg-card">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-line text-xs text-muted">
                      <th className="p-2 text-start">{t("القسم")}</th>
                      <th className="p-2 text-start">{t("البيان")}</th>
                      <th className="p-2 text-start">{t("الحساب")}</th>
                      <th className="p-2 text-end">{t("مدين")}</th>
                      <th className="p-2 text-end">{t("دائن")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {p.lines.map((l, i) => (
                      <tr key={i} className="border-b border-line/60 last:border-0">
                        <td className="p-2 text-xs text-muted">{t(SECTION[l.section] ?? l.section)}</td>
                        <td className="p-2" lang={lang(named(l.label, l.label_en))}>{named(l.label, l.label_en)}</td>
                        <td className="p-2 text-xs">{l.account ? <><span className="num text-muted" dir="ltr">{l.account.code}</span> <bdi lang={lang(named(l.account.name, l.account.name_en))}>{named(l.account.name, l.account.name_en)}</bdi></> : t("يُنشأ تلقائياً")}</td>
                        <td className="p-2 text-end">{l.debit ? <Money value={l.debit} /> : ""}</td>
                        <td className="p-2 text-end">{l.credit ? <Money value={l.credit} /> : ""}</td>
                      </tr>
                    ))}
                  </tbody>
                  <tfoot>
                    <tr className="border-t-2 border-line font-bold">
                      <td className="p-2" colSpan={3}>{t("الإجمالي")}</td>
                      <td className="p-2 text-end"><Money value={p.total_debit} /></td>
                      <td className="p-2 text-end"><Money value={p.total_credit} /></td>
                    </tr>
                  </tfoot>
                </table>
              </div>}>
                {[...new Set(p.lines.map((l) => l.section))].map((k) => (
                  <ListRows key={k} label={t("القيد الافتتاحي (معاينة)")} heading={t(SECTION[k] ?? k)}>
                    {p.lines.filter((l) => l.section === k).map((l, i) => (
                      <ListRow key={i} wholeName title={named(l.label, l.label_en)}
                               amount={<><Money value={l.debit || l.credit} /> <span className="text-[13px] font-normal text-muted">{t(l.debit ? "مدين" : "دائن")}</span></>}
                               details={[l.account ? <><span className="num" dir="ltr">{l.account.code}</span> <bdi lang={lang(named(l.account.name, l.account.name_en))}>{named(l.account.name, l.account.name_en)}</bdi></> : t("يُنشأ تلقائياً")]} />
                    ))}
                  </ListRows>
                ))}
              </ResponsiveList>
            )}
            {p.skipped_no_cost.length > 0 && (
              <div className="rounded-xl border border-warning/40 bg-warning/10 p-3 text-sm">
                <p className="mb-2 flex items-center gap-2 font-semibold"><TriangleAlert className="size-4" /> {t("أصناف لها رصيد بلا تكلفة، لا تدخل قيمة المخزون:")}</p>
                <ul className="grid gap-1 text-xs sm:grid-cols-2">
                  {p.skipped_no_cost.map((s) => <li key={s.product_id}><bdi lang={lang(s.name)}>{s.name}</bdi>{s.code ? ` (${s.code})` : ""} — {t("الكمية")} {qty(s.qty)}</li>)}
                </ul>
                <p className="mt-2 text-xs text-muted">{t("أدخل تكلفتها في شاشة الأصناف ثم حدّث المعاينة، أو رحّل بدونها.")}</p>
              </div>
            )}
            {p.notes.map((n) => <p key={n} className="text-xs text-muted">{t(n)}</p>)}
            <NotCounted />
            {post.isError && <ErrorBox message={(post.error as Error).message} />}
            <Button className="h-11 self-start px-8 font-bold" disabled={!p.can_post || post.isPending || !p.lines.length} onClick={() => setConfirming(true)}>
              {post.isPending ? <Spinner /> : t("ترحيل القيد الافتتاحي")}
            </Button>
          </div>
        ) : null
      )}
      <ConfirmDialog open={confirming} onClose={() => setConfirming(false)} onConfirm={() => post.mutate()} danger={false}
                     title={t("ترحيل القيد الافتتاحي")} confirmLabel={t("ترحيل")}
                     message={tf("يُسجَّل القيد بتاريخ {date} من الأرصدة الحالية، ويصبح تاريخ بداية الدفاتر. لا يُنشأ غيره إلا بعد عكسه.", { date: asked ? fmtDate(asked) : "" })} />
    </div>
  );
}
