// The days recorded for an employee in a month, to read: where a shop that stopped recording attendance finds them.
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { ErrorBox } from "@/components/ui";
import { date as fmtDate } from "@/lib/format";
import { ATTENDANCE_STATUS, clockOf, type Paged } from "../lib";
import { useText } from "../strings";

interface Day { id: string; work_date: string; check_in: string | null; check_out: string | null; status: string }

export function RecordedDays({ employee, month }: { employee: string; month: string }) {
  const { L } = useText();
  const days = useQuery({
    queryKey: ["hr-attendance", month, employee, "recorded"],
    queryFn: () => api.get<Paged<Day>>("/hr/attendance", { month, employee_id: employee, page_size: 31 }), // one a day at most
    enabled: !!month,
  });
  if (days.isError) return <ErrorBox message={(days.error as Error).message} onRetry={() => days.refetch()} />;
  if (!days.data?.total) return null;
  return (
    <section aria-labelledby="recorded-days" className="flex flex-col gap-2">
      <h3 id="recorded-days" className="text-sm font-semibold">{L("الحضور اللي اتسجّل في الشهر ده", "Attendance recorded this month")}</h3>
      <ul className="max-h-72 divide-y divide-line overflow-y-auto rounded-xl border border-line" tabIndex={0} aria-labelledby="recorded-days">
        {days.data.items.map((d) => {
          const status = d.status !== "present" && ATTENDANCE_STATUS[d.status];
          return (
            <li key={d.id} className="flex min-h-11 items-center justify-between gap-3 px-3 text-sm">
              <span>{fmtDate(d.work_date)}{status && <span className="text-muted"> · {L(status.label, status.en)}</span>}</span>
              {(d.check_in || d.check_out) && <span className="num shrink-0" dir="ltr">{clockOf(d.check_in)} – {clockOf(d.check_out)}</span>}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
