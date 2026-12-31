/**
 * PAGE CONTRACT
 * Page: صحيفة اليوم / لوحة التحكم (/)
 * Archetype: Linear / Raycast Precision Terminal archetype with Arab merchant craft (دفتر اليوم الفاخر)
 * User: مدير الفرع يفتح النظام في بداية اليوم لمسح أرقام اليوم بثوانٍ واتخاذ القرار الفوري
 * Primary information: the acting role's widgets, in the order its dashboard lists them.
 *
 * The widgets come from /settings/screens (ADR-006 phase 5): modules declare them in their
 * manifest, the activity (or the role's own layout, set in the builder) arranges them, and only
 * those the role's permissions allow are listed. Each renders from its module's index.ts.
 */
import { Suspense } from "react";
import { Link } from "react-router-dom";
import { ArrowLeft, ArrowRight, LayoutDashboard } from "lucide-react";
import { ErrorBoundary } from "@/components/ErrorBoundary";
import { Button } from "@/components/kit/button";
import { Kbd } from "@/components/kit/kbd";
import { Skeleton } from "@/components/kit/skeleton";
import { longDate } from "@/lib/format";
import { cn } from "@/lib/utils";
import { useBranch } from "@app/components/AppShell";
import { useBranchView } from "@app/components/branchView";
import { FirstSteps } from "@app/platform/core/components/FirstSteps";
import { HomeInvoiceLimitNotice } from "@app/components/HomeInvoiceLimitNotice";
import { UncountedDrawers } from "@app/components/UncountedDrawers";
import { isPhoneRow, waitingLine, widgetComponent } from "@app/framework/registry";
import { useStarts } from "@app/lib/selling";
import { useErpText } from "@app/lib/erpStrings";
import { menuLabel, useRoleScreens, type DashboardWidget } from "@app/lib/nav";
import { useTenantNav } from "@app/lib/tenant";
import "./homeStrings";

const SPAN: Record<string, string> = {
  s: "col-span-1",
  m: "col-span-1 sm:col-span-2",
  l: "col-span-1 sm:col-span-2 lg:col-span-4",
};

function WidgetFrame({ widget, row }: { widget: DashboardWidget; row?: boolean }) {
  const { t, tf, en } = useErpText();
  const Widget = widgetComponent(widget.id);
  const span = SPAN[widget.size ?? "s"] ?? SPAN.s;
  const height = cn(widget.size === "s" || !widget.size ? "h-32" : "h-64", row && "max-sm:h-13 max-sm:rounded-none max-sm:border-0 max-sm:shadow-none");
  const unavailable = (
    <div className={cn("precision-surface flex items-center justify-center rounded-xl p-4 text-xs text-muted-foreground", height)}>
      {en ? t("تعذر عرض هذا المؤشر") : tf("تعذر عرض «{widget}»", { widget: widget.label })}
    </div>
  );
  return (
    <div className={span} data-widget={widget.id}>
      {Widget ? (
        <ErrorBoundary fallback={unavailable}>
          <Suspense fallback={<Skeleton className={cn("w-full rounded-xl", height)} />}>
            <Widget />
          </Suspense>
        </ErrorBoundary>
      ) : (
        unavailable
      )}
    </div>
  );
}

const moduleOf = (w: DashboardWidget) => w.id.split(".")[0];

/** The widgets in the layout's order, with a module's neighbouring phone rows together. */
function inCards(widgets: DashboardWidget[]): DashboardWidget[][] {
  const cards: DashboardWidget[][] = [];
  for (const w of widgets) {
    const last = cards.at(-1);
    if (last && isPhoneRow(w.id) && isPhoneRow(last[0].id) && moduleOf(w) === moduleOf(last[0])) last.push(w);
    else cards.push([w]);
  }
  return cards;
}

export default function DashboardPage() {
  const { t, tf, en, locale, lang } = useErpText();
  const { name: branch, asked } = useBranchView();
  const { branchId } = useBranch();
  const { tenantTo } = useTenantNav();
  const screens = useRoleScreens();
  const widgets = screens.data?.dashboard ?? [];
  const home = screens.data?.home;
  const homeScreen = home && home !== "/" && home !== "/pos" ? screens.data?.screens.find((s) => s.path === home) : undefined;
  const Waiting = homeScreen && waitingLine(homeScreen.id);
  const starts = useStarts(branchId);
  const sell = starts.find((s) => s.sells);
  const others = starts.filter((s) => s !== sell);

  return (
    <div className="flex flex-col gap-6 max-sm:[&_[data-slot=button]]:h-11">
      {/* ── Precision Masthead ── */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border/80 pb-4">
        <div className="flex items-center gap-2">
          <span className="flex size-2 rounded-full bg-emerald-500 animate-pulse" aria-hidden />
          <h1 className="text-sm font-extrabold tracking-tight text-foreground">
            {t("دفتر اليوم")} · <span lang={lang(branch)}>{branch}</span>
          </h1>
          <span className="text-xs text-muted-foreground">({longDate(new Date())})</span>
        </div>

        {/* One main button: where whoever sells does it, else the first thing the role starts. */}
        {starts.length > 0 && (
          <div className="flex flex-wrap items-center gap-2">
            {others.map((s, i) => (
              <Button key={s.to} nativeButton={false} render={<Link to={tenantTo(s.to)} />} size="sm" variant={sell || i ? "outline" : "default"} className="font-bold text-xs shadow-xs gap-1.5">
                <s.icon data-icon="inline-start" className="size-3.5" />
                <span>{en ? s.label_en : s.label}</span>
              </Button>
            ))}
            {sell && (
              <Button nativeButton={false} render={<Link to={tenantTo(sell.to)} />} size="sm" className="font-bold text-xs shadow-xs gap-1.5">
                <sell.icon data-icon="inline-start" className="size-3.5" />
                <span>{en ? sell.label_en : sell.label}</span>
                <Kbd className="ms-1 border-transparent bg-primary-foreground/20 text-primary-foreground shadow-none dark:border-transparent dark:bg-primary-foreground/20 dark:shadow-none">F2</Kbd>
              </Button>
            )}
          </div>
        )}
      </div>

      <HomeInvoiceLimitNotice />
      <UncountedDrawers asked={asked} />
      <FirstSteps />

      {/* ── The role's main screen, and what waits there when its module says: not when that is only the button above ── */}
      {homeScreen && (Waiting || !starts.some((s) => s.screen === homeScreen.id)) && (
        <div className="flex flex-col items-start justify-between gap-4 rounded-2xl border border-primary/30 bg-primary/[0.05] p-4 shadow-xs sm:p-5 md:flex-row md:items-center">
          <div className="min-w-0 space-y-1">
            <h2 className="truncate text-sm font-extrabold text-foreground sm:text-base">{menuLabel(homeScreen, locale)}</h2>
            {Waiting && (
              <p className="m-0 min-h-5 text-sm text-muted-foreground">
                <ErrorBoundary fallback={null}><Suspense fallback={null}><Waiting /></Suspense></ErrorBoundary>
              </p>
            )}
          </div>
          <Button nativeButton={false} render={<Link to={tenantTo(homeScreen.path)} />} size="sm" variant={starts.length ? "outline" : "default"} className="h-9 w-full gap-2 px-4 text-xs font-bold shadow-xs md:w-auto">
            <span>{tf("فتح {screen}", { screen: menuLabel(homeScreen, locale) })}</span>
            {en ? <ArrowRight className="size-3.5" /> : <ArrowLeft className="size-3.5" />}
          </Button>
        </div>
      )}

      {/* ── The role's widgets ── */}
      {screens.isLoading ? (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4" aria-busy="true" aria-label={t("جارٍ تحميل اللوحة")}>
          {Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-32 rounded-xl" />)}
        </div>
      ) : screens.isError ? (
        <div className="precision-surface flex flex-col items-center gap-3 rounded-2xl p-8 text-center">
          <p className="text-sm text-destructive-ink">{t("تعذر تحميل لوحة التحكم.")}</p>
          <Button variant="outline" size="sm" onClick={() => screens.refetch()}>{t("إعادة المحاولة")}</Button>
        </div>
      ) : widgets.length === 0 ? (
        <div className="precision-surface flex flex-col items-center gap-2 rounded-2xl p-8 text-center">
          <LayoutDashboard className="size-6 text-muted-foreground" />
          <p className="text-sm font-bold text-foreground">{t("لا توجد مؤشرات لدورك")}</p>
          <p className="text-xs text-muted-foreground">{t("استخدم القائمة للوصول إلى شاشاتك، أو اطلب من المالك إضافة مؤشرات إلى لوحة دورك.")}</p>
        </div>
      ) : (
        <section aria-label={t("المؤشرات")} className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {inCards(widgets).map((card) => isPhoneRow(card[0].id) ? (
            <div key={card[0].id} className="max-sm:divide-y max-sm:divide-border max-sm:overflow-hidden max-sm:rounded-xl max-sm:border max-sm:border-border max-sm:bg-card max-sm:shadow-xs sm:contents">
              {card.map((w) => <WidgetFrame key={w.id} widget={w} row />)}
            </div>
          ) : <WidgetFrame key={card[0].id} widget={card[0]} />)}
        </section>
      )}
    </div>
  );
}
