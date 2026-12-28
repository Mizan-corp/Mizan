// A clinic invoice on paper, from its record: its lines, its own date, and what was paid and what is left.
// The invoice holds no doctor, so the paper names none.
import { useQuery } from "@tanstack/react-query";
import { Printer, Stethoscope } from "lucide-react";
import { Button } from "@/components/kit/button";
import { Modal } from "@/components/ui";
import { api } from "@/lib/api";
import { dateTime } from "@/lib/format";
import { sound } from "@/lib/sound";
import { useAuth } from "@/stores/auth";
import { moneyIn, useCurrency } from "@app/lib/currency";
import type { Invoice } from "../types";

export default function InvoicePrintModal({ invoice: inv, onClose }: { invoice: Invoice; onClose: () => void }) {
  const shop = useQuery({ queryKey: ["settings"], queryFn: () => api.get<{ store_name?: string }>("/settings"), staleTime: 5 * 60_000 });
  const cur = useCurrency();
  const workspace = useAuth((s) => s.tenant?.name);
  const name = shop.data?.store_name?.trim() || workspace;
  const left = Math.max(0, inv.patient_amount - inv.paid_amount);
  const row = (label: string, amount: number, className = "text-muted-foreground") => (
    <div className={`flex justify-between ${className}`}>
      <span>{label}</span>
      <span className="num font-semibold">{moneyIn(amount, cur)}</span>
    </div>
  );

  return (
    <Modal open onClose={onClose} title="فاتورة العيادة">
      <div className="flex flex-col gap-5">
        <div id="clinic-print-invoice" className="rounded-2xl border border-border bg-card p-6 text-foreground shadow-sm">
          <div className="flex items-start justify-between gap-3 border-b border-border pb-4">
            <div className="flex min-w-0 items-center gap-3">
              <div className="flex size-12 shrink-0 items-center justify-center rounded-xl bg-primary text-primary-foreground">
                <Stethoscope className="size-6" />
              </div>
              {name && <h3 className="text-base font-black text-foreground">{name}</h3>}
            </div>
            <div className="shrink-0 text-end text-xs">
              <span className="num rounded bg-primary/10 px-2 py-0.5 font-bold text-primary">{inv.invoice_ref}</span>
              <p className="mt-1 text-[11px] text-muted-foreground">{dateTime(inv.created_at)}</p>
            </div>
          </div>

          <div className="mt-4 text-xs">
            <span className="text-muted-foreground">المريض:</span>
            <p className="font-bold text-foreground">{inv.patient_name}</p>
          </div>

          {inv.charges.length > 0 && (
            <table className="mt-4 w-full text-xs">
              <thead className="bg-secondary/60 text-muted-foreground">
                <tr>
                  <th className="p-2.5 text-start font-semibold">الخدمة</th>
                  <th className="p-2.5 text-end font-semibold">المبلغ</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/60">
                {inv.charges.map((charge, i) => (
                  <tr key={i}>
                    <td className="p-2.5 font-medium">{charge.description}</td>
                    <td className="num p-2.5 text-end font-semibold">{moneyIn(charge.amount, cur)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}

          <div className="mt-4 space-y-1.5 border-t border-border pt-3 text-xs">
            {row("إجمالي الفاتورة", inv.total)}
            {inv.insurance_amount > 0 && row("على شركة التأمين", inv.insurance_amount)}
            {row("على المريض", inv.patient_amount)}
            {row("المدفوع", inv.paid_amount)}
            {row("الباقي", left, "border-t border-border/80 pt-2 text-sm font-black text-foreground")}
          </div>
        </div>

        <div className="flex gap-3 print:hidden">
          <Button type="button" variant="outline" className="h-11 flex-1 text-xs" onClick={onClose}>إغلاق</Button>
          <Button type="button" className="h-11 flex-1 gap-1.5 text-xs font-bold" onClick={() => { sound.click(); window.print(); }}>
            <Printer className="size-3.5" /> طباعة
          </Button>
        </div>
      </div>
    </Modal>
  );
}
