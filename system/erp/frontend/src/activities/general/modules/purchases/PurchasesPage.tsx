// Purchase orders (PUR-4): every order with its state and total, filtered by state or searched by
// number or supplier; a row opens the order (its lines, receipts, payments and returns).
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Plus, Truck } from "lucide-react";
import { Skeleton } from "@/components/kit/skeleton";
import { api } from "@/lib/api";
import { D, date, dateTime, moneyEGP } from "@/lib/format";
import { useAuth } from "@/stores/auth";
import { ListFilters, ListRow, ListRows, ResponsiveList } from "@/components/app/list";
import { Money, Num, SearchField } from "@/components/app/shared";
import { Badge, Button, Empty, ErrorBox, Select } from "@/components/ui";
import { ExcelActions } from "@app/components/ExcelActions";
import { useErpText } from "@app/lib/erpStrings";
import { useTenantNav } from "@app/lib/tenant";
import type { POStatus, PurchaseRow } from "./api";
import { BranchNote } from "@app/components/BranchNote";
import { OrderForm } from "./components/OrderForm";
import { PurchasesHeader } from "./components/PurchasesHeader";
import { WaitingForPrice } from "./components/WaitingForPrice";
import { STATUS } from "./lib";

const PAGE = 25;
/** A state that still needs something, or came to nothing, stands out in a phone's row. */
const INK: Partial<Record<POStatus, string>> = { partial: "text-warning-ink", cancelled: "text-destructive-ink" };
const FILTERS: [POStatus | "", string][] = [["", "الكل"], ["draft", "مسودات"], ["partial", "مستلمة جزئياً"], ["received", "مستلمة"], ["cancelled", "ملغاة"]];

export default function PurchasesPage() {
  const canBuy = useAuth((s) => s.can)("purchases");
  const { t, tf, lang } = useErpText();
  const navigate = useNavigate();
  const { tenantTo } = useTenantNav();
  const [status, setStatus] = useState<POStatus | "">("");
  const [typed, setTyped] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [creating, setCreating] = useState(false);
  useEffect(() => {
    const wait = setTimeout(() => { setSearch(typed.trim()); setPage(1); }, 300);
    return () => clearTimeout(wait);
  }, [typed]);

  const list = useQuery({
    queryKey: ["purchases", "list", status, search, page],
    queryFn: () => api.get<{ items: PurchaseRow[]; total: number; pages: number }>("/purchases", {
      page, page_size: PAGE, status: status || undefined, search: search || undefined,
    }),
    placeholderData: keepPreviousData,
  });
  const open = (id: string) => navigate(tenantTo(`/purchases/${id}`));

  return (
    <div className="flex flex-col gap-6">
      <PurchasesHeader
        title={t("المشتريات")}
        subtitle={t("أوامر الشراء من المسودة إلى الاستلام (كاملاً أو على دفعات) والمرتجع للمورد")}
        actions={canBuy && <>
          <ExcelActions list="purchases" params={{ status: status || undefined, search: search || undefined }} />
          <Button onClick={() => setCreating(true)}><Plus className="size-4" /> {t("أمر شراء جديد")}</Button>
        </>}
      />
      <BranchNote />
      <WaitingForPrice />

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-1 max-md:hidden" role="tablist" aria-label={t("حالة الأمر")}>
          {FILTERS.map(([k, label]) => (
            <button key={k || "all"} role="tab" aria-selected={status === k} onClick={() => { setStatus(k); setPage(1); }}
                    className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${status === k ? "bg-elevated text-ink" : "text-muted hover:text-ink"}`}>
              {t(label)}
            </button>
          ))}
        </div>
        <div className="max-md:w-full">
          <ListFilters active={status ? 1 : 0} search={<SearchField value={typed} onChange={setTyped} placeholder={t("رقم الأمر أو اسم المورد")} />}>
            <Select className="col-span-2 h-11 md:hidden" aria-label={t("حالة الأمر")} value={status} onChange={(e) => { setStatus(e.target.value as POStatus | ""); setPage(1); }}>
              {FILTERS.map(([k, label]) => <option key={k || "all"} value={k}>{t(label)}</option>)}
            </Select>
          </ListFilters>
        </div>
      </div>

      {list.isLoading ? (
        <div className="flex flex-col gap-2" aria-busy="true" aria-label="جارٍ التحميل">
          {Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-12 w-full" />)}
        </div>
      ) : list.isError ? (
        <ErrorBox message={(list.error as Error).message} onRetry={() => list.refetch()} />
      ) : !list.data?.items.length ? (
        <Empty
          text={t(status || search ? "لا توجد أوامر مطابقة" : "لسه مفيش أوامر شراء")}
          hint={t(status || search ? "غيّر الحالة أو البحث" : "أنشئ أول أمر شراء، أو ابدأ من «اقتراحات الشراء» للأصناف تحت حد الطلب.")}
          icon={<Truck className="size-10" />}
          action={!status && !search && canBuy ? <Button onClick={() => setCreating(true)}><Plus className="size-4" /> {t("أمر شراء جديد")}</Button> : undefined}
        />
      ) : (
        <ResponsiveList tableFrom={700} table={<div className="overflow-x-auto rounded-xl border border-line bg-card">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-line text-xs text-muted">
                <th className="p-3 text-start">{t("الأمر")}</th>
                <th className="p-3 text-start">{t("المورد")}</th>
                <th className="hidden p-3 text-start md:table-cell">{t("المخزن")}</th>
                <th className="p-3 text-end">{t("الإجمالي")}</th>
                <th className="p-3 text-start">{t("الحالة")}</th>
                <th className="hidden p-3 text-start sm:table-cell">{t("التاريخ")}</th>
              </tr>
            </thead>
            <tbody>
              {list.data.items.map((po) => (
                <tr key={po.id} tabIndex={0} className="cursor-pointer border-b border-line/60 last:border-0 hover:bg-elevated"
                    onClick={() => open(po.id)} onKeyDown={(e) => { if (e.key === "Enter") open(po.id); }}>
                  <td className="num p-3 font-bold" dir="ltr">{po.po_number}</td>
                  <td className="p-3">{po.supplier_name ?? t("نقدي")}</td>
                  <td className="hidden p-3 text-xs md:table-cell">{po.warehouse_name ?? "—"}</td>
                  <td className="num p-3 text-end font-bold">
                    {po.total != null ? moneyEGP(po.total) : "—"}
                    {D(po.tax_amount ?? 0).gt(0) && <div className="text-[10px] font-normal text-muted">{tf("منها ضريبة {amount}", { amount: moneyEGP(po.tax_amount!) })}</div>}
                  </td>
                  <td className="p-3"><Badge tone={STATUS[po.status]?.tone ?? "muted"}>{t(STATUS[po.status]?.label ?? po.status)}</Badge></td>
                  <td className="hidden p-3 text-xs text-muted sm:table-cell">{dateTime(po.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>}>
          <ListRows label={t("أوامر الشراء")}>
            {list.data.items.map((po) => {
              const supplier = po.supplier_name ?? t("نقدي");
              return (
                <ListRow key={po.id} wholeName title={<span lang={lang(supplier)}>{supplier}</span>} openLabel={`${supplier} · ${po.po_number}`} onOpen={() => open(po.id)}
                         amount={po.total != null && <Money value={Number(po.total)} className={po.status === "cancelled" ? "text-muted-foreground" : ""} />}
                         details={[<Num value={po.po_number} />, <Num value={date(po.created_at)} />]}
                         aside={<span className={INK[po.status]}>{t(STATUS[po.status]?.label ?? po.status)}</span>} />
              );
            })}
          </ListRows>
        </ResponsiveList>
      )}

      {(list.data?.pages ?? 1) > 1 && (
        <div className="flex items-center justify-center gap-3 text-sm max-md:[&_button]:min-h-11">
          <Button variant="outline" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>{t("السابق")}</Button>
          <span className="num text-muted">{tf("صفحة {page} من {pages} · {n} أمر", { page, pages: list.data!.pages, n: list.data!.total })}</span>
          <Button variant="outline" disabled={page >= list.data!.pages} onClick={() => setPage((p) => p + 1)}>{t("التالي")}</Button>
        </div>
      )}

      <OrderForm open={creating} onClose={() => setCreating(false)} onSaved={open} />
    </div>
  );
}
