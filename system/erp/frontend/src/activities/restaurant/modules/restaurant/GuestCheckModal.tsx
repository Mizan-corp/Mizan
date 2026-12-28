// A table's bill, from what was recorded on the table: its total, and service only when the shop set a
// percentage. What wasn't recorded (guests, time) is left off the paper.
import { useQuery } from "@tanstack/react-query";
import { Printer, UtensilsCrossed } from "lucide-react";
import { Button } from "@/components/kit/button";
import { Skeleton } from "@/components/kit/skeleton";
import { ErrorBox, Modal } from "@/components/ui";
import { api } from "@/lib/api";
import { moneyIn, useCurrency } from "@app/lib/currency";
import { date } from "@/lib/format";
import { sound } from "@/lib/sound";
import { useAuth } from "@/stores/auth";
import { lineTax, rateOf, useVat } from "@app/lib/vat";

interface TableCheck {
  number: string;
  section: string;
  guests: number | null;
  opened_at: string | null;
  subtotal: number;
  service_percent: number;
  service_amount: number;
}

export function GuestCheckModal({ tableId, onClose }: { tableId: string | null; onClose: () => void }) {
  const check = useQuery({
    queryKey: ["restaurant-check", tableId],
    queryFn: () => api.get<TableCheck>(`/modules/restaurant/tables/${tableId}/check`),
    enabled: !!tableId,
    staleTime: 0,
  });
  const shop = useQuery({ queryKey: ["settings"], queryFn: () => api.get<{ store_name?: string }>("/settings"), staleTime: 5 * 60_000 });
  const workspace = useAuth((s) => s.tenant?.name);
  const cur = useCurrency();
  // VAT only for a VAT-registered workspace, at the settings' rate and by the same rule as stored
  // documents (ADR-014 D6).
  const vat = useVat();
  const d = check.data;
  const failed = check.error ?? vat.error;

  return (
    <Modal open={!!tableId} onClose={onClose} title={d ? `حساب طاولة ${d.number}` : "حساب الطاولة"}>
      {failed ? (
        <ErrorBox message={(failed as Error).message} onRetry={() => { void check.refetch(); void vat.refetch(); }} />
      ) : !d || !vat.data ? (
        <Skeleton className="h-64 rounded-xl" />
      ) : (
        <Check d={d} shop={shop.data?.store_name?.trim() || workspace} cur={cur} vat={vat.data} onClose={onClose} />
      )}
    </Modal>
  );
}

function Check({ d, shop, cur, vat, onClose }: { d: TableCheck; shop?: string; cur: string; vat: NonNullable<ReturnType<typeof useVat>["data"]>; onClose: () => void }) {
  const taxed = lineTax(d.subtotal + d.service_amount, "standard", rateOf(vat, "standard"), vat.vat_registered, vat.prices_include_vat);
  const line = "flex justify-between text-muted-foreground";
  return (
    <div className="flex flex-col gap-5">
      <div id="restaurant-print-check" className="mx-auto w-full max-w-[340px] rounded-xl border border-dashed border-border bg-card p-5 text-xs text-foreground">
        <div className="border-b border-dashed border-border pb-3 text-center">
          <UtensilsCrossed className="mx-auto mb-1.5 size-6 text-primary" />
          {shop && <h3 className="text-sm font-black text-foreground">{shop}</h3>}
        </div>

        <div className="mt-3 flex flex-col gap-1 border-b border-dashed border-border pb-3 text-[11px]">
          <div className="flex justify-between font-bold">
            <span>طاولة: {d.number}</span>
            <span>{d.section}</span>
          </div>
          <div className={line}>
            <span>التاريخ: {date(new Date())}</span>
            {d.opened_at && <span>وقت الجلوس: {d.opened_at}</span>}
          </div>
          {d.guests !== null && <div className={line}><span>الضيوف: <span className="num">{d.guests}</span></span></div>}
        </div>

        <div className="mt-3 space-y-1.5">
          <div className={line}>
            <span>الحساب:</span>
            <span className="num font-semibold">{moneyIn(d.subtotal, cur)}</span>
          </div>
          {d.service_amount > 0 && (
            <div className={line}>
              <span>خدمة الصالة ({d.service_percent}%):</span>
              <span className="num font-semibold">{moneyIn(d.service_amount, cur)}</span>
            </div>
          )}
          {vat.vat_registered && (
            <div className={line}>
              <span>{vat.prices_include_vat ? "منها ضريبة القيمة المضافة" : "ضريبة القيمة المضافة"}:</span>
              <span className="num font-semibold">{moneyIn(taxed.tax, cur)}</span>
            </div>
          )}
          <div className="flex justify-between border-t-2 border-border pt-2 text-sm font-black text-foreground">
            <span>الإجمالي المطلوب:</span>
            <span className="num">{moneyIn(taxed.gross, cur)}</span>
          </div>
        </div>
      </div>

      <div className="flex items-center gap-2 border-t border-border/60 pt-2">
        <Button type="button" variant="outline" className="h-11 flex-1 text-xs" onClick={onClose}>إغلاق</Button>
        <Button type="button" className="h-11 flex-1 gap-1.5 text-xs font-bold" onClick={() => { sound.click(); window.print(); }}>
          <Printer className="size-3.5" /> طباعة
        </Button>
      </div>
    </div>
  );
}
