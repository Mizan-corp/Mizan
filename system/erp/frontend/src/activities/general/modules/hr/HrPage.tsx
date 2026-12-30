/**
 * PAGE CONTRACT
 * Page: الموارد البشرية (/hr)
 * User: مدير الموارد البشرية والمحاسب (صلاحية payroll)
 * Purpose: الموظفون (إضافة وتعديل وإيقاف)، الحضور (يدوي واستيراد ملف البصمة وتقريره)، السلف والخصومات
 * والمكافآت، الورديات، وسجل التدقيق. حساب الرواتب واعتمادها وصرفها في /hr/payroll، وقواعد الحساب في /settings/payroll.
 */
import { Link, Navigate, useSearchParams } from "react-router-dom";
import { CalendarClock, Clock, HandCoins, ScrollText, Settings2, Users } from "lucide-react";
import { buttonVariants } from "@/components/kit/button";
import { cn } from "@/lib/utils";
import { useTenantNav } from "@app/lib/tenant";
import { AdvancesTab } from "./components/AdvancesTab";
import { AttendanceTab } from "./components/AttendanceTab";
import { AuditTab } from "./components/AuditTab";
import { EmployeesTab } from "./components/EmployeesTab";
import { ShiftsTab } from "./components/ShiftsTab";
import { useScrollRow } from "@/lib/useScrollRow";
import { useText } from "./strings";

const TABS = [
  { key: "employees", label: "الموظفون", en: "Employees", icon: Users },
  { key: "attendance", label: "الحضور", en: "Attendance", icon: CalendarClock },
  { key: "advances", label: "السلف والخصومات", en: "Advances and deductions", icon: HandCoins },
  { key: "shifts", label: "الورديات", en: "Shifts", icon: Clock },
  { key: "audit", label: "سجل التدقيق", en: "Audit log", icon: ScrollText },
] as const;
type Tab = (typeof TABS)[number]["key"];

export default function HrPage() {
  const [params, setParams] = useSearchParams();
  const { L } = useText();
  const { tenantTo } = useTenantNav();
  if (params.get("tab") === "settings") return <Navigate to={tenantTo("/settings/payroll")} replace />; // its old address
  const tab = (TABS.find((t) => t.key === params.get("tab"))?.key ?? "employees") as Tab;
  const row = useScrollRow<HTMLElement>(tab);
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">{L("الموارد البشرية", "Human resources")}</h1>
          <p className="mt-0.5 text-xs text-muted">{L("الموظفون والحضور والسلف والورديات.", "Employees, attendance, advances and shifts.")}</p>
        </div>
        <Link to={tenantTo("/settings/payroll")} className={cn(buttonVariants({ variant: "outline" }), "h-11 md:h-10")}><Settings2 className="size-4" aria-hidden /> {L("قواعد حساب المرتبات", "Payroll rules")}</Link>
      </div>
      <nav ref={row} className="flex gap-2 overflow-x-auto [scrollbar-width:thin] pointer-coarse:[scrollbar-width:none]" role="tablist" aria-label={L("أقسام الموارد البشرية", "Human resources sections")}>
        {TABS.map((t) => {
          const Icon = t.icon;
          const active = tab === t.key;
          return (
            <button key={t.key} role="tab" aria-selected={active}
                    onClick={() => setParams((p) => { p.set("tab", t.key); return p; }, { replace: true })}
                    className={`flex flex-none items-center gap-2 rounded-xl px-4 py-2 text-xs max-md:min-h-11 font-bold transition-all ${
                      active ? "bg-primary text-primary-foreground shadow-sm shadow-primary/25" : "border border-line/80 bg-card text-muted hover:bg-elevated hover:text-ink"
                    }`}>
              <Icon className="size-4" /> {L(t.label, t.en)}
            </button>
          );
        })}
      </nav>
      {tab === "employees" && <EmployeesTab />}
      {tab === "attendance" && <AttendanceTab />}
      {tab === "advances" && <AdvancesTab />}
      {tab === "shifts" && <ShiftsTab />}
      {tab === "audit" && <AuditTab />}
    </div>
  );
}
