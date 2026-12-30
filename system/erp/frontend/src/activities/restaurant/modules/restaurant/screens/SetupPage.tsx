// Setting the restaurant up, on the first day and after it: the menu, the tables, and who prepares what. Each part saves
// by itself. Until every part says what it has to, the foot leads to the next one.
import { useCallback, useRef, useState } from "react";
import { Navigate, useNavigate, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Check } from "lucide-react";
import { Skeleton } from "@/components/kit/skeleton";
import { Button, ConfirmDialog, ErrorBox } from "@/components/ui";
import { cn } from "@/lib/utils";
import { useBranch } from "@app/components/AppShell";
import { useErpText } from "@app/lib/erpStrings";
import { useFeature, useRoleScreens } from "@app/lib/nav";
import { useTenantNav } from "@app/lib/tenant";
import { DishPanel } from "../components/DishPanel";
import { MenuTab } from "../components/MenuTab";
import { StationPanel, StationsTab, withFirst } from "../components/StationsTab";
import { type TablePick, TablesSide, TablesTab } from "../components/TablesTab";
import { Idle } from "../components/setupParts";
import { keys, setupApi } from "../setupApi";
import "../restaurantStrings";

type Part = "menu" | "tables" | "stations";

function Setup({ part, parts, branch, branchName, more }: { part: Part; parts: Part[]; branch: string; branchName: string | null; more: boolean }) {
  const { t, tf } = useErpText();
  const navigate = useNavigate();
  const { tenantTo } = useTenantNav();
  const [pick, setPick] = useState<TablePick | string | null>(null);
  const [hallId, setHallId] = useState<string | null>(null);
  const dirty = useRef(false);
  const onDirty = useCallback((is: boolean) => { dirty.current = is; }, []);
  const [leaving, setLeaving] = useState<(() => void) | null>(null);
  /** Go on, once what is written in the panel is saved or given up. */
  const leave = (then: () => void) => { if (dirty.current) setLeaving(() => then); else then(); };

  const menu = useQuery({ queryKey: keys.menu(branch), queryFn: () => setupApi.menu(branch) });
  const floor = useQuery({ queryKey: keys.halls(branch), queryFn: () => setupApi.halls(branch), enabled: parts.includes("tables") });
  const kitchen = useQuery({ queryKey: keys.stations(branch), queryFn: () => setupApi.stations(branch) });
  const failed = [menu, floor, kitchen].find((q) => q.isError);
  if (failed) return <ErrorBox message={(failed.error as Error).message} onRetry={() => { void menu.refetch(); void kitchen.refetch(); if (parts.includes("tables")) void floor.refetch(); }} />;
  if (!menu.data || !kitchen.data || (parts.includes("tables") && !floor.data)) return <Skeleton className="h-96 w-full rounded-xl" />;

  const halls = floor.data?.halls ?? [];
  const hall = halls.find((h) => h.id === hallId) ?? halls[0];
  const stations = withFirst(kitchen.data.stations, t("المطبخ"));
  const names: Record<Part, string> = { menu: t("المنيو"), tables: t("الترابيزات"), stations: t("أماكن التجهيز") };
  const done: Record<Part, boolean> = { menu: menu.data.dishes.some((d) => d.price != null), tables: halls.some((h) => h.tables.length > 0), stations: stations.every((s) => s.how) };
  const need: Record<Part, string> = { menu: "اكتب صنف واحد بسعره عشان تكمّل", tables: "اعمل ترابيزاتك عشان تكمّل", stations: "اختار الطلبات توصل المطبخ إزاي" };
  const about: Record<Part, string> = { menu: "«خلص» وأماكن التجهيز هنا بتخص {branch} بس.", tables: "ترابيزات {branch}.", stations: "أماكن التجهيز في {branch}." };
  const next = parts[parts.indexOf(part) + 1];
  const setting = parts.some((p) => !done[p]);
  const go = (to: Part) => leave(() => { setPick(null); navigate(tenantTo(`/restaurant/setup/${to}`)); });
  const close = () => leave(() => setPick(null));

  const dish = part === "menu" && typeof pick === "string" ? menu.data.dishes.find((d) => d.id === pick) : undefined;
  const station = part === "stations" && typeof pick === "string" ? stations.find((s) => s.id === pick) : undefined;
  const panel = { onDirty, onClose: close };
  const side = part === "menu" ? dish && <DishPanel key={dish.id} dish={dish} menu={menu.data} stations={kitchen.data.stations} branch={branch} branchName={branchName} {...panel} />
    : part === "tables" ? pick && hall && <TablesSide pick={pick as TablePick} hall={hall} halls={halls} branch={branch} onHall={setHallId} {...panel} />
    : (station || pick === "new") && <StationPanel key={String(pick)} station={station ?? null} stations={stations} menu={menu.data} branch={branch} {...panel} />;
  // The only place: how orders reach it is all there is to choose, so it is open beside the list already.
  const only = part === "stations" && !side && stations.length === 1 && <StationPanel key={`${stations[0].name} ${stations[0].how}`} station={stations[0]} stations={stations} menu={menu.data} branch={branch} {...panel} />;
  const idle = part === "menu" ? menu.data.dishes.length > 0 && "دوس على صنف تغيّر سعره، أو تضيف له أحجام وإضافات."
    : part === "tables" ? hall && "دوس على ترابيزة تغيّر اسمها أو كراسيها أو مكانها." : "دوس على مكان تشوف بيجهز إيه، والطلبات بتوصله إزاي.";

  return (
    <div className={cn("grid items-start gap-4", (side || idle) && "lg:grid-cols-[minmax(0,1fr)_24rem]")}>
      <section className={cn("min-w-0 rounded-xl border border-border bg-card", side && "max-lg:hidden")}>
        <nav aria-label={t("تجهيز المطعم")} className="flex gap-1 overflow-x-auto border-b border-border p-2">
          {parts.map((p) => (
            <button key={p} type="button" aria-current={p === part ? "page" : undefined} onClick={() => { if (p !== part) go(p); }}
                    className={cn("flex h-11 shrink-0 items-center gap-1.5 rounded-lg px-4 font-medium outline-none focus-visible:ring-[3px] focus-visible:ring-ring/40 max-sm:px-3", p === part ? "bg-foreground text-background" : "text-muted-foreground hover:bg-accent")}>
              {names[p]}{setting && done[p] && <Check className="size-4" aria-hidden />}
            </button>
          ))}
        </nav>
        {branchName && <p className="border-b border-border px-4 py-2 text-sm text-muted-foreground">{tf(about[part], { branch: branchName })}</p>}
        {part === "menu" ? <MenuTab menu={menu.data} picked={dish?.id ?? null} onPick={(id) => leave(() => setPick(id))} />
          : part === "tables" ? <TablesTab halls={halls} branch={branch} hall={hall} pick={pick as TablePick | null} onHall={(id) => leave(() => { setPick(null); setHallId(id); })} onPick={(p) => leave(() => setPick(p))} />
          : <StationsTab stations={stations} menu={menu.data} more={more} picked={station?.id ?? null} onPick={(id) => leave(() => setPick(id))} />}
        {setting && (next || !done[part]) && (
          <div className="flex items-center gap-3 border-t border-border p-3 max-sm:flex-col max-sm:items-stretch lg:px-4">
            <p className="flex-1 text-sm text-muted-foreground empty:hidden">{!done[part] && t(need[part])}</p>
            {next && <Button type="button" className="h-12 px-6 text-base" disabled={!done[part]} onClick={() => go(next)}>{tf("اللي بعده: {next}", { next: names[next] })}</Button>}
          </div>
        )}
      </section>
      {side || (only && <div className="max-lg:hidden">{only}</div>) || (idle && <Idle>{t(idle)}</Idle>)}
      <ConfirmDialog open={!!leaving} onClose={() => setLeaving(null)} title={t("تسيب التعديلات؟")} message={t("لسه ما حفظتش اللي غيّرته.")} confirmLabel={t("سيبها")}
                     onConfirm={() => { dirty.current = false; leaving?.(); setLeaving(null); }} />
    </div>
  );
}

export default function SetupPage() {
  const { t } = useErpText();
  const { part } = useParams();
  const { tenantTo } = useTenantNav();
  const { branchId, branchName, warehouses, noBranch } = useBranch();
  const screens = useRoleScreens();
  const tables = useFeature("restaurant.tables", branchId);
  const more = useFeature("restaurant.stations", branchId);
  const parts: Part[] = tables ? ["menu", "tables", "stations"] : ["menu", "stations"];
  if (noBranch) return <ErrorBox message={t("محدش حدد لك فرع. اطلبه من المدير.")} />;
  if (!branchId || screens.isPending) return <Skeleton className="h-96 w-full rounded-xl" />;
  if (!parts.includes(part as Part)) return <Navigate to={tenantTo("/restaurant/setup/menu")} replace />;
  return <Setup key={branchId} part={part as Part} parts={parts} branch={branchId} branchName={warehouses.length > 1 ? branchName : null} more={more} />;
}
