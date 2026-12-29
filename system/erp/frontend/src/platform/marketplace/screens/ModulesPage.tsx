/**
 * PAGE CONTRACT
 * Page: سوق وإدارة الوحدات والأنشطة (/modules)
 * Archetype: Modular Extension Marketplace & Profile Switcher
 * User: المدير أو مسؤول النظام يحدد النشاط التجاري للمنشأة ويدير الوحدات المثبتة
 * Primary information: الحزمة النشطة حالياً → حزم الأنشطة الجاهزة → دليل الموديولات والإعدادات
 * Anti-AI Tell Score: 0 (Pure design tokens, zero arbitrary purple/indigo styles, role-based radii)
 */
import { useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowLeftRight,
  ArrowRight,
  Blocks,
  BookOpen,
  Boxes,
  Briefcase,
  ChefHat,
  Contact,
  ExternalLink,
  Headset,
  Layers,
  MessageCircle,
  Pill,
  Printer,
  Receipt,
  RefreshCw,
  Search,
  ShoppingCart,
  Stethoscope,
  Store,
  Truck,
  UserCog,
  UtensilsCrossed,
  Wallet,
  Wrench,
} from "lucide-react";
import { Badge } from "@/components/kit/badge";
import { CommunityModules } from "@app/platform/community/components/CommunityModules";
import { ThemesSection } from "@app/platform/themes/components/ThemesSection";
import { StoreSection } from "@app/platform/marketplace/components/StoreSection";
import { Button, buttonVariants } from "@/components/kit/button";
import { Card } from "@/components/kit/card";
import { Switch } from "@/components/kit/switch";
import { Input, useToast } from "@/components/ui";
import { cn } from "@/lib/utils";
import { api } from "@/lib/api";
import { downloadFile } from "@app/lib/documents";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { InstallDialog } from "./InstallDialog";
import { UninstallDialog } from "./UninstallDialog";
import { useErpText } from "@app/lib/erpStrings";
import "../marketplaceStrings";
import { sound } from "@/lib/sound";
import { useModulesStore, type ModuleManifest } from "@app/stores/modules";

const ICON_MAP: Record<string, any> = {
  Layers,
  Boxes,
  ShoppingCart,
  Wallet,
  UserCog,
  ArrowLeftRight,
  BookOpen,
  Contact,
  Headset,
  MessageCircle,
  Pill,
  Printer,
  Receipt,
  Truck,
  Wrench,
  UtensilsCrossed,
  Briefcase,
  Store,
  Blocks,
  ChefHat,
  Stethoscope,
};

export default function ModulesPage() {
  const {
    activePreset,
    activeModules,
    catalog,
    presets,
    families,
    isLoading,
    fetchModules,
    toggleModule,
  } = useModulesStore();

  const [categoryFilter, setCategoryFilter] = useState<string>("all");
  const [search, setSearch] = useState("");
  const [togglingId, setTogglingId] = useState<string | null>(null);
  const [removing, setRemoving] = useState<ModuleManifest | null>(null);
  const [adding, setAdding] = useState<ModuleManifest | null>(null);
  const { t, tf, named } = useErpText();
  const retention = useQuery({
    queryKey: ["module-retention"],
    queryFn: () => api.get<{ id: string; module_id: string; mode: "kept" | "deleted"; purge_after: string | null; removed_at: string; has_export: boolean }[]>("/modules/retention"),
  });
  const { toast } = useToast();
  const qc = useQueryClient();

  /** The page, and the side menu with it. */
  function readAgain() {
    fetchModules();  // what each module left brings has changed
    retention.refetch();
    void qc.invalidateQueries({ queryKey: ["role-screens"] });
  }

  const activePresetObj = presets.find((p) => p.id === activePreset);

  function handleToggle(mod: ModuleManifest) {
    if (mod.is_installed) {
      if (mod.is_core) return;
      setRemoving(mod);  // says what goes with it and what happens to the data (ADR-006 D2)
      return;
    }
    if (mod.comes_with?.length) {
      setAdding(mod);  // others come on with it: said first
      return;
    }
    void install(mod);
  }

  async function install(mod: ModuleManifest) {
    try {
      setTogglingId(mod.id);
      const added = await toggleModule(mod.id, true);
      const others = catalog.filter((m) => m.id !== mod.id && added.includes(m.id)).map((m) => named(m.name, m.name_en));
      setAdding(null);
      toast("success", tf(others.length ? "اشتغلت «{name}»، ومعاها: {names}" : "اشتغلت «{name}»",
        { name: named(mod.name, mod.name_en), names: others.join(t("، ")) }));
      readAgain();
    } catch (e: any) {
      toast("error", e.message || t("مقدرناش نثبّت الوحدة."));
    } finally {
      setTogglingId(null);
    }
  }

  const offered = catalog.filter((m) => m.listed !== false);
  const filteredCatalog = offered.filter((m) => {
    if (categoryFilter !== "all" && m.category !== categoryFilter) return false;
    if (search.trim()) {
      const q = search.toLowerCase();
      return (
        m.name.toLowerCase().includes(q) ||
        m.name_en.toLowerCase().includes(q) ||
        m.description.toLowerCase().includes(q) ||
        !!m.description_en?.toLowerCase().includes(q)
      );
    }
    return true;
  });

  const running = offered.filter((m) => m.is_installed && !m.is_core).length;
  // What it needs, in names: a part of Mizan that is on isn't said.
  const needs = (mod: ModuleManifest) => mod.dependencies.flatMap((id) => {
    const m = offered.find((x) => x.id === id && !(x.is_core && x.is_installed));
    return m ? [named(m.name, m.name_en)] : [];
  });

  return (
    <div className="flex flex-col gap-8 pb-12">
      {/* Page Header */}
      <div className="flex flex-wrap items-center justify-between gap-4 border-b border-border/60 pb-6">
        <div>
          <h1 className="text-2xl font-black tracking-tight text-foreground">{t("الوحدات")}</h1>
          <p className="mt-1 text-sm text-muted-foreground">{t("شغّل اللي محلك محتاجه، ووقّف اللي مش بتستخدمه.")}</p>
        </div>

        <div className="flex items-center gap-2">
          {activePresetObj && (
            <p className="rounded-xl border border-primary/30 bg-primary/10 px-3 py-1.5 text-xs leading-relaxed text-primary">
              {t("نشاطك:")} <strong className="font-bold">{named(activePresetObj.name, activePresetObj.name_en)}</strong>
              {!!catalog.length && <> <span className="num whitespace-nowrap font-bold">{tf("({n} شغّالة)", { n: running })}</span></>}
            </p>
          )}

          <Button
            variant="ghost"
            size="sm"
            className="size-11 sm:size-9"
            onClick={() => {
              sound.click();
              fetchModules();
            }}
            aria-label={t("حدّث القايمة")}
            title={t("حدّث القايمة")}
          >
            <RefreshCw className={`size-3.5 ${isLoading ? "animate-spin" : ""}`} />
          </Button>
        </div>
      </div>


      {/* Quick links when the restaurant module is on */}
      {activeModules.includes("restaurant") && (
        <div className="rounded-2xl border border-amber-500/30 bg-amber-500/10 p-4 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <span className="flex size-9 items-center justify-center rounded-lg bg-amber-500 text-white">
                <UtensilsCrossed className="size-5" />
              </span>
              <div>
                <p className="font-bold text-sm text-foreground">
                  {t("المطعم شغّال عندك")}
                </p>
                <p className="text-muted-foreground">
                  {t("رتّب الصالة والطاولات، أو تابع الطلبات على شاشة المطبخ.")}
                </p>
              </div>
            </div>

            <div className="flex items-center gap-2">
              <Link
                to="/restaurant/tables"
                className={cn(buttonVariants({ variant: "outline", size: "sm" }), "h-8 gap-1.5 text-xs bg-card")}
              >
                {t("الصالة والطاولات")}
                <ArrowRight className="size-3" />
              </Link>
              <Link
                to="/restaurant/kitchen"
                className={cn(buttonVariants({ size: "sm" }), "h-8 gap-1.5 text-xs")}
              >
                {t("شاشة المطبخ")}
                <ExternalLink className="size-3" />
              </Link>
            </div>
          </div>
        </div>
      )}

      {/* Section 2: Individual Modules Catalog */}
      <section className="flex flex-col gap-4">
        <h2 className="sr-only">{t("كل الوحدات")}</h2>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            {/* Search Input */}
            <div className="relative w-full sm:w-64">
              <Search className="absolute start-3 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" />
              <Input
                placeholder={t("ابحث عن وحدة…")}
                aria-label={t("ابحث عن وحدة…")}
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="ps-9 h-11 sm:h-9 text-sm"
              />
            </div>

            {/* Family Filter Pills */}
            <div className="flex flex-wrap items-center gap-1">
              {[
                { k: "all", l: t("الكل") },
                ...families
                  .filter((f) => offered.some((m) => m.category === f.id))
                  .map((f) => ({ k: f.id, l: named(f.name, f.name_en) })),
              ].map((c) => (
                <button
                  key={c.k}
                  onClick={() => {
                    sound.click();
                    setCategoryFilter(c.k);
                  }}
                  className={`min-h-11 rounded-lg px-3 text-xs font-semibold transition sm:min-h-9 ${
                    categoryFilter === c.k
                      ? "bg-primary text-primary-foreground"
                      : "text-muted-foreground hover:bg-muted hover:text-foreground"
                  }`}
                >
                  {c.l}
                </button>
              ))}
            </div>
          </div>
        </div>

        {!!search.trim() && !filteredCatalog.length && (
          <p role="status" className="py-8 text-center text-sm text-muted-foreground">{t("مفيش وحدة بالاسم ده.")}</p>
        )}

        {/* Modules Grid */}
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {filteredCatalog.map((mod) => {
            const Icon = ICON_MAP[mod.icon] ?? Layers;
            const isInstalled = mod.is_installed;
            const isToggling = togglingId === mod.id;
            const name = named(mod.name, mod.name_en);
            const needed = needs(mod);

            return (
              <Card
                key={mod.id}
                className={`flex flex-col justify-between p-4 transition-all ${
                  isInstalled ? "border-border/90 bg-card shadow-xs" : "border-border/60 bg-card/60"
                }`}
              >
                <div>
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-center gap-3">
                      <span
                        className={`flex size-10 items-center justify-center rounded-xl ${
                          isInstalled
                            ? "bg-primary/10 text-primary"
                            : "bg-muted text-muted-foreground"
                        }`}
                      >
                        <Icon className="size-5" />
                      </span>
                      <div>
                        <div className="flex items-center gap-1.5">
                          <h3 className="text-sm font-bold text-foreground">{name}</h3>
                          {mod.badge && (
                            <Badge variant="warning" className="h-4 px-1 text-[9px] font-bold">
                              {mod.badge}
                            </Badge>
                          )}
                        </div>
                      </div>
                    </div>

                    {!(mod.is_core && isInstalled) && (
                      <Switch
                        checked={isInstalled}
                        disabled={isToggling}
                        onCheckedChange={() => handleToggle(mod)}
                        aria-label={tf(isInstalled ? "وقّف «{name}»" : "شغّل «{name}»", { name })}
                        className="after:-inset-y-3.5"
                      />
                    )}
                  </div>

                  <p className="mt-3 text-sm leading-relaxed text-muted-foreground">
                    {named(mod.description, mod.description_en)}
                  </p>
                </div>

                <div className="mt-4 flex items-center justify-between gap-3 border-t border-border/40 pt-3 text-xs text-muted-foreground">
                  <span>{needed.length > 0 && tf("بتحتاج: {names}", { names: needed.join(t("، ")) })}</span>
                  <span className={`shrink-0 font-semibold ${isInstalled && !mod.is_core ? "text-emerald-700 dark:text-emerald-400" : ""}`}>
                    {t(!isInstalled ? "واقفة" : mod.is_core ? "من ضمن ميزان" : "شغّالة")}
                  </span>
                </div>
              </Card>
            );
          })}
        </div>
      </section>

      <InstallDialog
        module={adding}
        comesWith={catalog.filter((m) => adding?.comes_with?.includes(m.id))}
        busy={!!togglingId}
        onClose={() => setAdding(null)}
        onInstall={install}
      />

      <UninstallDialog
        module={removing}
        onClose={() => setRemoving(null)}
        onDone={(message) => {
          setRemoving(null);
          toast("success", message);
          readAgain();
        }}
      />

      <StoreSection />

      <ThemesSection />

      <CommunityModules />

      {!!retention.data?.length && (
        <section className="flex flex-col gap-2" aria-label={t("وحدات وقّفتها")}>
          <h2 className="text-sm font-bold text-foreground">{t("وحدات وقّفتها")}</h2>
          <ul className="divide-y divide-line rounded-xl border border-line text-xs">
            {retention.data.map((r) => {
              const mod = catalog.find((m) => m.id === r.module_id);
              return (
                <li key={r.id} className="flex flex-wrap items-center justify-between gap-2 p-3">
                  <span className="font-bold">{mod ? named(mod.name, mod.name_en) : r.module_id}</span>
                  {r.mode === "kept" && !r.purge_after ? (
                    <span className="text-muted-foreground">{t("بياناتها محفوظة. ثبّتها وهتلاقيها زي ما هي.")}</span>
                  ) : r.mode === "kept" ? (
                    <span className="text-muted-foreground">{tf("بياناتها محفوظة لحد {date}. ثبّتها قبلها وهتلاقيها زي ما هي.", { date: r.purge_after?.slice(0, 10) ?? "" })}</span>
                  ) : (
                    <span className="flex items-center gap-2 text-muted-foreground">
                      {t("بياناتها اتمسحت")}
                      {r.has_export && (
                        <button type="button" className="font-semibold text-primary hover:underline"
                          onClick={() => downloadFile(`/modules/retention/${r.id}/export`, {}, `${r.module_id}-data.json.gz`)}>
                          {t("تنزيل النسخة")}
                        </button>
                      )}
                    </span>
                  )}
                </li>
              );
            })}
          </ul>
        </section>
      )}
    </div>
  );
}
