import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { PackagePlus } from "lucide-react";
import { Skeleton } from "@/components/kit/skeleton";
import { api } from "@/lib/api";
import { dateTime } from "@/lib/format";
import { Badge, Button, Card, ConfirmDialog, Empty, ErrorBox } from "@/components/ui";
import { BranchNote } from "@app/components/BranchNote";
import { useAuth } from "@/stores/auth";
import { useTenantNav } from "@app/lib/tenant";
import { REQUESTS } from "@activities/general/modules/inventory/transfers/api";
import { ToTransfers } from "@activities/general/modules/inventory/transfers/ToTransfers";

interface Warehouse { id: string; name: string }
interface OpRow { id: string; doc_number: string; doc_type: string; status?: string | null; created_at: string; metadata?: Record<string, unknown> | null }
interface OpPage { items: OpRow[]; total: number; page: number; pages: number }

export default function OperationsPage() {
  const [tab, setTab] = useState("history");
  const several = (useWarehouses().data?.length ?? 0) > 1;
  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-2xl font-semibold tracking-tight">سجل المخزون</h1>
      <div className="flex flex-wrap gap-2">
        {[
          { k: "history", l: "السجل" },
          { k: "receipt", l: "استلام بضاعة" },
        ].map((t) => (
          <button
            key={t.k}
            onClick={() => setTab(t.k)}
            className={`rounded-full px-4 py-2 text-sm font-semibold ${tab === t.k ? "bg-brand text-brand-ink" : "border border-line text-muted hover:text-ink"}`}
          >
            {t.l}
          </button>
        ))}
      </div>
      {several && <ToTransfers />}
      {tab === "receipt" && <ReceiptNotice />}
      {tab === "history" && <BranchNote />}
      {tab === "history" && <History />}
    </div>
  );
}

function useWarehouses() {
  return useQuery({ queryKey: ["warehouses"], queryFn: () => api.get<Warehouse[]>("/stock/warehouses") });
}

const DOC_TYPE_LABELS: Record<string, string> = {
  dispatch_order: "إذن صرف",
  goods_receipt: "استلام بضاعة",
  stock_request: "طلب مخزون",
};

function ReceiptNotice() {
  const { tenantTo } = useTenantNav();
  const { can } = useAuth();
  return (
    <Card className="max-w-2xl space-y-3">
      <p className="flex items-center gap-2 font-bold"><PackagePlus size={18} /> استلام بضاعة من مورد</p>
      <p className="text-sm text-muted">
        يُسجَّل استلام البضاعة من المورد بأمر شراء من شاشة المشتريات: تدخل الكميات المخزن بتكلفتها، ويُضاف المبلغ
        إلى حساب المورد، ويُرحَّل المخزون إلى الدفاتر. 
      </p>
      {can("purchases") && (
        <Link to={tenantTo("/purchases")} className="inline-flex rounded-lg bg-brand px-4 py-2 text-sm font-semibold text-brand-ink">
          الانتقال إلى المشتريات
        </Link>
      )}
    </Card>
  );
}

const STATUS_LABELS: Record<string, { label: string; tone: "muted" | "success" | "warning" | "danger" | "brand" }> = {
  done: { label: "تم", tone: "success" },
  pending: { label: "بانتظار الاعتماد", tone: "warning" },
  approved: { label: "معتمد — بانتظار الصرف", tone: "brand" },
  fulfilled: { label: "تم الصرف", tone: "success" },
  cancelled: { label: "ملغى", tone: "danger" },
};

const PAGE_SIZE = 50;

function History() {
  const { tenantTo } = useTenantNav();
  const qc = useQueryClient();
  const { can } = useAuth();
  const [page, setPage] = useState(1);
  const [cancelling, setCancelling] = useState<OpRow | null>(null);
  const q = useQuery({
    queryKey: ["operations", page],
    queryFn: () => api.get<OpPage>("/operations/", { page, page_size: PAGE_SIZE }),
  });
  const cancel = useMutation({
    mutationFn: (row: OpRow) => api.post(`/operations/${row.id}/cancel`, {}),
    onSuccess: () => { setCancelling(null); qc.invalidateQueries({ queryKey: ["operations"] }); },
    onError: () => setCancelling(null),
  });
  const items = q.data?.items ?? [];
  const pages = q.data?.pages ?? 1;
  const canCancel = can("operations:cancel");

  return q.isLoading ? (
    <div className="flex flex-col gap-2" aria-busy="true" aria-label="جارٍ التحميل">
      <Skeleton className="h-10 w-full" />
      {Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-12 w-full" />)}
    </div>
  ) : q.isError ? (
    <ErrorBox message={(q.error as Error).message} onRetry={() => q.refetch()} />
  ) : !items.length ? (
    <Empty text="لا توجد عمليات" />
  ) : (
    <div className="flex flex-col gap-3">
      {cancel.isError && <ErrorBox message={(cancel.error as Error).message} />}
      <div className="overflow-x-auto rounded-xl border border-line bg-card">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-line text-xs text-muted bg-secondary/20">
              <th className="p-3 text-start">المستند</th>
              <th className="p-3 text-start">النوع</th>
              <th className="p-3 text-start">الحالة</th>
              <th className="p-3 text-start">التاريخ</th>
              {canCancel && <th className="p-3 text-start"><span className="sr-only">إجراءات</span></th>}
            </tr>
          </thead>
          <tbody>
            {items.map((r) => {
              const status = r.status ? STATUS_LABELS[r.status] : undefined;
              return (
                <tr key={r.id} className="border-b border-line/60 last:border-0 hover:bg-secondary/10 transition-colors">
                  <td className="num p-3 font-bold text-foreground" dir="ltr">
                    {r.doc_type === "stock_request" ? <Link to={tenantTo(`${REQUESTS}/${r.id}`)} className="underline underline-offset-4">{r.doc_number}</Link> : r.doc_number ?? "—"}
                  </td>
                  <td className="p-3">
                    <span className="rounded-full bg-secondary px-2.5 py-0.5 text-xs font-medium text-foreground">
                      {DOC_TYPE_LABELS[String(r.doc_type)] ?? String(r.doc_type ?? "—")}
                    </span>
                  </td>
                  <td className="p-3">{status ? <Badge tone={status.tone}>{status.label}</Badge> : "—"}</td>
                  <td className="p-3 text-xs text-muted">{r.created_at ? dateTime(String(r.created_at)) : "—"}</td>
                  {canCancel && (
                    <td className="p-3 text-end">
                      {r.doc_type === "dispatch_order" && r.status !== "cancelled" && (
                        <Button variant="ghost" className="h-8 text-danger" disabled={cancel.isPending} onClick={() => setCancelling(r)}>
                          إلغاء الإذن
                        </Button>
                      )}
                    </td>
                  )}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <div className="flex items-center justify-between text-xs text-muted">
        <span>إجمالي المستندات: <span className="num">{q.data?.total ?? 0}</span></span>
        {pages > 1 && (
          <div className="flex items-center gap-2">
            <Button variant="ghost" className="h-8" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>السابق</Button>
            <span className="num">{page} / {pages}</span>
            <Button variant="ghost" className="h-8" disabled={page >= pages} onClick={() => setPage((p) => p + 1)}>التالي</Button>
          </div>
        )}
      </div>
      <ConfirmDialog
        open={!!cancelling}
        onClose={() => setCancelling(null)}
        onConfirm={() => cancelling && cancel.mutate(cancelling)}
        title="إلغاء إذن الصرف"
        message={`ستعود كميات الإذن ${cancelling?.doc_number ?? ""} من مخزن الوجهة إلى مخزن المصدر. لا يمكن التراجع عن الإلغاء.`}
        confirmLabel="إلغاء الإذن"
      />
    </div>
  );
}
