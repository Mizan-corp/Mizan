import { Suspense, useEffect, useRef, useState } from "react";
import { Link, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Building2,
  Clock,
  LogOut,
  Briefcase,
  Menu,
  Search,
  Settings,
  ShieldCheck,
  Blocks,
  Palette,
  ChevronDown,
  Volume2,
  VolumeX,
  Globe,
} from "lucide-react";
import { api, signOutSession } from "@/lib/api";
import { iconFor, menuLabel, useRoleScreens } from "@app/lib/nav";
import { REMEMBERED, remembered } from "@app/lib/connection";
import { forgetAnswers } from "@app/lib/deviceStore";
import { useWaiting } from "@app/lib/waiting";
import { WaitingCount } from "@app/components/WaitingCount";
import { useErpText } from "@app/lib/erpStrings";
import { SaleSync, shiftHere } from "@app/lib/saleSync";
import "./shellStrings";
import { HOST_WORKSPACE } from "@app/lib/tenant";
import { IS_ON_PREMISE } from "@app/lib/deployment";
import { appUrl } from "@/lib/urls";
import { SECTOR_BADGES } from "@/lib/plans";
import { cn } from "@/lib/utils";
import { type RoleRef, useAuth } from "@/stores/auth";
import { useModulesStore } from "@app/stores/modules";
import { useI18nStore } from "@/i18n";
import { businessName } from "@/lib/businessName";
import { MizanAppLauncher } from "@app/components/MizanAppLauncher";
import { WorkspaceMark } from "@/components/WorkspaceMark";
import { Avatar, AvatarFallback } from "@/components/kit/avatar";
import { Badge } from "@/components/kit/badge";
import { Button } from "@/components/kit/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "@/components/kit/dropdown-menu";
import { Sheet, SheetContent, SheetTitle } from "@/components/kit/sheet";
import { PageTransition } from "@/components/motion";
import { dateTime, dayMonth } from "@/lib/format";
import { CommandPalette, TrialBanner, useHotkeySearch } from "@app/components/shell-parts";
import { OnPremLicenceBanner } from "@app/components/OnPremLicenceBanner";
import { PageSpinner } from "@app/components/PageSpinner";
import { useUiStore } from "@/stores/ui";
import { CLASSIC_SHELL, SHELL_VARIANTS } from "@app/framework/shellVariants";
import { SettingsBar, SettingsNav } from "@app/framework/settings/SettingsNav";
import { sound } from "@/lib/sound";
import { Kbd } from "@/components/kit/kbd";
import { AppearanceSettingsModal } from "@app/components/AppearanceSettingsModal";
import { NotificationCenter } from "@app/components/NotificationCenter";
import { useTenantNav } from "@app/lib/tenant";

interface Warehouse {
  id: string;
  name: string;
  kind?: string;
  /** The user works there: assigned to it, or reaches every branch. */
  mine?: boolean;
}

/** The branch this device works in, among those the user works in. `noBranch`: they have none yet
 * (#171), and `total` tells whether the workspace has any. */
export function useBranch() {
  const user = useAuth((s) => s.user);
  const { t } = useErpText();
  const { data, error, refetch } = useQuery<Warehouse[]>({
    queryKey: ["warehouses"],
    queryFn: () => remembered<Warehouse[]>("/stock/warehouses"),
    staleTime: 5 * 60_000,
    ...REMEMBERED,
  });
  const [branchId, setBranchState] = useState<string | null>(() => localStorage.getItem("mizan.branch") ?? localStorage.getItem("vendora.branch"));

  useEffect(() => {
    const handleStorage = () => {
      const stored = localStorage.getItem("mizan.branch") ?? localStorage.getItem("vendora.branch");
      if (stored) setBranchState(stored);
    };
    window.addEventListener("storage", handleStorage);
    window.addEventListener("mizan-branch-changed", handleStorage);
    return () => {
      window.removeEventListener("storage", handleStorage);
      window.removeEventListener("mizan-branch-changed", handleStorage);
    };
  }, []);

  const setBranchId = (id: string | null) => {
    if (id) {
      localStorage.setItem("mizan.branch", id);
      localStorage.setItem("vendora.branch", id);
    } else {
      localStorage.removeItem("mizan.branch");
      localStorage.removeItem("vendora.branch");
    }
    setBranchState(id);
    window.dispatchEvent(new Event("mizan-branch-changed"));
  };

  const mine = data?.filter((w) => w.mine !== false);
  const current = mine?.find((w) => w.id === branchId) ?? mine?.find((w) => w.id === user?.default_warehouse_id) ?? mine?.[0];
  const noBranch = !!mine && !mine.length;
  return {
    warehouses: mine ?? [], branchId: current?.id ?? null, branchName: current?.name ?? (noBranch ? t("بدون فرع") : "…"),
    setBranchId, noBranch, total: data?.length ?? 0, branchError: data ? null : error, reloadBranches: refetch,
  };
}

/* ── 1. Classic Full Sidebar (Tree View) ── */
function AppSidebar({ onNavigate }: { onNavigate?: () => void }) {
  const { can, tenant } = useAuth();
  const { locale, t, tf } = useErpText();
  // The name the owner wrote, in this shell's language, ahead of the tenant record.
  const brand = businessName(tenant?.login_config, tenant?.name, locale === "ar");
  const { activePreset, presets } = useModulesStore();
  const { tenantTo, isPathActive } = useTenantNav();
  const currentPreset = presets.find((p) => p.id === activePreset);
  // The trial's end date, or "" when the workspace has none: /tenants/resolve doesn't send it, and an
  // unreadable date would throw in Intl.
  const trialEnd = tenant?.trial_ends_at ? new Date(tenant.trial_ends_at) : null;
  const tenantTrialEnds = trialEnd && !Number.isNaN(trialEnd.getTime())
    ? dayMonth(trialEnd)
    : "";

  const sectorBadge = tenant?.sector ? SECTOR_BADGES[tenant.sector] : null;
  // The role's menu and home (ADR-006 phase 5): built by the backend from what modules declare.
  const screens = useRoleScreens();
  const groups = screens.data?.menu ?? [];
  const waiting = useWaiting(groups);
  const home = screens.data?.home;
  const inMenu = (path: string) => groups.some((g) => g.items.some((i) => i.path === path));
  const featured = home && home !== "/" && !inMenu(home) ? screens.data?.screens.find((x) => x.path === home) ?? null : null;
  const FeaturedIcon = iconFor(featured?.icon);

  return (
    <div className="flex h-full flex-col bg-sidebar text-sidebar-foreground border-e border-sidebar-border">
      <Link
        to={tenantTo("/")}
        onClick={onNavigate}
        className="flex h-16 items-center gap-3 border-b border-sidebar-border px-5 transition hover:bg-sidebar-accent/50"
      >
        <WorkspaceMark name={brand} logoUrl={tenant?.logo_url} size="md" tone="rail" />
        <div className="flex flex-col leading-tight min-w-0">
          <div className="flex items-center gap-1.5">
            <span className="font-bold truncate max-w-[125px]">{brand || t("مساحة العمل")}</span>
            {sectorBadge ? (
              <span className="rounded-full bg-chip px-2 py-0.5 text-[12px] font-bold text-chip-foreground shrink-0">
                {t(sectorBadge.split(" ")[0])}
              </span>
            ) : currentPreset ? (
              <span className="rounded-full bg-chip px-2 py-0.5 text-[12px] font-bold text-chip-foreground shrink-0">
                {t(currentPreset.name.split(" ")[0])}
              </span>
            ) : null}
          </div>
          <span className="truncate text-xs text-sidebar-foreground/60">{tenant?.slug ? (HOST_WORKSPACE ? window.location.host : `/${tenant.slug}`) : t("مساحة العمل")}</span>
        </div>
      </Link>
      <nav aria-label={t("القائمة الرئيسية")} className="flex-1 overflow-y-auto px-3 py-4">
        <div className="flex flex-col gap-4">
          {/* Sector Highlight Banner if vertical business */}
          {screens.isLoading && (
            <div className="flex flex-col gap-2 px-3" aria-busy="true" aria-label={t("جارٍ تحميل القائمة")}>
              {Array.from({ length: 8 }).map((_, i) => <div key={i} className="h-7 animate-pulse rounded-md bg-sidebar-accent/50" />)}
            </div>
          )}
          {featured && (
            <div className="rounded-xl border border-primary/30 bg-primary/5 p-2 shadow-xs mb-1">
              <div className="flex items-center justify-between pb-1 px-1">
                <span className="text-[10px] font-bold text-primary flex items-center gap-1">
                  <span>{t("منظومة النشاط التخصصية")}</span>
                </span>
                <span className="rounded-full bg-chip px-2 py-0.5 text-[12px] font-bold text-chip-foreground">
                  {t(sectorBadge ? sectorBadge.split(" ")[0] : "مخصصة")} ✓
                </span>
              </div>
              <Link
                to={tenantTo(featured.path)}
                onClick={onNavigate}
                className={cn(
                  "flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-xs font-bold transition-all",
                  isPathActive(featured.path)
                    ? "bg-primary text-primary-foreground shadow-sm"
                    : "bg-sidebar-accent/80 hover:bg-sidebar-accent text-sidebar-foreground border border-sidebar-border/40"
                )}
              >
                <FeaturedIcon className={cn("size-4 shrink-0", isPathActive(featured.path) ? "text-primary-foreground" : "text-primary")} />
                <span className="truncate">{menuLabel(featured, locale)}</span>
              </Link>
            </div>
          )}

          {groups.map((group) => (
            <div key={group.id} className="flex flex-col gap-1">
              <p className="px-3 pb-1 text-[11px] font-medium text-sidebar-foreground/50">{menuLabel(group, locale)}</p>
              <div className="flex flex-col gap-4">
              {group.items.map((item) => {
                const active = isPathActive(item.path);
                const Icon = iconFor(item.icon);
                return (
                  <Link
                    key={item.id}
                    to={tenantTo(item.path)}
                    onClick={onNavigate}
                    aria-current={active ? "page" : undefined}
                    className={cn(
                      "flex h-[35px] items-center gap-3 rounded-[8px] px-3 text-sm text-sidebar-foreground/80 transition-colors hover:bg-sidebar-accent hover:text-sidebar-accent-foreground focus-visible:outline-2 focus-visible:outline-sidebar-ring",
                      active && "bg-sidebar-accent font-medium text-sidebar-accent-foreground",
                    )}
                  >
                    <Icon className={cn("size-4 shrink-0", active && "text-sidebar-primary")} aria-hidden />
                    <span className="truncate">{menuLabel(item, locale)}</span>
                    <WaitingCount n={waiting(item.path)} className="ms-auto" />
                  </Link>
                );
              })}
              </div>
            </div>
          ))}
        </div>
      </nav>
      {/* Pinned quick access footer for compact displays */}
      <div className="shrink-0 border-t border-sidebar-border bg-sidebar/95 p-3 backdrop-blur">
        <div className="mb-2 flex items-center justify-between gap-1">
          {can("settings") && (
            <Link
              to={tenantTo("/modules")}
              onClick={onNavigate}
              className={cn(
                "flex flex-1 items-center justify-center gap-1 rounded-md py-1.5 text-[11px] font-medium transition hover:bg-sidebar-accent hover:text-sidebar-accent-foreground",
                isPathActive("/modules") ? "bg-sidebar-accent text-sidebar-accent-foreground font-semibold" : "text-sidebar-foreground/70"
              )}
              title={t("سوق الوحدات والأنشطة")}
            >
              <Blocks className="size-3" />
              <span>{t("الوحدات")}</span>
            </Link>
          )}

          {can("settings") && (
            <Link
              to={tenantTo("/settings")}
              onClick={onNavigate}
              className={cn(
                "flex flex-1 items-center justify-center gap-1 rounded-md py-1.5 text-[11px] font-medium transition hover:bg-sidebar-accent hover:text-sidebar-accent-foreground",
                isPathActive("/settings") ? "bg-sidebar-accent text-sidebar-accent-foreground font-semibold" : "text-sidebar-foreground/70"
              )}
              title={t("إعدادات المتجر والنظام")}
            >
              <Settings className="size-3" />
              <span>{t("الإعدادات")}</span>
            </Link>
          )}

          {can("users") && (
            <Link
              to={tenantTo("/users")}
              onClick={onNavigate}
              className={cn(
                "flex flex-1 items-center justify-center gap-1 rounded-md py-1.5 text-[11px] font-medium transition hover:bg-sidebar-accent hover:text-sidebar-accent-foreground",
                isPathActive("/users") ? "bg-sidebar-accent text-sidebar-accent-foreground font-semibold" : "text-sidebar-foreground/70"
              )}
              title={t("المستخدمون والصلاحيات")}
            >
              <ShieldCheck className="size-3" />
              <span>{t("المستخدمون")}</span>
            </Link>
          )}
        </div>

        {tenant?.plan === "trial" && (
          <Link to="/pricing" className="mb-2 block rounded-xl bg-sidebar-primary/15 p-2.5 ring-1 ring-sidebar-primary/30 transition hover:bg-sidebar-primary/25">
            <p className="text-xs font-bold text-sidebar-foreground">{t("فعّل خطتك")}</p>
            {tenantTrialEnds && (
              <p className="mt-0.5 text-[10px] leading-4 text-sidebar-foreground/70">
                {tf("النسخة التجريبية حتى {date} — بياناتك محفوظة", { date: tenantTrialEnds })}
              </p>
            )}
          </Link>
        )}
        <p className="px-1 text-[10px] text-sidebar-foreground/50">
          {tf("ميزان {version} — نظام إدارة التجار", { version: "3.0" })}
        </p>
      </div>
    </div>
  );
}

/* ── 2. Compact Icon Rail (High-Density Screen Real Estate) ── */
function AppRail({ onNavigate }: { onNavigate?: () => void }) {
  const { tenantTo, isPathActive } = useTenantNav();
  const { tenant } = useAuth();
  const { locale, t } = useErpText();
  const brand = businessName(tenant?.login_config, tenant?.name, locale === "ar");
  const setAppearanceModalOpen = useUiStore((s) => s.setAppearanceModalOpen);

  const groups = useRoleScreens().data?.menu ?? [];
  const waiting = useWaiting(groups);
  const visible = groups.flatMap((g) => g.items);

  return (
    <div className="flex h-full w-16 flex-col items-center bg-sidebar text-sidebar-foreground border-e border-sidebar-border py-3">
      {/* Brand Icon */}
      <Link
        to={tenantTo("/")}
        className="mb-4 transition hover:scale-105"
        title={brand || t("مساحة العمل")}
      >
        <WorkspaceMark name={brand} logoUrl={tenant?.logo_url} size="md" tone="rail" />
      </Link>

      {/* Nav Icons */}
      <nav className="flex flex-1 flex-col items-center gap-1.5 overflow-y-auto px-2">
        {visible.map((item) => {
          const active = isPathActive(item.path);
          const Icon = iconFor(item.icon);
          return (
            <Link
              key={item.id}
              to={tenantTo(item.path)}
              onClick={onNavigate}
              title={menuLabel(item, locale)}
              className={cn(
                "group relative flex size-10 items-center justify-center rounded-lg text-sidebar-foreground/75 transition-all hover:bg-sidebar-accent hover:text-sidebar-accent-foreground",
                active && "bg-sidebar-accent font-semibold text-sidebar-accent-foreground shadow-xs ring-1 ring-sidebar-primary/40"
              )}
            >
              <Icon className={cn("size-5", active && "text-sidebar-primary")} />
              <WaitingCount n={waiting(item.path)} className="absolute -top-0.5 -end-0.5 h-4 min-w-4 px-1 text-[10px]" />
              {/* Subtle active pill indicator on edge */}
              {active && <span className="absolute -inline-end-2 h-5 w-1 rounded-full bg-sidebar-primary" />}
            </Link>
          );
        })}
      </nav>

      {/* Bottom Pinned Controls */}
      <div className="flex flex-col items-center gap-2 pt-2 border-t border-sidebar-border/60">
        <button
          onClick={() => setAppearanceModalOpen(true)}
          title={t("تخصيص المظهر والتخطيط")}
          className="flex size-9 items-center justify-center rounded-lg text-sidebar-foreground/70 hover:bg-sidebar-accent hover:text-sidebar-accent-foreground transition"
        >
          <Palette className="size-4" />
        </button>
      </div>
    </div>
  );
}

/* ── 3. Horizontal Top Navigation Bar (ERP Menu Bar) ── */
function AppTopNav() {
  const { tenantTo, isPathActive } = useTenantNav();
  const { locale, t } = useErpText();

  const groups = useRoleScreens().data?.menu ?? [];
  const waiting = useWaiting(groups);

  return (
    <div className="no-print hidden lg:flex items-center gap-1 border-b border-border/80 bg-card px-6 py-1.5 text-xs">
      <Link
        to={tenantTo("/")}
        className={cn(
          "px-2.5 py-1 rounded font-medium transition hover:bg-muted",
          isPathActive("/") ? "bg-primary text-primary-foreground font-semibold" : "text-foreground"
        )}
      >
        {t("لوحة التحكم")}
      </Link>

      {groups.map((group) => {
        const hasActiveItem = group.items.some((item) => isPathActive(item.path));
        return (
          <DropdownMenu key={group.id}>
            <DropdownMenuTrigger
              render={
                <button
                  className={cn(
                    "flex items-center gap-1 px-2.5 py-1 rounded font-medium transition hover:bg-muted",
                    hasActiveItem ? "bg-accent text-accent-foreground font-semibold" : "text-muted-foreground hover:text-foreground"
                  )}
                />
              }
            >
              <span>{menuLabel(group, locale)}</span>
              <WaitingCount n={group.items.reduce((sum, item) => sum + waiting(item.path), 0)} className="h-4 min-w-4 px-1 text-[10px]" />
              <ChevronDown className="size-3 opacity-60" />
            </DropdownMenuTrigger>
            <DropdownMenuContent align="start" className="min-w-48">
              <DropdownMenuGroup>
                <DropdownMenuLabel>{menuLabel(group, locale)}</DropdownMenuLabel>
                {group.items.map((item) => {
                  const active = isPathActive(item.path);
                  const Icon = iconFor(item.icon);
                  return (
                    <DropdownMenuItem key={item.id} render={<Link to={tenantTo(item.path)} />}>
                      <Icon className={cn("size-4 me-2", active && "text-primary")} />
                      <span className={cn(active && "font-semibold text-primary")}>{menuLabel(item, locale)}</span>
                      <WaitingCount n={waiting(item.path)} className="ms-auto" />
                    </DropdownMenuItem>
                  );
                })}
              </DropdownMenuGroup>
            </DropdownMenuContent>
          </DropdownMenu>
        );
      })}
    </div>
  );
}

function AppTopbar({ onOpenMenu, onOpenSearch }: { onOpenMenu: () => void; onOpenSearch: () => void }) {
  const navigate = useNavigate();
  const { user, tenant, setUser } = useAuth();
  const queryClient = useQueryClient();
  // Act as another assigned role: its permissions replace the current ones (#94).
  const switchRole = useMutation({
    mutationFn: (roleId: string) =>
      api.post<{ acting_role: RoleRef; permissions: string[] }>("/auth/me/acting-role", { role_id: roleId }),
    onSuccess: (res) => {
      if (user) setUser({ ...user, acting_role: res.acting_role, permissions: res.permissions });
      sound.success();
      queryClient.invalidateQueries();
      navigate(tenantTo("/"));
    },
    onError: () => sound.error(),
  });
  const { warehouses, branchId, branchName, setBranchId } = useBranch();
  const { density, toggleDensity, soundMuted, toggleSound, setAppearanceModalOpen } = useUiStore();
  const { locale, toggleLocale } = useI18nStore();
  const { t, tf, named, lang } = useErpText();
  // The role the user acts as, in the shell's language (a role the owner named shows as written).
  const actingRole = user?.acting_role ? named(user.acting_role.name, user.acting_role.name_en) : "";

  const shift = useQuery({
    queryKey: ["shift", "topbar", branchId],
    queryFn: () => shiftHere(branchId!),
    enabled: !!branchId,
    retry: false,
    refetchInterval: 60_000,
    ...REMEMBERED,
  });

  const { tenantTo } = useTenantNav();

  // Global F2 shortcut to jump to POS from any screen
  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "F2" && !window.location.pathname.endsWith("/pos")) {
        e.preventDefault();
        sound.click();
        navigate(tenantTo("/pos"));
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [navigate, tenantTo]);

  return (
    <header className="no-print sticky top-0 z-30 flex h-14 items-center justify-between border-b border-border/70 bg-card/90 px-4 backdrop-blur md:px-6">
      {/* Zone 1: Mobile toggle + App Launcher + Branch Selector */}
      <div className="flex items-center gap-2">
        <Button variant="ghost" size="icon" className="lg:hidden" onClick={onOpenMenu} aria-label={t("فتح القائمة")}>
          <Menu className="size-4" />
        </Button>

        <MizanAppLauncher />

        <DropdownMenu>
          <DropdownMenuTrigger render={<Button variant="outline" size="sm" className="h-8 gap-1.5 px-2.5 font-medium border-border bg-white hover:bg-muted/50" />}>
            <Building2 className="size-3.5 text-primary" data-icon="inline-start" />
            <span className="max-w-32 truncate text-xs font-semibold">{branchName}</span>
            <ChevronDown className="size-3 opacity-50" />
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start" className="w-56">
            <DropdownMenuGroup>
              <DropdownMenuLabel>{t("الفروع والمخازن")}</DropdownMenuLabel>
              <DropdownMenuRadioGroup
                value={branchId ?? ""}
                onValueChange={(v) => {
                  sound.click();
                  localStorage.setItem("mizan.branch", String(v));
                  setBranchId(String(v));
                }}
              >
                {warehouses.map((b: Warehouse) => (
                  <DropdownMenuRadioItem key={b.id} value={b.id}>
                    {b.name}
                  </DropdownMenuRadioItem>
                ))}
              </DropdownMenuRadioGroup>
            </DropdownMenuGroup>
          </DropdownMenuContent>
        </DropdownMenu>

        {/* Active Shift Indicator */}
        <Link to={tenantTo("/shifts")} className="hidden sm:block">
          {shift.data ? (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-chip px-2 py-0.5 text-[12px] font-bold text-chip-foreground">
              <span className="size-1.5 animate-pulse rounded-full bg-chip-foreground/70" aria-hidden />
              {t("وردية نشطة")} · <span className="num">{dateTime(shift.data.started_at)}</span>
            </span>
          ) : (
            <Badge variant="secondary" className="h-7 gap-1.5 px-2.5 text-[11px] text-muted-foreground hover:text-foreground">
              <Clock className="size-3" aria-hidden />
              {t("بدون وردية")}
            </Badge>
          )}
        </Link>
      </div>

      {/* Zone 2: Centered Global Command Search */}
      <div className="flex-1 max-w-md mx-4 hidden md:block">
        <button
          onClick={onOpenSearch}
          className="flex h-9 w-full items-center gap-2 rounded-lg border border-border/80 bg-background/60 px-3 text-xs text-muted-foreground transition hover:border-border hover:bg-background hover:text-foreground shadow-2xs"
          aria-label={t("بحث شامل (Ctrl+K)")}
        >
          <Search className="size-3.5 text-muted-foreground/70" aria-hidden />
          <span className="flex-1 text-start">{t("ابحث أو أمر…")}</span>
          <Kbd className="text-[10px] bg-muted/60 text-muted-foreground border-border/60">⌘K</Kbd>
        </button>
      </div>

      {/* Zone 3: Mobile search + Notifications + Unified User Profile Menu */}
      <div className="flex items-center gap-2">
        <Button variant="ghost" size="icon" className="h-8 w-8 md:hidden" onClick={onOpenSearch} aria-label={t("بحث شامل")}>
          <Search className="size-4" />
        </Button>

        {/* Live In-App Notification Center */}
        <NotificationCenter />

        {/* Unified User Preferences & Profile Menu */}
        <DropdownMenu>
          <DropdownMenuTrigger render={<Button variant="ghost" className="h-9 gap-2 px-2 hover:bg-muted/50 rounded-lg" />} aria-label={t("قائمة المستخدم")}>
            <Avatar className="size-7 ring-1 ring-border">
              <AvatarFallback className="text-xs font-semibold bg-primary/10 text-primary">{(user?.full_name ?? (locale === "en" ? "?" : "؟")).split(" ")[0].slice(0, 2)}</AvatarFallback>
            </Avatar>
            <span className="hidden flex-col items-start leading-tight md:flex">
              <span className="text-xs font-semibold text-foreground">{user?.full_name}</span>
              <span className="text-[10px] text-muted-foreground">
                {actingRole ? <><span lang={lang(actingRole)}>{actingRole}</span>{tenant?.name ? ` · ${tenant.name}` : ""}</> : (tenant?.name ?? user?.role)}
              </span>
            </span>
            <ChevronDown className="size-3 text-muted-foreground/60 hidden md:block" />
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-64 p-1.5 shadow-lg">
            <DropdownMenuGroup>
              <DropdownMenuLabel className="text-xs font-semibold px-2 py-1.5">
                <p className="font-bold text-foreground">{user?.full_name}</p>
                <p className="text-[10px] text-muted-foreground font-normal">{user?.username} · <span lang={lang(actingRole)}>{actingRole || user?.role}</span></p>
              </DropdownMenuLabel>
              <div className="h-px bg-border/60 my-1" />
            </DropdownMenuGroup>
            {(user?.roles?.length ?? 0) > 1 && (
              <DropdownMenuGroup>
                <DropdownMenuLabel className="text-[11px] text-muted-foreground px-2">{t("العمل بدور")}</DropdownMenuLabel>
                <DropdownMenuRadioGroup
                  value={user?.acting_role?.id ?? ""}
                  onValueChange={(v) => v && v !== user?.acting_role?.id && switchRole.mutate(String(v))}
                >
                  {user?.roles?.map((r) => (
                    <DropdownMenuRadioItem key={r.id} value={r.id} disabled={switchRole.isPending}>
                      <span lang={lang(named(r.name, r.name_en))}>{named(r.name, r.name_en)}</span>
                    </DropdownMenuRadioItem>
                  ))}
                </DropdownMenuRadioGroup>
                <div className="h-px bg-border/60 my-1" />
              </DropdownMenuGroup>
            )}
            <DropdownMenuGroup>

              <DropdownMenuItem onClick={() => navigate(tenantTo("/settings"))}>
                <Settings className="size-4" />
                <span>{t("إعدادات النظام العامة")}</span>
              </DropdownMenuItem>

              <DropdownMenuItem onClick={() => setAppearanceModalOpen(true)}>
                <Palette className="size-4" />
                <span>{t("تخصيص المظهر والثيمات")}</span>
              </DropdownMenuItem>

              <DropdownMenuItem onClick={toggleDensity}>
                <Clock className="size-4 opacity-70" />
                <span>{tf("كثافة الواجهة ({mode})", { mode: `${t(density === "compact" ? "كثيف" : "مريح")} ✓` })}</span>
              </DropdownMenuItem>

              <DropdownMenuItem onClick={toggleSound}>
                {soundMuted ? <VolumeX className="size-4 text-muted-foreground" /> : <Volume2 className="size-4 text-primary" />}
                <span>{tf("المؤثرات الصوتية ({state})", { state: t(soundMuted ? "مكتومة" : "مفعلة") })}</span>
              </DropdownMenuItem>

              <DropdownMenuItem onClick={() => { sound.click(); toggleLocale(); }}>
                <Globe className="size-4" />
                <span>{tf("اللغة ({language})", { language: locale === "ar" ? "العربية" : "English" })}</span>
              </DropdownMenuItem>

              {user?.is_owner && !IS_ON_PREMISE && (
                <DropdownMenuItem render={<a href={appUrl("owner", "/")} />}>
                  <Briefcase className="size-4 text-primary" />
                  <span>{t("لوحة المالك: الاشتراكات ومساحات العمل")}</span>
                </DropdownMenuItem>
              )}

              <div className="h-px bg-border/60 my-1" />

              <DropdownMenuItem
                variant="destructive"
                onClick={() => {
                  sound.click();
                  signOutSession();
                  void forgetAnswers().catch(() => undefined);
                  navigate(tenantTo("/login"), { replace: true });
                }}
              >
                <LogOut className="size-4" />
                <span>{t("تسجيل الخروج")}</span>
              </DropdownMenuItem>
            </DropdownMenuGroup>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
    </header>
  );
}

export default function Shell() {
  const [menuOpen, setMenuOpen] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const { pathname, search } = useLocation();
  const fetchModules = useModulesStore((s) => s.fetchModules);
  const { layoutMode, appearanceModalOpen, setAppearanceModalOpen } = useUiStore();
  const { locale, t } = useErpText();

  // A person's own choice (Appearance) wins; otherwise the activity's default shell; otherwise classic.
  const activityShell = useRoleScreens().data?.shell;
  const hasOwnChoice = typeof localStorage !== "undefined" && !!localStorage.getItem("mizan.layout");
  const mode = !hasOwnChoice && activityShell && SHELL_VARIANTS[activityShell] ? activityShell : layoutMode;
  const variant = SHELL_VARIANTS[mode] ?? SHELL_VARIANTS[CLASSIC_SHELL];

  // In Settings their list takes the menu's place, in every layout; its arrow goes back to the screen
  // one came from.
  const { isPathActive, tenantTo } = useTenantNav();
  const inSettings = isPathActive("/settings");
  const work = useRef<string | null>(null);
  if (!inSettings) work.current = pathname + search;
  const tenant = useAuth((s) => s.tenant);
  const settingsPage = inSettings && !pathname.replace(/\/$/, "").endsWith("/settings");
  const settingsList = inSettings && SHELL_VARIANTS[CLASSIC_SHELL].nav;

  useEffect(() => {
    fetchModules();
  }, [fetchModules]);

  useHotkeySearch(() => setSearchOpen(true));
  const sells = useAuth((s) => s.can)("pos");

  return (
    <div className="flex min-h-svh bg-background text-foreground">
      {sells && <SaleSync />}
      {/* Navigation placement comes from the shell-variant registry (framework/shellVariants.ts) */}
      {settingsList && settingsList.kind === "aside" ? (
        <aside className={settingsList.className}>
          <SettingsNav back={work.current ?? tenantTo("/")} shop={businessName(tenant?.login_config, tenant?.name, locale === "ar") || t("مساحة العمل")} />
        </aside>
      ) : variant.nav.kind === "aside" && (
        <aside className={variant.nav.className}>{mode === "rail" ? <AppRail /> : <AppSidebar />}</aside>
      )}

      {/* Mobile Drawer (Always Available on Small Screens) */}
      <Sheet open={menuOpen} onOpenChange={setMenuOpen}>
        <SheetContent side={locale === "en" ? "left" : "right"} className="w-72 p-0" showCloseButton={false}>
          <SheetTitle className="sr-only">{t("القائمة الرئيسية")}</SheetTitle>
          <AppSidebar onNavigate={() => setMenuOpen(false)} />
        </SheetContent>
      </Sheet>

      {/* Main Content Area */}
      <div className="flex min-w-0 flex-1 flex-col">
        {settingsPage && <SettingsBar onSearch={() => setSearchOpen(true)} />}
        <div className={settingsPage ? "contents max-lg:hidden" : "contents"}>
          <AppTopbar onOpenMenu={() => setMenuOpen(true)} onOpenSearch={() => setSearchOpen(true)} />
        </div>
        {variant.nav.kind === "topbar" && !inSettings && <AppTopNav />}
        <TrialBanner />
        <OnPremLicenceBanner />
        <CommandPalette open={searchOpen} onOpenChange={setSearchOpen} />
        <AppearanceSettingsModal open={appearanceModalOpen} onOpenChange={setAppearanceModalOpen} />
        <main className="flex-1 px-4 py-6 md:px-6 lg:px-[25px] lg:pt-[26px]">
          {/* Around the transition, not in each screen: the one on screen stays until the next one's code is here. */}
          <Suspense fallback={<PageSpinner />}>
            <PageTransition routeKey={pathname}>
              <Outlet />
            </PageTransition>
          </Suspense>
        </main>
      </div>
    </div>
  );
}
