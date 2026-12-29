import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { dateTime, moneyEGP } from "@/lib/format";
import { useAuth } from "@/stores/auth";
import { Badge, Button, ErrorBox, Input, Spinner, useToast } from "@/components/ui";
import { useErpText } from "@app/lib/erpStrings";
import { useIssues } from "../hooks/useIssues";
import { canApprove, closeDifference } from "../lib";
import { moneyIssue, readAs } from "../money";
import type { Shift, ShiftSummary } from "./ShiftDialogs";
import { RED_WHEN_WRONG, Under, wrong } from "./Under";
import "../shiftStrings";

/** Closed with nobody counting its drawer: the system closes a shift left open for over 24 hours. */
export const uncounted = (s: Pick<Shift, "status" | "closing_balance">) => s.status === "closed" && s.closing_balance == null;

export function ShiftBadge({ shift }: { shift: Pick<Shift, "status" | "closing_balance"> }) {
  const { t } = useErpText();
  if (uncounted(shift)) return <Badge tone="warning">{t("اتقفلت من غير عدّ")}</Badge>;
  return <Badge tone={shift.status === "open" ? "success" : "muted"}>{shift.status === "open" ? t("مفتوحة") : t("مغلقة")}</Badge>;
}

/** What was counted and by whom, when that was after the closing; or the form for a manager to enter it. */
export function ShiftCount({ shift, s, onCounted }: { shift: Shift; s: ShiftSummary; onCounted: () => void }) {
  const { t, tf } = useErpText();
  const { toast } = useToast();
  const qc = useQueryClient();
  const user = useAuth((x) => x.user);
  const can = useAuth((x) => x.can);
  const [counted, setCounted] = useState("");
  const diff = closeDifference(counted, s.expected_balance);
  const form = useIssues({ counted: moneyIssue(counted, "عِدّ اللي في الدرج واكتبه. لو فاضي اكتب 0.") }, shift.id);
  const save = useMutation({
    mutationFn: () => api.post<Shift>(`/shifts/${shift.id}/count`, { closing_balance: readAs(counted) }),
    onSuccess: () => {
      toast("success", t("سُجّل العدّ"));
      for (const key of ["shifts", "shift-summary"]) qc.invalidateQueries({ queryKey: [key] });
      onCounted();
    },
  });

  if (s.closing_balance != null) {
    if (!s.counted_at) return null;
    return <p className="text-xs text-muted-foreground">{tf("أُغلقت من غير عدّ، وعدّها {name} لاحقًا، {when}.", { name: s.counted_by_name ?? "—", when: dateTime(s.counted_at) })}</p>;
  }
  return (
    <div className="flex flex-col gap-3 rounded-lg border border-warning/40 bg-warning/10 p-3">
      <p className="text-xs leading-5 text-warning-ink">
        {t("لم يعدّ أحد درج هذه الوردية عند إغلاقها، ولا فرق مسجَّل حتى يُدخل المدير العدّ. الوردية التي تبقى مفتوحة أكثر من 24 ساعة تُغلق تلقائيًا.")}
      </p>
      {canApprove(!!user?.is_manager, can) && (
        <form ref={form.form} className={`flex flex-col gap-2 ${RED_WHEN_WRONG}`} onSubmit={(e) => { e.preventDefault(); if (!save.isPending && form.ready()) save.mutate(); }}>
          <label htmlFor="late-count" className="text-xs font-semibold text-muted-foreground">{t("النقدية المعدودة")}</label>
          <div className="flex gap-2">
            <Input {...wrong("late-count", form.said("counted"))} className="num h-11 flex-1" inputMode="decimal" autoComplete="off" value={counted} onChange={(e) => setCounted(e.target.value)} />
            <Button type="submit" className="h-11" disabled={save.isPending}>{save.isPending ? <Spinner /> : t("تسجيل العدّ")}</Button>
          </div>
          <Under of="late-count" text={form.said("counted")} />
          {diff && (
            <p className={`text-xs font-semibold ${diff.value.isZero() ? "text-success-ink" : diff.value.lt(0) ? "text-destructive-ink" : "text-warning-ink"}`}>
              {t(diff.label)}{diff.value.isZero() ? "" : ` ${moneyEGP(diff.value.abs())}`}
            </p>
          )}
          {save.isError && <ErrorBox message={(save.error as Error).message} />}
        </form>
      )}
    </div>
  );
}
