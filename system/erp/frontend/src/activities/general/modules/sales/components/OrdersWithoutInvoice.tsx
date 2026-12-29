import type { ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { TriangleAlert } from "lucide-react";
import { api } from "@/lib/api";
import { formatDateTime, moneyEGP } from "@/lib/format";
import { Button } from "@/components/kit/button";
import { useToast } from "@/components/ui";
import { useAuth } from "@/stores/auth";
import { useErpText } from "@app/lib/erpStrings";
import type { OrderWithoutInvoice } from "../api";
import "../salesStrings";

const PATH = "/sales/orders-without-invoice";

function Order({ order, said, children }: { order: OrderWithoutInvoice; said?: string; children: ReactNode }) {
  return (
    <li className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 py-2">
      <div className="flex min-w-0 flex-col gap-0.5">
        <span className="flex flex-wrap items-center gap-x-2"><bdi className="font-bold">{order.order_number}</bdi><bdi>{order.customer_name}</bdi></span>
        <span className="text-xs text-muted-foreground"><bdi>{moneyEGP(order.total_amount)}</bdi> · <bdi>{formatDateTime(order.completed_at)}</bdi></span>
        {said && <span className="text-xs text-muted-foreground">{said}</span>}
      </div>
      <div className="flex flex-wrap items-center gap-2">{children}</div>
    </li>
  );
}

/** The website orders completed while Sales was off: they have no invoice, and each gets one only when asked. One whose
 * sale the shop recorded itself leaves the list, and stays below it to be put back. */
export function OrdersWithoutInvoice() {
  const { t, tf } = useErpText();
  const can = useAuth((s) => s.can);
  const { toast } = useToast();
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: ["orders-without-invoice"], queryFn: () => api.get<OrderWithoutInvoice[]>(PATH), enabled: can("sales") && can("site.orders") });
  const onError = (e: Error) => toast("error", e.message);
  const make = useMutation({
    mutationFn: (id: string) => api.post<{ invoice_number: string }>(`${PATH}/${id}`, {}),
    onSuccess: (made) => toast("success", tf("اتعملت الفاتورة {number}", { number: made.invoice_number })),
    onError,
    onSettled: () => qc.invalidateQueries(),
  });
  const say = useMutation({
    mutationFn: ({ id, byHand }: { id: string; byHand: boolean }) => byHand ? api.post(`${PATH}/${id}/by-hand`, {}) : api.del(`${PATH}/${id}/by-hand`),
    onError,
    onSettled: () => qc.invalidateQueries({ queryKey: ["orders-without-invoice"] }),
  });
  if (!data?.length) return null;
  const busy = make.isPending || say.isPending;
  const waiting = data.filter((o) => !o.by_hand_at), byHand = data.filter((o) => o.by_hand_at);
  return (
    <div className="flex flex-col gap-2 text-sm">
      {waiting.length > 0 && (
        <section aria-label={t("طلبات مكتملة من غير فاتورة")} className="flex flex-col gap-3 rounded-xl border border-warning/40 bg-warning/10 p-4">
          <div className="flex items-start gap-2">
            <TriangleAlert className="mt-0.5 size-4 shrink-0 text-warning-ink" aria-hidden />
            <div className="flex flex-col gap-1">
              <h2 className="font-bold">{t("طلبات مكتملة من غير فاتورة")}</h2>
              <p className="text-xs leading-5 text-muted-foreground">
                {t("الطلبات دي اكتملت والمبيعات واقفة، فمش محسوبة في المبيعات ولا التقارير. فاتورة الطلب بتتسجل بتاريخ النهاردة. لو كنت سجّلت بيعه بنفسك، قول كده بدل ما تعملها.")}
              </p>
            </div>
          </div>
          <ul className="flex max-h-80 flex-col divide-y divide-warning/30 overflow-y-auto">
            {waiting.map((o) => (
              <Order key={o.id} order={o}>
                <Button size="sm" variant="outline" disabled={busy} onClick={() => make.mutate(o.id)} aria-label={tf("اعمل فاتورة الطلب {number}", { number: o.order_number })}>
                  {t("اعمل الفاتورة")}
                </Button>
                <Button size="sm" variant="ghost" className="text-muted-foreground" disabled={busy} onClick={() => say.mutate({ id: o.id, byHand: true })}
                        aria-label={tf("سجّلت بيع الطلب {number} بنفسي", { number: o.order_number })}>
                  {t("سجّلتها بنفسي")}
                </Button>
              </Order>
            ))}
          </ul>
        </section>
      )}
      {byHand.length > 0 && (
        <details className="text-muted-foreground">
          <summary className="cursor-pointer py-1 text-xs pointer-coarse:py-3.5">{tf("طلبات سجّلتوا بيعها بنفسكم: {n}", { n: byHand.length })}</summary>
          <ul className="flex max-h-80 flex-col divide-y overflow-y-auto rounded-xl border px-4 py-1">
            {byHand.map((o) => (
              <Order key={o.id} order={o} said={tf("قال كده {name}، {when}", { name: o.by_hand_by ?? "", when: formatDateTime(o.by_hand_at!) })}>
                <Button size="sm" variant="ghost" disabled={busy} onClick={() => say.mutate({ id: o.id, byHand: false })}
                        aria-label={tf("رجّع الطلب {number} للقايمة", { number: o.order_number })}>
                  {t("رجّعه للقايمة")}
                </Button>
              </Order>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}
