import { useMutation } from "@tanstack/react-query";
import { ArrowDownToLine } from "lucide-react";
import { Button } from "@/components/kit/button";
import { downloadExport } from "@/lib/api";
import { date, moneyEGP } from "@/lib/format";
import { cn } from "@/lib/utils";
import { HELP, LINE, PANEL, ROW } from "@app/framework/settings/SettingRow";
import { counted } from "@app/lib/countForm";
import { useErpText } from "@app/lib/erpStrings";
import { NotYet, planName, usePlan } from "./data";

/** Every payment to Mizan, with its receipt. */
export default function PlanPaid() {
  const { t, tf, en } = useErpText();
  const q = usePlan();
  const receipt = useMutation({ mutationFn: (ref: string) => downloadExport(`/billing/invoices/${encodeURIComponent(ref)}/receipt.pdf`, undefined, `Mizan-receipt-${ref}.pdf`) });
  if (!q.data) return <NotYet q={q} />;
  const { paid } = q.data;
  if (!paid.length) return <div className={cn(PANEL, LINE)}><p className={cn(ROW, "text-muted-foreground")}>{t("لسه مادفعتش حاجة. أول دفعة هتلاقي إيصالها هنا.")}</p></div>;
  const what = (plan: string, months: number) => {
    if (!months) return t("تجهيز المحل");
    const long = en ? (months === 1 ? "1 month" : months === 12 ? "1 year" : `${months} months`) : months === 12 ? "سنة" : counted(months, ["شهر", "شهرين", "{n} شهور", "{n} شهر"]);
    return `${planName(plan, en)}${en ? ", " : "، "}${long}`;
  };
  return (
    <div className={cn(PANEL, LINE)}>
      {paid.map((p) => (
        <div key={p.ref} className={cn(ROW, "flex items-center justify-between gap-4 py-2.5")}>
          <div className="min-w-0"><p className="font-medium">{date(p.on)}</p><p className={HELP}>{what(p.plan, p.months)}</p></div>
          <span className="flex shrink-0 items-center gap-3">
            <span>{moneyEGP(p.amount_egp)}</span>
            <Button variant="outline" className="h-11 bg-card md:h-9" aria-label={tf("إيصال {date}", { date: date(p.on) })} disabled={receipt.isPending && receipt.variables === p.ref} onClick={() => receipt.mutate(p.ref)}>
              <ArrowDownToLine className="size-4" aria-hidden />{t("الإيصال")}
            </Button>
          </span>
        </div>
      ))}
      {receipt.isError && <p role="alert" className={cn(ROW, "text-destructive-ink")}>{t("الإيصال مانزلش. جرّب تاني.")}</p>}
    </div>
  );
}
