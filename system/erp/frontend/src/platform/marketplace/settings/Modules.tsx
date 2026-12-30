import { Suspense, useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2, Search } from "lucide-react";
import { Link } from "react-router-dom";
import { Badge } from "@/components/kit/badge";
import { Button, buttonVariants } from "@/components/kit/button";
import { useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";
import { moduleDefinitions } from "@app/framework/registry";
import { useSettings } from "@app/framework/settings/data";
import { FIELD, HELP, PANEL, ROW, RowsLoading } from "@app/framework/settings/SettingRow";
import type { SettingsAnswer } from "@app/framework/settings/types";
import { downloadFile } from "@app/lib/documents";
import { useErpText } from "@app/lib/erpStrings";
import { iconFor } from "@app/lib/nav";
import { useTenantNav } from "@app/lib/tenant";
import { type ModuleManifest, useModulesStore } from "@app/stores/modules";
import { InstallDialog } from "../screens/InstallDialog";
import { UninstallDialog } from "../screens/UninstallDialog";
import "../marketplaceStrings";

/** What was left of a module that was turned off. */
interface Left { id: string; module_id: string; mode: "kept" | "deleted"; has_export: boolean }

/** More than these and there is a box to find one by name. */
const IN_SIGHT = 12;

/** The settings page that holds most of a module's settings. */
function pageOf(module: string, { pages, sections }: SettingsAnswer): string | undefined {
  const held = (page: string) => sections.filter((s) => s.page === page).flatMap((s) => s.settings)
    .filter((s) => s.name.startsWith(`${module}.`) && s.type !== "link" && s.type !== "notice").length;
  return pages.map((p) => ({ id: p.id, n: held(p.id) })).sort((a, b) => b.n - a.n).find((p) => p.n)?.id;
}

/** The modules the shop works with, and those it can add. */
export default function Modules() {
  const { t, tf, named, en } = useErpText();
  const { tenantTo } = useTenantNav();
  const { catalog, isLoading, isLoaded, fetchModules, toggleModule } = useModulesStore();
  const settings = useSettings();
  const left = useQuery({ queryKey: ["module-retention"], queryFn: () => api.get<Left[]>("/modules/retention") });
  const { toast } = useToast();
  const qc = useQueryClient();
  const [search, setSearch] = useState("");
  const [turning, setTurning] = useState("");
  const [adding, setAdding] = useState<ModuleManifest | null>(null);
  const [removing, setRemoving] = useState<ModuleManifest | null>(null);
  const [justOn, setJustOn] = useState<string[]>([]);
  useEffect(() => { void fetchModules(); }, [fetchModules]);

  /** The page, the side menu and the settings, which each module changes. */
  const readAgain = () => {
    void fetchModules();
    void left.refetch();
    void qc.invalidateQueries({ queryKey: ["role-screens"] });
    void qc.invalidateQueries({ queryKey: ["settings-pages"] });
  };
  const called = (m: ModuleManifest) => named(m.name, m.name_en);
  const turnOn = async (m: ModuleManifest) => {
    setTurning(m.id);
    try {
      const added = await toggleModule(m.id, true);
      const others = catalog.filter((x) => x.id !== m.id && added.includes(x.id)).map(called);
      setAdding(null);
      setJustOn([m.id, ...added]);
      toast("success", tf(others.length ? "اشتغلت «{name}»، ومعاها: {names}" : "اشتغلت «{name}»", { name: called(m), names: others.join(t("، ")) }));
      readAgain();
    } catch (e) {
      toast("error", (e as Error).message || t("ماشتغلتش. جرّب تاني."));
    } finally {
      setTurning("");
    }
  };

  if (!catalog.length) {
    return isLoading || !isLoaded ? <RowsLoading panels={[5]} /> : (
      <div role="alert" className={cn(PANEL, "flex max-w-[47.5rem] flex-wrap items-center justify-between gap-3 p-4 text-sm")}>
        {t("الوحدات ماتحمّلتش.")}<Button variant="outline" className="h-11 bg-card md:h-10" onClick={() => void fetchModules()}>{t("جرّب تاني")}</Button>
      </div>
    );
  }

  const offered = catalog.filter((m) => m.listed !== false);
  const wanted = search.trim().toLowerCase();
  const found = offered.filter((m) => [m.name, m.name_en, m.description, m.description_en].some((text) => text?.toLowerCase().includes(wanted)));
  const base = found.filter((m) => m.is_installed && m.is_core), on = found.filter((m) => m.is_installed && !m.is_core), off = found.filter((m) => !m.is_installed);
  const leftOf = (id: string) => left.data?.find((x) => x.module_id === id);
  const others = wanted ? [] : (left.data ?? []).filter((x) => !offered.some((m) => m.id === x.module_id));
  const kept = (x: Left) => x.mode === "deleted" ? t("بياناتها اتمسحت.") : t("بياناتها محفوظة. شغّلها وهتلاقيها زي ما هي.");
  const copy = (x: Left) => x.has_export && (
    <Button variant="link" className="h-11 px-0 underline md:h-9" onClick={() => void downloadFile(`/modules/retention/${x.id}/export`, {}, `${x.module_id}-data.json.gz`)}>{t("نزّل النسخة")}</Button>
  );
  const line = (m: ModuleManifest, act: React.ReactNode) => {
    const Icon = iconFor(m.icon), was = !m.is_installed && leftOf(m.id);
    return (
      <div key={m.id} className={cn(ROW, "flex flex-wrap items-center gap-x-3.5 gap-y-2")}>
        <Icon className="size-5 shrink-0 self-start text-muted-foreground max-sm:hidden" aria-hidden />
        <div className="min-w-0 flex-1 basis-60">
          <p className="font-medium">{called(m)}{m.badge && <Badge variant="warning" className="ms-2">{m.badge}</Badge>}</p>
          <p className={HELP}>{named(m.description, m.description_en)}</p>
          {was && <p className={HELP}>{kept(was)} {copy(was)}</p>}
        </div>
        <span className="flex shrink-0 items-center gap-2">{act}</span>
      </div>
    );
  };
  const title = (text: string) => <h2 className="border-b border-border px-4 pt-3.5 pb-2.5 text-base font-semibold sm:px-5">{text}</h2>;

  return (
    <div className="max-w-[47.5rem] space-y-5">
      {offered.length > IN_SIGHT && (
        <div className="relative">
          <Search className="pointer-events-none absolute start-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
          <input type="search" value={search} onChange={(e) => setSearch(e.target.value)} placeholder={t("دوّر على وحدة")} aria-label={t("دوّر على وحدة")} className={cn(FIELD, "h-11 ps-10 md:h-10")} />
        </div>
      )}
      {!!wanted && !found.length && <p role="status" className="text-sm text-muted-foreground">{t("مفيش وحدة بالاسم ده.")}</p>}
      {on.length + base.length > 0 && (
        <section className={PANEL}>
          {title(t("شغّالة"))}
          {on.map((m) => {
            const page = settings.data && pageOf(m.id, settings.data);
            return line(m, <>
              {page && <Link to={tenantTo(`/settings/${page}`)} aria-label={tf("إعدادات «{name}»", { name: called(m) })} className={cn(buttonVariants({ variant: "link" }), "h-11 px-2 md:h-10")}>{t("إعداداتها")}</Link>}
              <Button variant="outline" className="h-11 bg-card md:h-10" aria-label={tf("وقّف «{name}»", { name: called(m) })} onClick={() => setRemoving(m)}>{t("وقّفها")}</Button>
            </>);
          })}
          {base.length > 0 && <div className={ROW}><p className="font-medium">{t("أساسية في كل محل")}</p><p className={HELP}>{base.map(called).join(en ? ", " : "، ")}.</p></div>}
        </section>
      )}
      {off.length > 0 && (
        <section className={PANEL}>
          {title(t("تقدر تشغّلها"))}
          {off.map((m) => line(m, (
            <Button variant="outline" className="h-11 bg-card md:h-10" disabled={!!turning} aria-label={tf("شغّل «{name}»", { name: called(m) })} onClick={() => (m.comes_with?.length ? setAdding(m) : void turnOn(m))}>
              {turning === m.id && <Loader2 className="size-4 animate-spin" aria-hidden />}{t("شغّلها")}
            </Button>
          )))}
        </section>
      )}
      {others.length > 0 && (
        <section className={PANEL}>
          {title(t("وحدات وقّفتها"))}
          {others.map((x) => {
            const m = catalog.find((c) => c.id === x.module_id);
            return <div key={x.id} className={ROW}><p className="font-medium">{m ? called(m) : <bdi>{x.module_id}</bdi>}</p><p className={HELP}>{kept(x)} {copy(x)}</p></div>;
          })}
        </section>
      )}
      <InstallDialog module={adding} comesWith={catalog.filter((m) => adding?.comes_with?.includes(m.id))} busy={!!turning} onClose={() => setAdding(null)} onInstall={turnOn} />
      <UninstallDialog module={removing} onClose={() => setRemoving(null)} onDone={(said) => { setRemoving(null); toast("success", said); readAgain(); }} />
      {moduleDefinitions.map(({ id, turnedOn: Waiting }) => Waiting && justOn.includes(id)
        ? <Suspense key={id} fallback={null}><Waiting onClose={() => setJustOn((ids) => ids.filter((x) => x !== id))} /></Suspense> : null)}
    </div>
  );
}
