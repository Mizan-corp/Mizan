// The inventory screens' header: the title and the module's own tabs (shown by permission).
import { useLayoutEffect, useRef, type ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";
import { ArrowLeftRight, Boxes, ClipboardCheck, FolderTree, Layers, Package, SlidersHorizontal, Warehouse } from "lucide-react";
import { cn } from "@/lib/utils";
import { useAuth } from "@/stores/auth";
import { useTenantNav } from "@app/lib/tenant";
import { useErpText } from "@app/lib/erpStrings";
import { useWarehouses } from "../api";
import "../inventoryStrings";

const TABS = [
  { path: "/inventory", label: "الأرصدة والتقييم", icon: Boxes, perm: "inventory" },
  { path: "/products", label: "الأصناف", icon: Package, perm: "inventory" },
  { path: "/inventory/stocktakes", label: "الجرد", icon: ClipboardCheck, perm: "inventory:count|inventory:approve_count" },
  { path: "/inventory/categories", label: "التصنيفات", icon: FolderTree, perm: "inventory" },
  { path: "/inventory/transfers", label: "التحويلات", icon: ArrowLeftRight, perm: "operations:receive|operations|inventory|operations:approve", places: true },
  { path: "/inventory/adjustments", label: "التسويات", icon: SlidersHorizontal, perm: "inventory" },
  { path: "/inventory/collections", label: "المجموعات", icon: Layers, perm: "inventory" },
  { path: "/settings/branches", label: "الفروع والمخازن", icon: Warehouse, perm: "settings" },
];

/** `tabs="desk"`: a screen used standing up with a phone starts with its own work, not the tabs. */
export function InventoryHeader({ title, subtitle, actions, tabs }: { title: string; subtitle: ReactNode; actions?: ReactNode; tabs?: "desk" }) {
  const can = useAuth((s) => s.can);
  const { t } = useErpText();
  const { tenantTo } = useTenantNav();
  const location = useLocation();
  const several = (useWarehouses().data?.length ?? 0) > 1;
  // On a phone the tabs are one row that scrolls: start with the open one in sight.
  const open = useRef<HTMLAnchorElement>(null);
  useLayoutEffect(() => { open.current?.scrollIntoView?.({ block: "nearest", inline: "center" }); }, []);
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold tracking-tight sm:text-2xl">{title}</h1>
          <p className="mt-0.5 text-xs text-muted">{subtitle}</p>
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
      <nav className={cn("no-print flex flex-wrap gap-2 max-md:-mx-4 max-md:flex-nowrap max-md:gap-5 max-md:overflow-x-auto max-md:border-b max-md:border-border max-md:px-4 max-md:[scrollbar-width:none]", tabs === "desk" && "max-md:hidden")} aria-label={t("أقسام المخزون")}>
        {TABS.filter((tab) => can(tab.perm) && (several || !tab.places)).map((tab) => {
          const Icon = tab.icon;
          const active = location.pathname.endsWith(tab.path);
          return (
            <Link
              key={tab.path}
              ref={active ? open : undefined}
              to={tenantTo(tab.path)}
              aria-current={active ? "page" : undefined}
              className={`flex items-center gap-2 rounded-xl px-4 py-2 text-xs font-bold transition-all max-md:h-11 max-md:shrink-0 max-md:rounded-none max-md:border-0 max-md:border-b-2 max-md:bg-transparent max-md:px-0 max-md:text-sm max-md:font-medium max-md:shadow-none ${
                active ? "bg-primary text-primary-foreground shadow-sm shadow-primary/25 max-md:border-foreground max-md:text-foreground" : "border border-line/80 bg-card text-muted hover:bg-elevated hover:text-ink max-md:border-transparent"
              }`}
            >
              <Icon className="size-4 max-md:hidden" />
              {t(tab.label)}
            </Link>
          );
        })}
      </nav>
    </div>
  );
}
