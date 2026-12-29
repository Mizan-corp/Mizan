// The HR audit log (HR-14): employees added, edited, stopped and brought back; attendance saved by
// hand or imported; advances added, cancelled and carried; entry adjustments; every step of a
// payroll month (calculate, submit, approve, pay, reopen). Newest first, paged.
import { useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ScrollText } from "lucide-react";
import { api } from "@/lib/api";
import { dateTime } from "@/lib/format";
import { ResponsiveList } from "@/components/app/list";
import { Badge, Empty, ErrorBox, Select } from "@/components/ui";
import { pageCount } from "../../finance/lib";
import type { Paged } from "../lib";
import { useCurrency } from "@app/lib/currency";
import { AUDIT_ACTION, AUDIT_ENTITY, describe, reasonOf } from "../log";
import { useText } from "../strings";
import { Pager, Rows } from "./common";

interface AuditRow {
  id: string; action_type: string; entity_type: string; entity_id: string | null; reason: string | null;
  details: Record<string, unknown> | null; created_at: string | null; performed_by_name: string | null; employee_name: string | null;
}

const PAGE_SIZE = 50;
export function AuditTab() {
  const { L } = useText();
  const cur = useCurrency();
  const [entity, setEntity] = useState("");
  const [page, setPage] = useState(1);
  const q = useQuery({
    queryKey: ["hr-audit", entity, page],
    queryFn: () => api.get<Paged<AuditRow>>("/hr/audit-log", { entity_type: entity || undefined, page, page_size: PAGE_SIZE }),
    placeholderData: keepPreviousData,
  });
  const rows = q.data?.items ?? [];
  const did = (r: AuditRow) => (AUDIT_ACTION[r.action_type] ? L(...AUDIT_ACTION[r.action_type]!) : r.action_type);
  const on = (r: AuditRow) => (AUDIT_ENTITY[r.entity_type] ? L(...AUDIT_ENTITY[r.entity_type]!) : r.entity_type);
  const said = (r: AuditRow) => [reasonOf(r.reason, L), describe(r.details, L, cur)].filter(Boolean).join(" — ");
  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-end gap-3">
        <div>
          <label htmlFor="audit-entity" className="mb-1 block text-xs font-medium text-muted">{L("النوع", "Kind")}</label>
          <Select id="audit-entity" className="w-52" value={entity} onChange={(e) => { setEntity(e.target.value); setPage(1); }}>
            <option value="">{L("الكل", "All")}</option>
            {Object.entries(AUDIT_ENTITY).map(([k, v]) => <option key={k} value={k}>{L(...v)}</option>)}
          </Select>
        </div>
      </div>
      {q.isLoading ? <Rows /> : q.isError ? (
        <ErrorBox message={(q.error as Error).message} onRetry={() => q.refetch()} />
      ) : !rows.length ? (
        <Empty text={L("لا توجد حركات في سجل التدقيق", "Nothing in the log yet")} icon={<ScrollText className="size-10" />} />
      ) : (
        <>
          <ResponsiveList tableFrom={820} table={
          <div className="overflow-x-auto rounded-xl border border-line bg-card">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-line text-xs text-muted">
                  <th className="p-3 text-start">{L("الوقت", "Time")}</th>
                  <th className="p-3 text-start">{L("العملية", "What was done")}</th>
                  <th className="p-3 text-start">{L("الموظف", "Employee")}</th>
                  <th className="p-3 text-start">{L("التفاصيل", "Details")}</th>
                  <th className="p-3 text-start">{L("بواسطة", "By")}</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.id} className="border-b border-line/60 last:border-0">
                    <td className="p-3 text-xs text-muted whitespace-nowrap">{dateTime(r.created_at)}</td>
                    <td className="p-3"><Badge tone="muted">{did(r)}</Badge> <span className="text-xs">{on(r)}</span></td>
                    <td className="p-3 text-xs">{r.employee_name ?? "—"}</td>
                    <td className="p-3 text-xs text-muted">{said(r) || "—"}</td>
                    <td className="p-3 text-xs whitespace-nowrap">{r.performed_by_name ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          }>
            <ul role="list" aria-label={L("سجل التدقيق", "Audit log")} className="rounded-xl border border-line bg-card">
              {rows.map((r) => (
                <li key={r.id} className="flex flex-col gap-1 border-b border-line/60 px-4 py-3 text-sm last:border-0">
                  <p className="flex flex-wrap items-center gap-2"><Badge tone="muted">{did(r)}</Badge><span className="font-medium">{on(r)}</span>{r.employee_name && <span>{r.employee_name}</span>}</p>
                  {said(r) && <p className="break-words text-[13px] text-muted">{said(r)}</p>}
                  <p className="text-xs text-muted">{dateTime(r.created_at)}{r.performed_by_name && <> · <bdi>{r.performed_by_name}</bdi></>}</p>
                </li>
              ))}
            </ul>
          </ResponsiveList>
          <Pager page={page} pages={pageCount(q.data?.total ?? 0, PAGE_SIZE)} total={q.data?.total ?? 0} unit={L("حركة", (q.data?.total ?? 0) === 1 ? "entry" : "entries")} busy={q.isFetching} onPage={setPage} />
        </>
      )}
    </div>
  );
}
