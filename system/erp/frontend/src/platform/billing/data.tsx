import { useQuery } from "@tanstack/react-query";
import { Button } from "@/components/kit/button";
import { Skeleton } from "@/components/kit/skeleton";
import { api } from "@/lib/api";
import { planById, type PlanLimits } from "@/lib/plans";
import { LINE, PANEL } from "@app/framework/settings/SettingRow";
import { useErpText } from "@app/lib/erpStrings";
import { cn } from "@/lib/utils";
import "./strings";

export interface PlanPage {
  plan: string;
  ends_at: string | null;
  days_left: number | null;
  ended: "trial" | "paid" | null;
  used: PlanLimits;
  limits: PlanLimits;
  paid: { ref: string; on: string | null; plan: string; months: number; amount_egp: number }[];
}

export const planName = (id: string, en: boolean) => planById(id)?.short[en ? "en" : "ar"] ?? id;

/** One question for the page's three parts. */
export const usePlan = () => useQuery({ queryKey: ["billing", "plan"], queryFn: () => api.get<PlanPage>("/billing/plan"), staleTime: 60_000 });

/** While it's asked for, and when it can't be had. Only the page's first part says why. */
export function NotYet({ q, first }: { q: ReturnType<typeof usePlan>; first?: boolean }) {
  const { t } = useErpText();
  if (q.isPending) return <div className={cn(PANEL, LINE, "space-y-3 p-5")} aria-busy><Skeleton className="h-5 w-40" /><Skeleton className="h-4 w-64 max-w-full" /></div>;
  if (!first) return null;
  return (
    <div role="alert" className={cn(PANEL, LINE, "flex flex-wrap items-center justify-between gap-3 px-4 py-4 text-sm sm:px-5")}>
      <span>{t("مقدرناش نجيب باقتك.")}</span>
      <Button variant="outline" className="h-11 bg-card md:h-10" onClick={() => void q.refetch()}>{t("جرّب تاني")}</Button>
    </div>
  );
}
