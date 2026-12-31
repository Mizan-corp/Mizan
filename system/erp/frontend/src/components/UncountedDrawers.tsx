// «من غير عدّ»: a shift left open for over a day is closed by the system, and nobody counted its drawer. Its cash is in no total
// until a manager counts it, so whoever reads a cash total is told how much that is, and opens the count.
import { AlertTriangle } from "lucide-react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useAuth } from "@/stores/auth";
import { countForm, type CountForms } from "@app/lib/countForm";
import { moneyIn, useCurrency } from "@app/lib/currency";
import { addErpStrings, useErpText } from "@app/lib/erpStrings";
import { useTenantNav } from "@app/lib/tenant";
import { useModulesStore } from "@app/stores/modules";
import type { AskedOf } from "./branchView";

/** GET /shifts/uncounted. `oldest`: the shift to count first, as the shifts page opens it. */
interface Uncounted { count: number; total: string; oldest: object | null }

const SAID: CountForms = [
  "{amount} في درج اتقفل من غير عدّ.", "{amount} في درجين اتقفلوا من غير عدّ.",
  "{amount} في {n} أدراج اتقفلت من غير عدّ.", "{amount} في {n} درج اتقفلوا من غير عدّ.",
];
const LEFT_OUT: CountForms = [
  "{amount} في درج اتقفل من غير عدّ، ومش محسوبة في الإجمالي.", "{amount} في درجين اتقفلوا من غير عدّ، ومش محسوبة في الإجمالي.",
  "{amount} في {n} أدراج اتقفلت من غير عدّ، ومش محسوبة في الإجمالي.", "{amount} في {n} درج اتقفلوا من غير عدّ، ومش محسوبة في الإجمالي.",
];

addErpStrings({
  [SAID[0]]: "{amount} is in a drawer that was closed without a count.",
  [SAID[1]]: "{amount} is in 2 drawers that were closed without a count.",
  [SAID[2]]: "{amount} is in {n} drawers that were closed without a count.",
  [SAID[3]]: "{amount} is in {n} drawers that were closed without a count.",
  [LEFT_OUT[0]]: "{amount} is in a drawer that was closed without a count, and isn’t in the total.",
  [LEFT_OUT[1]]: "{amount} is in 2 drawers that were closed without a count, and isn’t in the total.",
  [LEFT_OUT[2]]: "{amount} is in {n} drawers that were closed without a count, and isn’t in the total.",
  [LEFT_OUT[3]]: "{amount} is in {n} drawers that were closed without a count, and isn’t in the total.",
  "عِدّ الدرج": "Count the drawer",
  "عِدّ أقدمهم": "Count the oldest",
});

/** `total`: it stands beside a cash total that leaves this out. `asked`: the branch the page is about; without it, all the user reads. */
export function UncountedDrawers({ total, asked = { ready: true }, className = "" }: { total?: boolean; asked?: AskedOf; className?: string }) {
  const cur = useCurrency();
  const { t, tf } = useErpText();
  const { tenantTo } = useTenantNav();
  const can = useAuth((s) => s.can);
  const manager = useAuth((s) => !!s.user?.is_manager);
  const till = useModulesStore((s) => s.hasModule("pos"));
  // Who may enter a count (pos/lib.ts, canApprove), and opens the shifts page.
  const counts = can("shifts") && (manager || can("supervise"));
  const { data } = useQuery({
    queryKey: ["shifts", "uncounted", asked.branch ?? "all"],
    queryFn: () => api.get<Uncounted>("/shifts/uncounted", { warehouse_id: asked.branch }),
    enabled: till && asked.ready && (counts || can("finance") || can("reports:finance")),
  });
  if (!data?.count) return null;
  return (
    <p role="status" className={`flex items-start gap-2 rounded-xl border border-amber-500/40 bg-amber-500/5 px-4 py-2.5 text-xs text-amber-800 dark:bg-amber-500/10 dark:text-amber-300 ${className}`}>
      <AlertTriangle className="size-4 shrink-0" aria-hidden />
      <span>
        {tf((total ? LEFT_OUT : SAID)[countForm(data.count)], { amount: moneyIn(data.total, cur), n: data.count })}
        {counts && <>{" "}<Link to={tenantTo("/shifts")} state={{ viewShift: data.oldest }} className="font-bold whitespace-nowrap underline max-sm:-my-3.5 max-sm:inline-block max-sm:py-3.5">
          {t(data.count === 1 ? "عِدّ الدرج" : "عِدّ أقدمهم")}</Link></>}
      </span>
    </p>
  );
}
