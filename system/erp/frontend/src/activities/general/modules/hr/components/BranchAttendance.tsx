/**
 * PAGE CONTRACT
 * Page: الحضور والإجازات (/hr)
 * User: مدير فرع أو مشرف (صلاحية attendance من غير payroll)
 * Purpose: أيام ناس فروعه، وتسجيل يوم، وملف البصمة، وتقرير الشهر. من غير مرتبات ولا سلف ولا سجل.
 */
import { useOwnBranches, usePlaces } from "@app/components/BranchNote";
import { useFeature, useRoleScreens } from "@app/lib/nav";
import { useText } from "../strings";
import { AttendanceTab } from "./AttendanceTab";

export function BranchAttendance() {
  const { L } = useText();
  const read = !!useRoleScreens().data?.features, attendance = useFeature("hr.attendance");
  const several = (usePlaces()?.length ?? 0) > 1, { company, mine } = useOwnBranches();
  const names = mine.map((b) => `\u2068${b.name}\u2069`);
  const where = !several ? "" : company ? L("كل الفروع", "All branches")
    : names.length === 2 ? L(`${names[0]} و${names[1]}`, `${names[0]} and ${names[1]}`) : names.join(L("، ", ", "));
  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">{L("الحضور والإجازات", "Attendance and days off")}</h1>
        {where && <p className="mt-0.5 text-sm text-muted">{where}</p>}
      </div>
      {read && !attendance ? <p className="text-sm text-muted">{L("المحل موقّف تسجيل الحضور.", "The shop has stopped recording attendance.")}</p>
        : <AttendanceTab branches={several ? mine : []} />}
    </div>
  );
}
