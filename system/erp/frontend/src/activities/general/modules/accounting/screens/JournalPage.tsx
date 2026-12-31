// The journal (ADR-014 D1, D9): every posted entry with filters (date, source, account) and its
// detail; the manual entries' drafts, written, posted and deleted here (accounting:journal).
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FilePenLine, Plus, Send, Trash2 } from "lucide-react";
import { ListRow, ListRows, ResponsiveList, RowMenu } from "@/components/app/list";
import { DropdownMenuItem } from "@/components/kit/dropdown-menu";
import { api } from "@/lib/api";
import { date as fmtDate, dateTime } from "@/lib/format";
import { useErpText } from "@app/lib/erpStrings";
import { useAuth } from "@/stores/auth";
import { Badge, Button, ConfirmDialog, Empty, ErrorBox, Input, Select, useToast } from "@/components/ui";
import type { Draft, DraftRow, EntryRow, Paged, PostResult } from "../api";
import { SOURCE_LABEL, sourceLabel } from "../lib";
import { DraftForm } from "../components/DraftForm";
import { EntryDetailModal } from "../components/EntryDetail";
import { AccountingHeader, AccountSelect, Money, PERM, SkeletonRows, useChart } from "../components/shared";

const PAGE = 50;

export default function JournalPage() {
  const { t } = useErpText();
  const can = useAuth((s) => s.can);
  const canView = can(PERM.view);
  const canWrite = can(PERM.journal);
  const [tab, setTab] = useState<"entries" | "drafts">(canView ? "entries" : "drafts");
  const [formOpen, setFormOpen] = useState(false);
  const [editing, setEditing] = useState<Draft | null>(null);

  return (
    <div className="flex flex-col gap-6">
      <AccountingHeader
        title={t("دفتر اليومية")}
        subtitle={t("كل القيود المرحّلة في الدفاتر، تلقائية من المستندات أو يدوية، ومسودات القيود اليدوية")}
        actions={canWrite && (
          <Button onClick={() => { setEditing(null); setFormOpen(true); }}>
            <Plus size={16} /> {t("قيد يومية جديد")}
          </Button>
        )}
      />
      {canView && canWrite && (
        <div className="flex gap-2" role="tablist">
          {([["entries", t("القيود المرحّلة")], ["drafts", t("المسودات")]] as const).map(([key, label]) => (
            <button key={key} role="tab" aria-selected={tab === key} onClick={() => setTab(key)}
                    className={`rounded-lg px-3 py-1.5 text-sm font-semibold ${tab === key ? "bg-elevated text-ink" : "text-muted hover:text-ink"}`}>
              {label}
            </button>
          ))}
        </div>
      )}
      {tab === "entries" && canView && <Entries />}
      {tab === "drafts" && canWrite && <Drafts onEdit={(d) => { setEditing(d); setFormOpen(true); }} />}
      <DraftForm open={formOpen} draft={editing} onClose={() => { setFormOpen(false); setEditing(null); }} />
    </div>
  );
}

function Entries() {
  const { locale, en, t, tf, lang } = useErpText();
  const chart = useChart();
  const asked = useSearchParams()[0].get("source") ?? "";  // a link to the entries of one kind
  const [filters, setFilters] = useState({ from: "", to: "", source_type: asked, account_id: "" });
  const [page, setPage] = useState(1);
  const [openId, setOpenId] = useState<string | null>(null);
  const list = useQuery({
    queryKey: ["accounting", "entries", filters, page],
    queryFn: () => api.get<Paged<EntryRow>>("/accounting/entries", { ...filters, page, page_size: PAGE }),
    placeholderData: keepPreviousData,
  });
  const set = (patch: Partial<typeof filters>) => { setFilters((f) => ({ ...f, ...patch })); setPage(1); };
  const pages = Math.max(1, Math.ceil((list.data?.total ?? 0) / PAGE));

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end gap-3 rounded-xl border border-line bg-card p-3">
        <div>
          <label htmlFor="je-f-from" className="mb-1 block text-xs font-medium text-muted">{t("من تاريخ")}</label>
          <Input id="je-f-from" type="date" className="w-40" value={filters.from} onChange={(e) => set({ from: e.target.value })} />
        </div>
        <div>
          <label htmlFor="je-f-to" className="mb-1 block text-xs font-medium text-muted">{t("إلى تاريخ")}</label>
          <Input id="je-f-to" type="date" className="w-40" value={filters.to} onChange={(e) => set({ to: e.target.value })} />
        </div>
        <div>
          <label htmlFor="je-f-src" className="mb-1 block text-xs font-medium text-muted">{en ? "Source" : "المصدر"}</label>
          <Select id="je-f-src" className="w-44" value={filters.source_type} onChange={(e) => set({ source_type: e.target.value })}>
            <option value="">{t("كل المصادر")}</option>
            {Object.entries(SOURCE_LABEL).map(([k, v]) => <option key={k} value={k}>{t(v)}</option>)}
          </Select>
        </div>
        <div className="min-w-60 flex-1">
          <label htmlFor="je-f-acc" className="mb-1 block text-xs font-medium text-muted">{t("الحساب")}</label>
          <AccountSelect id="je-f-acc" value={filters.account_id} onChange={(id) => set({ account_id: id })} rows={chart.rows}
                         placeholder={t("كل الحسابات")} />
        </div>
      </div>

      {list.isLoading ? (
        <SkeletonRows />
      ) : list.isError ? (
        <ErrorBox message={(list.error as Error).message} onRetry={() => list.refetch()} />
      ) : !list.data?.items.length ? (
        <Empty text={t("لا توجد قيود")} hint={Object.values(filters).some(Boolean) ? t("غيّر عوامل التصفية") : t("تُسجَّل القيود تلقائياً مع كل بيع وشراء ومصروف وحركة خزنة")} />
      ) : (
        <ResponsiveList tableFrom={760} table={<div className="overflow-x-auto rounded-xl border border-line bg-card">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-line text-xs text-muted">
                <th className="p-3 text-start">{t("رقم القيد")}</th>
                <th className="p-3 text-start">{t("التاريخ")}</th>
                <th className="p-3 text-start">{en ? "Source" : "المصدر"}</th>
                <th className="p-3 text-start">{t("البيان")}</th>
                <th className="p-3 text-end">{t("المبلغ")}</th>
                <th className="p-3 text-start" />
              </tr>
            </thead>
            <tbody>
              {list.data.items.map((e) => (
                <tr key={e.id} className="cursor-pointer border-b border-line/60 last:border-0 hover:bg-elevated" onClick={() => setOpenId(e.id)}>
                  <td className="num p-3 font-bold" dir="ltr">{e.number}</td>
                  <td className="p-3 text-xs">{fmtDate(e.date)}</td>
                  <td className="p-3">{sourceLabel(e.source_type, e.event, locale)}</td>
                  <td className="max-w-80 truncate p-3 text-xs text-muted" lang={lang(e.memo)}>{e.memo ?? "—"}</td>
                  <td className="p-3 text-end font-bold"><Money value={e.amount} /></td>
                  <td className="p-3">
                    {e.reversed && <Badge tone="warning">{t("معكوس")}</Badge>}
                    {e.reverses_id && <Badge>{t("قيد عكسي")}</Badge>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>}>
          <ListRows label={t("القيود المرحّلة")} amountLabel={t("المبلغ")}>
            {list.data.items.map((e) => (
              <ListRow key={e.id} wholeName={2} title={e.memo || sourceLabel(e.source_type, e.event, locale)} openLabel={`${e.number} ${e.memo ?? ""}`.trim()} onOpen={() => setOpenId(e.id)}
                       amount={<Money value={e.amount} />}
                       details={[<span className="num" dir="ltr">{e.number}</span>, fmtDate(e.date), e.memo && sourceLabel(e.source_type, e.event, locale)]}
                       aside={e.reversed ? t("معكوس") : e.reverses_id ? t("قيد عكسي") : undefined} />
            ))}
          </ListRows>
        </ResponsiveList>
      )}
      {pages > 1 && (
        <div className="flex items-center justify-center gap-3 text-sm">
          <Button variant="outline" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>{t("السابق")}</Button>
          <bdi className="text-muted">{tf("صفحة {page} من {pages}", { page, pages })}</bdi>
          <Button variant="outline" disabled={page >= pages} onClick={() => setPage((p) => p + 1)}>{t("التالي")}</Button>
        </div>
      )}
      <EntryDetailModal entryId={openId} onClose={() => setOpenId(null)} onOpen={setOpenId} />
    </div>
  );
}

function Drafts({ onEdit }: { onEdit: (d: Draft) => void }) {
  const { t, tf, lang } = useErpText();
  const qc = useQueryClient();
  const { toast } = useToast();
  const [status, setStatus] = useState<"draft" | "posted">("draft");
  const [deleting, setDeleting] = useState<DraftRow | null>(null);
  const list = useQuery({
    queryKey: ["accounting", "drafts", status],
    queryFn: () => api.get<Paged<DraftRow>>("/accounting/drafts", { status, page_size: 200 }),
  });
  const edit = useMutation({
    mutationFn: (id: string) => api.get<Draft>(`/accounting/drafts/${id}`),
    onSuccess: onEdit,
    onError: (e) => toast("error", (e as Error).message),
  });
  const post = useMutation({
    mutationFn: (id: string) => api.post<PostResult>(`/accounting/drafts/${id}/post`),
    onSuccess: (r) => {
      toast("success", tf("رُحِّل القيد {number}", { number: r.entry.number }));
      qc.invalidateQueries({ queryKey: ["accounting"] });
      for (const key of ["customers", "suppliers", "safes", "wallets"]) qc.invalidateQueries({ queryKey: [key] });
    },
    onError: (e) => toast("error", (e as Error).message),
  });
  const remove = useMutation({
    mutationFn: (id: string) => api.del(`/accounting/drafts/${id}`),
    onSuccess: () => { setDeleting(null); toast("success", t("حُذفت المسودة")); qc.invalidateQueries({ queryKey: ["accounting", "drafts"] }); },
    onError: (e) => toast("error", (e as Error).message),
  });

  return (
    <div className="flex flex-col gap-4">
      <Select className="w-48" value={status} onChange={(e) => setStatus(e.target.value as "draft" | "posted")} aria-label={t("الحالة")}>
        <option value="draft">{t("مسودات لم تُرحَّل")}</option>
        <option value="posted">{t("قيود يدوية مرحّلة")}</option>
      </Select>
      {list.isLoading ? (
        <SkeletonRows n={4} />
      ) : list.isError ? (
        <ErrorBox message={(list.error as Error).message} onRetry={() => list.refetch()} />
      ) : !list.data?.items.length ? (
        <Empty text={status === "draft" ? t("لا توجد مسودات") : t("لا توجد قيود يدوية مرحّلة")} hint={t("قيد اليومية اليدوي للتسويات والإهلاك ورأس المال وما لا يسجله مستند")} />
      ) : (
        <ResponsiveList tableFrom={860} table={<div className="overflow-x-auto rounded-xl border border-line bg-card">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-line text-xs text-muted">
                <th className="p-3 text-start">{t("التاريخ")}</th>
                <th className="p-3 text-start">{t("البيان")}</th>
                <th className="p-3 text-start">{t("السطور")}</th>
                <th className="p-3 text-end">{t("مدين")}</th>
                <th className="p-3 text-end">{t("دائن")}</th>
                <th className="p-3 text-start">{t("الحالة")}</th>
                <th className="p-3 text-start">{t("آخر تعديل")}</th>
                <th className="p-3 text-start" />
              </tr>
            </thead>
            <tbody>
              {list.data.items.map((d) => (
                <tr key={d.id} className="border-b border-line/60 last:border-0">
                  <td className="p-3 text-xs">{fmtDate(d.date)}</td>
                  <td className="max-w-72 truncate p-3" lang={lang(d.memo)}>{d.memo ?? "—"}</td>
                  <td className="num p-3">{d.line_count}</td>
                  <td className="p-3 text-end"><Money value={d.debit} /></td>
                  <td className="p-3 text-end"><Money value={d.credit} /></td>
                  <td className="p-3">
                    {d.status === "posted" ? <Badge tone="success">{d.entry_number}</Badge>
                      : d.balanced ? <Badge tone="brand">{t("متوازن")}</Badge> : <Badge tone="warning">{t("غير متوازن")}</Badge>}
                  </td>
                  <td className="p-3 text-xs text-muted">{dateTime(d.updated_at)}{d.created_by_name ? ` — ${d.created_by_name}` : ""}</td>
                  <td className="p-3">
                    {d.status === "draft" && (
                      <div className="flex gap-1">
                        <Button variant="outline" size="sm" disabled={edit.isPending} onClick={() => edit.mutate(d.id)} aria-label={t("تعديل")}>
                          <FilePenLine className="size-4" />
                        </Button>
                        <Button size="sm" disabled={post.isPending || !d.balanced} onClick={() => post.mutate(d.id)}>
                          <Send className="size-4" /> {t("ترحيل")}
                        </Button>
                        <Button variant="ghost" size="sm" onClick={() => setDeleting(d)} aria-label={t("حذف")}>
                          <Trash2 className="size-4 text-destructive" />
                        </Button>
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>}>
          <ListRows label={status === "draft" ? t("المسودات") : t("قيود يدوية مرحّلة")} amountLabel={t("مدين")}>
            {list.data.items.map((d) => (
              <ListRow key={d.id} wholeName={2} title={d.memo || fmtDate(d.date)} wholeDetails amount={<Money value={d.debit} />}
                       onOpen={d.status === "draft" ? () => { if (!edit.isPending) edit.mutate(d.id); } : undefined}
                       details={[d.memo && fmtDate(d.date), d.entry_number && <span className="num" dir="ltr">{d.entry_number}</span>,
                                 !d.balanced && <>{t("دائن")} <Money value={d.credit} /></>]}
                       aside={d.status !== "draft" ? undefined : (
                         <span className="relative z-10 flex items-center gap-2">
                           {!d.balanced && <span className="text-warning-ink">{t("غير متوازن")}</span>}
                           <RowMenu label={t("إجراءات")}>
                             <DropdownMenuItem disabled={post.isPending || !d.balanced} onClick={() => post.mutate(d.id)}><Send /> {t("ترحيل")}</DropdownMenuItem>
                             <DropdownMenuItem variant="destructive" onClick={() => setDeleting(d)}><Trash2 /> {t("حذف")}</DropdownMenuItem>
                           </RowMenu>
                         </span>
                       )} />
            ))}
          </ListRows>
        </ResponsiveList>
      )}
      <ConfirmDialog open={!!deleting} onClose={() => setDeleting(null)} onConfirm={() => deleting && remove.mutate(deleting.id)}
                     title={t("حذف المسودة")} message={t("تُحذف المسودة نهائياً. لم تُرحَّل، فلا أثر لها على الدفاتر.")} confirmLabel={t("حذف")} />
    </div>
  );
}
