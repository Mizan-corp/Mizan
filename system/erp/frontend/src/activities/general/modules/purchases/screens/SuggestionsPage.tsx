// Purchase suggestions (PUR-4): tracked products whose stock in all branches is at or below their
// reorder point, lowest first; the chosen ones become a draft order (their reorder quantity, or what
// brings them back above the point).
import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Lightbulb, Plus } from "lucide-react";
import { Skeleton } from "@/components/kit/skeleton";
import { api } from "@/lib/api";
import { D, money, qty as fq } from "@/lib/format";
import { useAuth } from "@/stores/auth";
import { ListRow, ListRows, PickMark, ResponsiveList } from "@/components/app/list";
import { Money } from "@/components/app/shared";
import { Button, Empty, ErrorBox, useToast } from "@/components/ui";
import { useErpText } from "@app/lib/erpStrings";
import { useTenantNav } from "@app/lib/tenant";
import { Shortage } from "@activities/general/modules/inventory/components/Shortage";
import type { Suggestion } from "../api";
import { OrderForm } from "../components/OrderForm";
import { PurchasesHeader } from "../components/PurchasesHeader";
import { type OrderLine, suggestionLine } from "../lib";

export default function SuggestionsPage() {
  const canBuy = useAuth((s) => s.can)("purchases");
  const { t, tf, lang } = useErpText();
  const { toast } = useToast();
  const navigate = useNavigate();
  const { tenantTo } = useTenantNav();
  const list = useQuery({ queryKey: ["purchases", "suggestions"], queryFn: () => api.get<Suggestion[]>("/purchases/suggestions") });
  const [picked, setPicked] = useState<string[]>([]);
  const [lines, setLines] = useState<OrderLine[] | null>(null);
  const rows = useMemo(() => list.data ?? [], [list.data]);
  const toggle = (id: string) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));
  const order = () => (picked.length ? setLines(rows.filter((r) => picked.includes(r.id)).map(suggestionLine)) : toast("error", t("اختار صنف واحد على الأقل الأول")));
  const all = rows.length > 0 && rows.every((r) => picked.includes(r.id));

  return (
    <div className="flex flex-col gap-6">
      <PurchasesHeader
        title={t("اقتراحات الشراء")}
        subtitle={t("الأصناف المتجردة التي وصل رصيدها في كل الفروع إلى حد إعادة الطلب أو أقل (حتى 500 صنف)")}
        actions={canBuy && (
          <Button onClick={order}>
            <Plus className="size-4" /> {picked.length ? tf("أمر شراء للمحدد ({n})", { n: picked.length }) : t("أمر شراء للمحدد")}
          </Button>
        )}
      />
      {list.isLoading ? (
        <div className="flex flex-col gap-2">{Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-11 w-full" />)}</div>
      ) : list.isError ? (
        <ErrorBox message={(list.error as Error).message} onRetry={() => list.refetch()} />
      ) : !rows.length ? (
        <Empty text={t("لا أصناف تحت حد إعادة الطلب")} hint={t("تظهر هنا الأصناف التي لها حد إعادة طلب (من بطاقة الصنف أو شاشة المخزون) ونزل رصيدها إليه.")}
               icon={<Lightbulb className="size-10" />} />
      ) : (
        <ResponsiveList tableFrom={700} table={<div className="overflow-x-auto rounded-xl border border-line bg-card">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-line text-xs text-muted">
                {canBuy && (
                  <th className="w-10 p-3">
                    <input type="checkbox" aria-label={t("تحديد الكل")} checked={all} onChange={(e) => setPicked(e.target.checked ? rows.map((r) => r.id) : [])} />
                  </th>
                )}
                <th className="p-3 text-start">{t("الصنف")}</th>
                <th className="p-3 text-end">{t("الرصيد الكلي")}</th>
                <th className="p-3 text-end">{t("حد إعادة الطلب")}</th>
                <th className="p-3 text-end">{t("الكمية المقترحة")}</th>
                <th className="p-3 text-end">{t("آخر تكلفة")}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} className="border-b border-line/60 last:border-0">
                  {canBuy && (
                    <td className="p-3 text-center">
                      <input type="checkbox" aria-label={tf("تحديد {name}", { name: r.name })} checked={picked.includes(r.id)}
                             onChange={(e) => setPicked((p) => (e.target.checked ? [...p, r.id] : p.filter((x) => x !== r.id)))} />
                    </td>
                  )}
                  <td className="p-3 font-semibold">{r.name}{r.sku && <span className="num ms-2 text-[11px] text-muted" dir="ltr">{r.sku}</span>}</td>
                  <td className={`num p-3 text-end font-bold ${D(r.total_stock).lte(0) ? "text-destructive" : "text-warning"}`}>{D(r.total_stock).lt(0) ? <Shortage qty={r.total_stock} /> : <>{fq(r.total_stock)} <span className="text-xs font-normal text-muted">{r.unit}</span></>}</td>
                  <td className="num p-3 text-end">{fq(r.reorder_point)}</td>
                  <td className="num p-3 text-end">{fq(suggestionLine(r).qty)}</td>
                  <td className="num p-3 text-end">{r.cost_price != null ? money(r.cost_price) : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>}>
          <ListRows label={t("اقتراحات الشراء")}>
            {rows.map((r) => (
              <ListRow key={r.id} title={<span lang={lang(r.name)}>{r.name}</span>} wholeName openLabel={r.sku ? `${r.name} · ${r.sku}` : r.name}
                       onOpen={canBuy ? () => toggle(r.id) : undefined} pressed={canBuy ? picked.includes(r.id) : undefined}
                       lead={canBuy && <PickMark on={picked.includes(r.id)} />}
                       amount={<span className="text-[13px] font-normal text-muted-foreground">{t("اطلب")} <span className="num text-[15px] font-semibold text-foreground">{fq(suggestionLine(r).qty)}</span></span>}
                       details={[D(r.total_stock).lt(0) ? <Shortage qty={r.total_stock} />
                                   : <span className={D(r.total_stock).isZero() ? "text-destructive-ink" : undefined}>{t("الباقي")} <bdi>{fq(r.total_stock)} <span lang={lang(r.unit)}>{r.unit}</span></bdi></span>,
                                 <>{t("الحد")} <span className="num">{fq(r.reorder_point)}</span></>,
                                 r.cost_price != null && <>{t("آخر تكلفة")} <Money value={Number(r.cost_price)} /></>]} />
            ))}
          </ListRows>
        </ResponsiveList>
      )}
      <OrderForm open={!!lines} initialLines={lines ?? undefined} onClose={() => setLines(null)}
                 onSaved={(id) => { setPicked([]); navigate(tenantTo(`/purchases/${id}`)); }} />
    </div>
  );
}
