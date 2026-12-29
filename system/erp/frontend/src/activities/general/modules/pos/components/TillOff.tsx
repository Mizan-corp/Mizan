// The till's pages while the shop has the module off. Nothing is sold, but money isn't hidden behind it: the sales saved
// on this device are still here with why they wait, and a shift that was open is still counted and closed.
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, Lock } from "lucide-react";
import { Button } from "@/components/kit/button";
import { api } from "@/lib/api";
import { useAuth } from "@/stores/auth";
import { ModuleOff } from "@app/components/ModuleOff";
import { PageSpinner } from "@app/components/PageSpinner";
import { useErpText } from "@app/lib/erpStrings";
import { useSaleQueue } from "@app/lib/saleSync";
import { TenantLink } from "@app/lib/tenant";
import ShiftsPage from "../screens/ShiftsPage";
import { SavedSalesDialog } from "./SavedSales";
import "../posStrings";

/** Whether a shift this person can count is open, in any branch they reach. */
function useOpenShifts() {
  const may = useAuth((s) => s.can)("shifts|shifts:own");
  const open = useQuery({
    queryKey: ["shifts", "open"],
    queryFn: () => api.get<{ id: string }[]>("/shifts", { open_only: "true", limit: 1 }),
    enabled: may,
    retry: false,
  });
  return { waiting: may && open.isPending, any: !!open.data?.length };
}

/** /pos */
export function TillOff() {
  const { t, tf } = useErpText();
  const { mine, others } = useSaleQueue();
  const { any } = useOpenShifts();
  const [list, setList] = useState(false);
  const saved = mine.length + others.length;
  if (!saved && !any) return <ModuleOff />;
  return (
    <ModuleOff>
      {saved > 0 && (
        <>
          <p role="status" className="text-sm leading-7">
            {tf("على الجهاز ده فواتير محفوظة لسه ما اتبعتتش ({n}). اللي اتباع منها قبل ما نقطة البيع تتقفل بيتبعت لوحده.", { n: saved })}
          </p>
          <Button className="h-11 max-sm:w-full" onClick={() => setList(true)}>{t("شوف الفواتير المحفوظة")}</Button>
          <SavedSalesDialog open={list} onClose={() => setList(false)} />
        </>
      )}
      {any && (
        <Button variant={saved ? "outline" : "default"} nativeButton={false} render={<TenantLink to="/shifts" />} className="h-11 max-sm:w-full">
          {t("اقفل الوردية")}
        </Button>
      )}
    </ModuleOff>
  );
}

/** /shifts: the page itself while there is something to count or to send. */
export function ShiftsOff() {
  const saved = useSaleQueue().mine.length;
  const { waiting, any } = useOpenShifts();
  const { t } = useErpText();
  if (waiting && !saved) return <PageSpinner />;
  if (!saved && !any) return <ModuleOff />;
  return (
    <>
      <p role="status" className="mb-4 flex items-start gap-2 rounded-lg border border-warning/40 bg-warning/5 p-3 text-sm leading-6">
        <Lock className="mt-1 size-4 shrink-0 text-warning-ink" aria-hidden />
        {t(saved ? "نقطة البيع مقفولة. الوردية هنا للفواتير المحفوظة على الجهاز ده بس، وبعدها اقفلها." : "نقطة البيع مقفولة. اقفل الوردية المفتوحة، ومش هتتفتح غيرها.")}
      </p>
      <ShiftsPage />
    </>
  );
}

/** In the window that turns the till off: what only this device knows. */
export function SavedHere() {
  const { tf } = useErpText();
  const { mine, others } = useSaleQueue();
  const saved = mine.length + others.length;
  if (!saved) return null;
  return (
    <p role="alert" className="flex gap-2 rounded-lg border border-warning/40 bg-warning/5 p-3">
      <AlertTriangle size={18} className="mt-0.5 shrink-0 text-warning-ink" aria-hidden />
      {tf("على الجهاز ده فواتير لسه ما اتبعتتش ({n}).", { n: saved })}
    </p>
  );
}
