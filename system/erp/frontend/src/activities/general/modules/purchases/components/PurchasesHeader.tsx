// The purchases screens' header: the title and the module's own tabs.
import { useLayoutEffect, useRef, type ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";
import { History, Lightbulb, Truck } from "lucide-react";
import { useAuth } from "@/stores/auth";
import { useErpText } from "@app/lib/erpStrings";
import { useTenantNav } from "@app/lib/tenant";
import "../purchasesStrings";

const TABS = [
  { path: "/purchases", label: "أوامر الشراء", icon: Truck },
  { path: "/purchases/suggestions", label: "اقتراحات الشراء", icon: Lightbulb },
  { path: "/purchases/price-history", label: "سجل أسعار الشراء", icon: History },
];

export function PurchasesHeader({ title, subtitle, actions }: { title: ReactNode; subtitle: string; actions?: ReactNode }) {
  const can = useAuth((s) => s.can);
  const { t } = useErpText();
  const { tenantTo } = useTenantNav();
  const location = useLocation();
  // On a phone the tabs are one row that scrolls: start with the open one in sight.
  const open = useRef<HTMLAnchorElement>(null);
  useLayoutEffect(() => { open.current?.scrollIntoView?.({ block: "nearest", inline: "center" }); }, []);
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold tracking-tight sm:text-2xl">{title}</h1>
          <p className="mt-0.5 text-xs text-muted max-md:hidden">{subtitle}</p>
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2 max-md:[&_button]:min-h-11">{actions}</div>}
      </div>
      {can("purchases|finance") && (
        <nav className="no-print flex flex-wrap gap-2 max-md:-mx-4 max-md:flex-nowrap max-md:gap-5 max-md:overflow-x-auto max-md:border-b max-md:border-border max-md:px-4 max-md:[scrollbar-width:none]" aria-label={t("أقسام المشتريات")}>
          {TABS.map((tab) => {
            const Icon = tab.icon;
            const active = location.pathname.endsWith(tab.path);
            return (
              <Link key={tab.path} ref={active ? open : undefined} to={tenantTo(tab.path)} aria-current={active ? "page" : undefined}
                    className={`flex items-center gap-2 rounded-xl px-4 py-2 text-xs font-bold transition-all max-md:h-11 max-md:shrink-0 max-md:rounded-none max-md:border-0 max-md:border-b-2 max-md:bg-transparent max-md:px-0 max-md:text-sm max-md:font-medium max-md:shadow-none ${
                      active ? "bg-primary text-primary-foreground shadow-sm shadow-primary/25 max-md:border-foreground max-md:text-foreground" : "border border-line/80 bg-card text-muted hover:bg-elevated hover:text-ink max-md:border-transparent"
                    }`}>
                <Icon className="size-4 max-md:hidden" />
                {t(tab.label)}
              </Link>
            );
          })}
        </nav>
      )}
    </div>
  );
}
