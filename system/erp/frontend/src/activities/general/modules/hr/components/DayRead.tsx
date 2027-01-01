// A recorded day opened to read: of a month whose salaries are approved, or the reader's own.
import type { ReactNode } from "react";
import { longDate } from "@/lib/format";
import { Button, Modal } from "@/components/ui";
import { ATTENDANCE_STATUS, clockOf } from "../lib";
import { useText } from "../strings";
import type { Day } from "./AttendanceTab";

export function DayRead({ day, note, why, onClose }: { day: Day | null; note: string; why: string; onClose: () => void }) {
  const { L } = useText();
  const status = day && ATTENDANCE_STATUS[day.status];
  const line = (name: string, value: ReactNode) => <div className="flex justify-between gap-4 border-t border-line py-2.5"><dt className="shrink-0 text-muted">{name}</dt><dd>{value}</dd></div>;
  return (
    <Modal open={!!day} onClose={onClose} title={day?.emp_name ?? ""}>
      {day && (
        <div className="flex flex-col gap-3 text-sm">
          <p>{longDate(day.work_date)}{day.branch && <>{L("، ", ", ")}<bdi>{day.branch}</bdi></>}</p>
          <dl className="border-b border-line">
            {line(L("الحضور", "In"), <span className="num" dir="ltr">{clockOf(day.check_in)}</span>)}
            {line(L("الانصراف", "Out"), <span className="num" dir="ltr">{clockOf(day.check_out)}</span>)}
            {line(L("الحالة", "Status"), status ? L(status.label, status.en) : day.status)}
            {note && line(L("ملاحظات", "Notes"), <span dir="auto">{note}</span>)}
          </dl>
          <p className="leading-relaxed text-muted">{why}</p>
          <Button variant="outline" className="h-10 self-start max-md:h-11" onClick={onClose}>{L("قفل", "Close")}</Button>
        </div>
      )}
    </Modal>
  );
}
