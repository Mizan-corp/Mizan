// Parts the HR screens share: the employees query, a list's skeleton and its pager.
import { Fragment, type ReactNode } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Skeleton } from "@/components/kit/skeleton";
import { api } from "@/lib/api";
import { Button } from "@/components/ui";
import type { Paged } from "../lib";
import { useText } from "../strings";

/** A phone row's details on as many lines as they need, each kept in one piece: cut short, the row loses its end, the code. */
export const uncut = (...parts: ReactNode[]) => [
  <span key="all" className="block whitespace-normal">
    {parts.filter(Boolean).map((part, i) => <Fragment key={i}>{i > 0 && " · "}<span className="inline-block">{part}</span></Fragment>)}
  </span>,
];

export interface Employee {
  id: string;
  emp_code: string | null;
  name: string;
  position: string | null;
  monthly_salary: string;
  shift_schedule: string | null;
  shift_id: string | null;
  shift_name?: string | null;
  hire_date: string | null;
  /** The last day a stopped employee worked; null when nobody wrote it. */
  left_on: string | null;
  is_active: boolean;
  /** Their sign-in account, and from which day its shifts' shortages are asked about. */
  user_id: string | null;
  drawer_from: string | null;
  ignore_lateness: boolean | null;
  max_lateness_before_overtime_cancellation: number | null;
  /** The branch they work in, the day they moved to it, and the one before, where the earlier days stay. */
  branch_id: string | null;
  branch_name: string | null;
  branch_from: string | null;
  branch_before: string | null;
}

export interface Shift {
  id: string;
  name: string;
  start_time: string;
  end_time: string;
  description: string | null;
  is_active: boolean;
  employees: number;
}

export const EMPLOYEES_PAGE = 50;
/** The largest page the server gives: the pickers list the first this many active employees by name. */
export const EMPLOYEE_OPTIONS_MAX = 200;

/** One page of the employees list (the server pages it, HR-13), searched by name or code. `noBranch`: only those in none, of whom
 * the answer counts `without_branch`. */
export function useEmployees(includeInactive = false, page = 1, q = "", noBranch = false) {
  return useQuery({
    queryKey: ["hr-employees", { all: includeInactive, page, q, noBranch }],
    queryFn: () => api.get<Paged<Employee> & { without_branch?: number }>("/hr/employees", {
      include_inactive: includeInactive ? "true" : undefined, page, page_size: EMPLOYEES_PAGE, q: q.trim() || undefined, no_branch: noBranch ? "true" : undefined,
    }),
    placeholderData: keepPreviousData,
  });
}

/** The active employees for a picker (advances): the first EMPLOYEE_OPTIONS_MAX by name. */
export function useEmployeeOptions() {
  return useQuery({
    queryKey: ["hr-employees", "options"],
    queryFn: async () => (await api.get<Paged<Employee>>("/hr/employees", { page_size: EMPLOYEE_OPTIONS_MAX })).items,
  });
}

export function useShifts() {
  return useQuery({ queryKey: ["hr-shifts"], queryFn: () => api.get<Shift[]>("/hr/shifts") });
}

export function Rows({ n = 6 }: { n?: number }) {
  const { L } = useText();
  return (
    <div role="status" className="flex flex-col gap-2" aria-busy="true" aria-label={L("جارٍ التحميل", "Loading")}>
      <Skeleton className="h-10 w-full" />
      {Array.from({ length: n }).map((_, i) => <Skeleton key={i} className="h-12 w-full" />)}
    </div>
  );
}

export function Pager({ page, pages, total, unit, busy, onPage }: {
  page: number; pages: number; total: number; unit: string | ((total: number) => string); busy?: boolean; onPage: (p: number) => void;
}) {
  const { L } = useText();
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 text-xs text-muted">
      <span>{typeof unit === "string" ? `${total} ${unit}` : unit(total)}</span>
      {pages > 1 && (
        <div className="flex items-center gap-2">
          <Button variant="outline" size="sm" disabled={page <= 1 || busy} onClick={() => onPage(page - 1)}>{L("السابق", "Previous")}</Button>
          <span className="num">{L(`صفحة ${page} من ${pages}`, `Page ${page} of ${pages}`)}</span>
          <Button variant="outline" size="sm" disabled={page >= pages || busy} onClick={() => onPage(page + 1)}>{L("التالي", "Next")}</Button>
        </div>
      )}
    </div>
  );
}
