import { type FormEvent, useState } from "react";
import { Button, Input } from "@/components/ui";
import type { AppointmentStatus } from "../types";
import PickTime from "./PickTime";
import type { DayRow, When } from "./types";
import { sendCancel, sendMove, sendStep, useChange } from "./useDay";
import { oclock, useSay } from "./words";

/** Someone who still waits, is inside or hasn't come: the phone, and what the list's one button doesn't do. */
export default function PersonPanel({ row, today, mayBook, onDone }: { row: DayRow; today: string; mayBook: boolean; onDone: () => void }) {
  const { L } = useSay();
  const [doing, setDoing] = useState<"move" | "cancel" | null>(null);
  const [at, setAt] = useState<When | null>(null);
  const [reason, setReason] = useState("");
  const step = useChange(sendStep, () => L("اتسجّل", "Saved"), onDone);
  const move = useChange(sendMove, ({ at: to }) => L(`المعاد بقى ${oclock(to.time)}`, `Moved to ${oclock(to.time)}`), onDone);
  const cancel = useChange(sendCancel, () => L("المعاد اتلغى", "Cancelled"), onDone);
  const busy = step.isPending || move.isPending || cancel.isPending;
  const steps: Partial<Record<AppointmentStatus, [AppointmentStatus, string][]>> = {
    scheduled: [["no_show", L("ماحضرش", "Didn't come")]],
    waiting: row.waits ? [["scheduled", L("لسه ماوصلش", "Not here yet")]] : [],
    in_consultation: [["completed", L("خلص الكشف", "The visit is over")], ["waiting", row.waits ? L("رجوع للانتظار", "Back to waiting") : L("لسه ما دخلش", "Not in yet")]],
    completed: [["in_consultation", L("رجوع للدكتور", "Back with the doctor")]],
  };
  // Someone inside leaves by finishing; an appointment that began isn't moved or cancelled.
  const open = mayBook && (row.status === "scheduled" || row.status === "waiting");
  const send = (e: FormEvent) => {
    e.preventDefault();
    if (doing === "move" && at) move.mutate({ row, at });
    if (doing === "cancel" && reason.trim().length > 1) cancel.mutate({ row, reason: reason.trim() });
  };

  return (
    <div className="px-4 pb-4">
      <p className="text-sm text-muted">
        {[row.doctor_name, row.department, row.at ? L(`معاد ${oclock(row.at)}`, `at ${oclock(row.at)}`) : L("من غير معاد", "no appointment")].filter(Boolean).join(" · ")}
      </p>
      {row.phone && <a href={`tel:${row.phone}`} dir="ltr" className="num mt-1 inline-flex h-11 items-center font-semibold underline-offset-4 hover:underline">{row.phone}</a>}
      <div className="mt-2 flex flex-wrap gap-2">
        {steps[row.status]?.map(([status, name], i) => (
          <Button key={status} type="button" variant={row.status === "in_consultation" && !i ? "default" : "outline"} className="h-11" disabled={busy} onClick={() => step.mutate({ row, status })}>{name}</Button>
        ))}
        {open && row.status === "scheduled" && <Button type="button" variant="outline" className="h-11" aria-expanded={doing === "move"} onClick={() => setDoing(doing === "move" ? null : "move")}>{L("غيّر المعاد", "Change the time")}</Button>}
        {open && <Button type="button" variant="outline" className="h-11" aria-expanded={doing === "cancel"} onClick={() => setDoing(doing === "cancel" ? null : "cancel")}>{L("الغي المعاد", "Cancel it")}</Button>}
      </div>
      {doing && (
        <form onSubmit={send} className="mt-4 flex flex-col gap-3 border-t border-line pt-4">
          {doing === "move" ? <PickTime id="day-move" doctor={row.doctor_user_id} doctorName={row.doctor_name} today={today} value={at} onPick={setAt} /> : (
            <div>
              <label htmlFor="day-why" className="font-semibold">{L("السبب", "Reason")}</label>
              <Input id="day-why" autoFocus autoComplete="off" value={reason} onChange={(e) => setReason(e.target.value)} className="mt-2 h-11" />
            </div>
          )}
          <Button type="submit" className="h-11 self-start" disabled={busy || (doing === "move" ? !at : reason.trim().length < 2)}>
            {doing === "move" ? (at ? L(`انقل المعاد ${oclock(at.time)}`, `Move to ${oclock(at.time)}`) : L("انقل المعاد", "Move")) : L("الغي المعاد", "Cancel it")}
          </Button>
        </form>
      )}
    </div>
  );
}
