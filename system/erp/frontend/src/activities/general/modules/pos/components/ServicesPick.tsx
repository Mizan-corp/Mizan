// The shop's services at the till: a list of their own, as nobody scans a cleaning. Shown where the shop has any.
import { Wrench } from "lucide-react";
import { ErrorBox } from "@/components/ui";
import { useErpText } from "@app/lib/erpStrings";
import { hasPrice, listedPrice } from "../lib";
import type { Till } from "../hooks/useTill";
import "../posStrings";
import { Amount } from "./Amount";

type Shown = Pick<Till, "services" | "sellsServices" | "setServicesOpen">;

export function ServicesButton({ till, className }: { till: Shown; className: string }) {
  const { t } = useErpText();
  if (!till.sellsServices) return null;
  return (
    <button type="button" onClick={() => { void till.services.refetch(); till.setServicesOpen(true); }} className={`flex shrink-0 items-center gap-2 ${className}`}>
      <Wrench className="size-4.5" aria-hidden />{t("الخدمات")}
    </button>
  );
}

/** One press adds a service, or asks what one that starts from its price costs this time. */
export function ServicesPick({ till }: { till: Shown & Pick<Till, "mode" | "pick"> }) {
  const { t } = useErpText();
  const { services, mode } = till;
  if (services.isError && !services.data) return <ErrorBox message={(services.error as Error).message} onRetry={() => services.refetch()} />;
  return (
    <ul className="-mx-2 flex flex-col">
      {services.data?.map((p) => (
        <li key={p.id} className="border-b border-line last:border-b-0">
          <button type="button" onClick={() => { till.setServicesOpen(false); till.pick(p); }}
            className="flex min-h-13 w-full items-center gap-4 rounded-lg px-3 py-2 text-start hover:bg-primary/8 focus-visible:ring-[3px] focus-visible:ring-ring/40">
            <b className="min-w-0 flex-1 font-semibold break-words"><bdi>{p.name}</bdi></b>
            {hasPrice(p, mode) ? <span className="flex items-baseline gap-1.5">{p.price_from && <span className="text-sm text-muted-foreground">{t("تبدأ من")}</span>}<Amount v={listedPrice(p, mode)} className="text-lg" /></span>
              : <span className="text-sm font-semibold text-warning-ink">{t("من غير سعر")}</span>}
          </button>
        </li>
      ))}
    </ul>
  );
}
