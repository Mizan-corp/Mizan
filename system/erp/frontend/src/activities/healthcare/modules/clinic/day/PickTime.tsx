import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Button, Input, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import { longDate } from "@/lib/format";
import { CLINIC_KEYS } from "../useClinicData";
import type { SlotList } from "../types";
import type { When } from "./types";
import { oclock, useSay } from "./words";

const FEW = 6;
export const PICKED = "aria-pressed:border-primary aria-pressed:font-semibold";

const plus = (from: string, days: number): string => {
  const d = new Date(`${from}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
};

/** A day, then one of the doctor's free times in it. Nothing is picked until someone picks it. `ahead` offers the usual returns
 *  (a week, two, a month); without it the nearest days. */
export default function PickTime({ id, doctor, doctorName, today, value, onPick, ahead = false }: {
  id: string;
  doctor: string | null;
  doctorName: string;
  today: string;
  value: When | null;
  onPick: (at: When | null) => void;
  ahead?: boolean;
}) {
  const { L } = useSay();
  const [day, setDay] = useState(value?.date ?? "");
  const [all, setAll] = useState(false);
  const slots = useQuery<SlotList>({
    queryKey: [...CLINIC_KEYS.schedules, "slots", doctor, day, ""],
    queryFn: () => api.get("/clinic/schedule/slots", { doctor_user_id: doctor ?? undefined, date: day }),
    enabled: !!doctor && !!day,
  });
  const days: [number, string][] = ahead
    ? [[7, L("بعد أسبوع", "In a week")], [14, L("بعد أسبوعين", "In two weeks")], [30, L("بعد شهر", "In a month")]]
    : [[0, L("النهارده", "Today")], [1, L("بكرة", "Tomorrow")]];
  const go = (to: string) => {
    setDay(to);
    setAll(false);
    onPick(null);
  };
  const free = slots.data?.slots.filter((s) => s.available) ?? [];
  const shown = all ? free : free.slice(0, FEW);
  const anyTime = !!day && (!doctor || slots.data?.has_roster === false);

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap gap-2">
        {days.map(([n, name]) => (
          <Button key={n} type="button" variant="outline" className={`h-11 font-normal ${PICKED}`} aria-pressed={day === plus(today, n)} onClick={() => go(plus(today, n))}>{name}</Button>
        ))}
        <Input id={`${id}-day`} type="date" min={today} value={day} onChange={(e) => go(e.target.value)} className="num h-11 w-40" aria-label={L("يوم تاني", "Another day")} />
      </div>
      {day && <p className="text-sm text-muted">{longDate(day)}</p>}
      {day && doctor && slots.isPending && <Spinner className="text-muted" />}
      {slots.isError && (
        <p role="alert" className="text-sm text-destructive-ink">
          {L("مواعيد الدكتور ماجتش.", "The doctor's times didn't load.")}{" "}
          <button type="button" className="font-semibold underline underline-offset-4" onClick={() => void slots.refetch()}>{L("جرّب تاني", "Try again")}</button>
        </p>
      )}
      {anyTime && (
        <Input id={`${id}-time`} type="time" value={value?.time ?? ""} className="num h-11 w-36" aria-label={L("الساعة", "Time")}
               onChange={(e) => onPick(e.target.value ? { date: day, time: e.target.value } : null)} />
      )}
      {slots.data?.has_roster && !free.length && (
        <p className="text-sm">{slots.data.slots.length
          ? L("اليوم ده كله محجوز. اختار يوم تاني.", "That day is full. Pick another day.")
          : L(`${doctorName} مش بيشتغل اليوم ده. اختار يوم تاني.`, `${doctorName} doesn't work that day. Pick another day.`)}</p>
      )}
      {!!shown.length && (
        <div role="group" aria-label={L("المواعيد الفاضية", "Free times")} className="flex flex-wrap gap-2">
          {shown.map((s) => (
            <Button key={`${s.time}-${s.room_id ?? ""}`} type="button" variant="outline" className={`num h-11 min-w-16 font-normal ${PICKED}`}
                    aria-pressed={value?.date === day && value.time === s.time}
                    onClick={() => onPick(value?.date === day && value.time === s.time ? null : { date: day, time: s.time })}>{oclock(s.time)}</Button>
          ))}
          {free.length > shown.length && (
            <Button type="button" variant="ghost" className="h-11 text-primary" onClick={() => setAll(true)}>{L(`كمان ${free.length - shown.length}`, `${free.length - shown.length} more`)}</Button>
          )}
        </div>
      )}
    </div>
  );
}
