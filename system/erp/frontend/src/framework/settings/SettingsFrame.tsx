import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ChevronDown, CircleHelp, Lock, Receipt } from "lucide-react";
import { Suspense, useCallback, useEffect, useRef, useState } from "react";
import { Link, Navigate, useParams, useSearchParams } from "react-router-dom";
import { api, ApiError } from "@/lib/api";
import { cn } from "@/lib/utils";
import { AlertDialog, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from "@/components/kit/alert-dialog";
import { Button } from "@/components/kit/button";
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/kit/empty";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/kit/sheet";
import { Skeleton } from "@/components/kit/skeleton";
import { ErrorBox } from "@/components/ui";
import { useErpText } from "@app/lib/erpStrings";
import { useTenantNav } from "@app/lib/tenant";
import { refreshShop, toValue, useDeclared, useSettings, useSettingsKey, useShown, viewNamed } from "./data";
import { useLeaving } from "./leaving";
import { Preview, useBeside } from "./Preview";
import { COLUMN, GoRow, SettingRow } from "./SettingRow";
import { SettingsHome } from "./SettingsHome";
import type { Setting, SettingsAnswer, SettingsPageInfo, SettingsSection, SettingValue } from "./types";

type Values = Record<string, SettingValue>;
const PANEL = "overflow-hidden rounded-lg border border-border bg-card";
// A page starts where the work's pages do, and its lines stay short enough to follow from a name to its control.
const WIDE = "max-w-[70rem]", LINE = "max-w-[47.5rem]";

/** Everything at /settings: the list of pages, and each page as its owner declares it. */
export default function SettingsFrame() {
  const { t } = useErpText();
  const { tenantTo } = useTenantNav();
  const settings = useSettings();
  const [id, ...rest] = (useParams()["*"] ?? "").split("/").filter(Boolean);

  if (settings.isPending) {
    return !id ? (
      <div className="max-w-[60rem]" role="status" aria-label={t("جاري التحميل")}>
        <h1 className="mb-5 text-2xl font-semibold">{t("إعدادات المحل")}</h1>
        <Skeleton className="h-13 w-full rounded-lg" />
        <div className="mt-8 grid gap-x-10 gap-y-5 lg:grid-cols-2">{Array.from({ length: 6 }, (_, i) => <Skeleton key={i} className="h-28 w-full rounded-lg" />)}</div>
      </div>
    ) : (
      <div className={cn(LINE, "space-y-5")} role="status" aria-label={t("جاري التحميل")}>
        <h1 className="sr-only">{t("الإعدادات")}</h1>
        <Skeleton className="h-9 w-48 max-lg:hidden" /><Skeleton className="h-5 w-72 max-w-full" /><Skeleton className="h-52 w-full rounded-lg" /><Skeleton className="h-36 w-full rounded-lg" />
      </div>
    );
  }
  if (settings.isError) return <div className={LINE}><h1 className="sr-only">{t("الإعدادات")}</h1><ErrorBox message={t("الإعدادات ماتحمّلتش.")} onRetry={() => settings.refetch()} /></div>;
  const { pages } = settings.data;
  if (!pages.length) return <Nothing icon={<Lock />} title={t("مفيش إعدادات تخص دورك")} text={t("اللي بيغيّر إعدادات المحل هو صاحبه أو مدير معاه الصلاحية.")} />;
  if (!id) return <SettingsHome answer={settings.data} />;
  const page = pages.find((p) => p.id === id);
  if (!page) {
    return (
      <Nothing icon={<CircleHelp />} title={t("الصفحة دي مش هنا")} text={t("يا إما اسمها اتغيّر، أو الوحدة بتاعتها مقفولة، أو دورك مايفتحهاش.")}>
        <Button className="h-11 px-4 md:h-10" nativeButton={false} render={<Link to={tenantTo("/settings")} />}>{t("ارجع للإعدادات")}</Button>
      </Nothing>
    );
  }
  if (page.to) return <Navigate to={tenantTo(page.to)} replace />;
  return <Page key={page.id} page={page} answer={settings.data} path={rest.join("/")} />;
}

function Nothing({ icon, title, text, children }: { icon: React.ReactNode; title: string; text: string; children?: React.ReactNode }) {
  return (
    <Empty className="mx-auto mt-16 max-w-md border border-dashed">
      <EmptyHeader><EmptyMedia variant="icon">{icon}</EmptyMedia><EmptyTitle><h1>{title}</h1></EmptyTitle><EmptyDescription>{text}</EmptyDescription></EmptyHeader>
      {children && <EmptyContent>{children}</EmptyContent>}
    </Empty>
  );
}

function Page({ page, answer, path }: { page: SettingsPageInfo; answer: SettingsAnswer; path: string }) {
  const { t, tf, en } = useErpText();
  const tx = useDeclared();
  const qc = useQueryClient();
  const key = useSettingsKey();
  const body = useRef<HTMLDivElement>(null);
  const at = useSearchParams()[0].get("at");

  const sections = answer.sections.filter((s) => s.page === page.id);
  const byName = new Map(sections.flatMap((s) => s.settings).map((s) => [s.name, s]));
  // What was typed or chosen; a change is what differs from what is kept.
  const [draft, setDraft] = useState<Values>({});
  const [problems, setProblems] = useState<Record<string, string>>({});
  const changes: Values = {};
  for (const [name, raw] of Object.entries(draft)) {
    const setting = byName.get(name), value = setting ? toValue(setting, raw) : raw;
    if (value !== answer.values[name]) changes[name] = value;
  }
  const count = Object.keys(changes).length;
  const set = useCallback((name: string, value: SettingValue) => {
    setDraft((old) => ({ ...old, [name]: value }));
    setProblems(({ [name]: _, ...others }) => others);
  }, []);
  const discard = () => { setDraft({}); setProblems({}); save.reset(); };

  // A view that saves by itself says when it holds something unsaved.
  const [busyViews, setBusyViews] = useState<Record<string, boolean>>({});
  const leaving = useLeaving(count > 0 || Object.values(busyViews).some(Boolean));

  const save = useMutation({
    mutationFn: () => api.put<{ values: Values }>("/settings/values", { values: changes }),
    onSuccess: ({ values }) => {
      qc.setQueryData<SettingsAnswer>(key, (old) => old && { ...old, values });
      setDraft({});
      setProblems({});
      // Any screen may read what was changed, and this one can't know which; the first page's lines too.
      void qc.invalidateQueries();
      void refreshShop();
    },
    onError: (e) => {
      leaving.stay();
      const refused = (e instanceof ApiError && (e.body as { problems?: Record<string, { ar: string; en: string }> } | undefined)?.problems) || {};
      setProblems(Object.fromEntries(Object.entries(refused).map(([name, why]) => [name, en ? why.en : why.ar])));
    },
  });
  const first = Object.keys(problems)[0];
  useEffect(() => {
    if (first) goTo(field(body.current, first));
  }, [first, save.submittedAt]);

  // The bar comes up over the foot of the page: what is being changed there moves out from under it.
  const changed = count > 0;
  useEffect(() => {
    if (changed) body.current?.querySelector("[data-setting]:focus-within")?.scrollIntoView({ block: "nearest" });
  }, [changed]);

  const [saved, setSaved] = useState(false);
  useEffect(() => {
    if (!save.isSuccess) return;
    setSaved(true);
    const timer = setTimeout(() => setSaved(false), 2500);
    return () => clearTimeout(timer);
  }, [save.isSuccess, save.submittedAt]);

  const mayRun = count > 0 && !save.isPending, run = save.mutate;
  useEffect(() => {
    const press = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey) || e.key.toLowerCase() !== "s") return;
      e.preventDefault();
      if (mayRun) run();
    };
    window.addEventListener("keydown", press);
    return () => window.removeEventListener("keydown", press);
  }, [mayRun, run]);

  // ?at=<name> opens the page at that setting, lit for a moment.
  const [lit, setLit] = useState(at);
  useEffect(() => {
    if (!at) return;
    setLit(at);
    goTo(field(body.current, at));
    const timer = setTimeout(() => setLit(null), 2000);
    return () => clearTimeout(timer);
  }, [at]);

  const values = { ...answer.values, ...draft };
  const toWrite = new Set(answer.checks.flatMap((c) => (c.done ? [] : c.missing ?? [])));
  const view = (name: string) => {
    const View = viewNamed(name);
    return View && (
      <Suspense fallback={<Skeleton className="h-64 w-full" />}>
        <View values={values} set={set} problems={problems} path={path} onDirty={(dirty) => setBusyViews((old) => (!!old[name] === dirty ? old : { ...old, [name]: dirty }))} />
      </Suspense>
    );
  };
  // What the page makes, beside it; the section one works in says which.
  const beside = useBeside();
  const makes = page.preview ? sections.filter((s) => s.preview) : [];
  const [making, setMaking] = useState(() => sections.find((s) => s.settings.some((x) => x.name === at) || `${page.id}/${s.id}` === at)?.id ?? "");
  const [looking, setLooking] = useState(false);
  const preview = makes.length > 0 && (
    <Preview page={page} sections={makes} answer={answer} shown={making} onShow={setMaking}
      values={Object.fromEntries(sections.flatMap((s) => s.settings).filter((s) => s.type !== "link" && s.type !== "fact").map((s) => [s.name, toValue(s, values[s.name])]))} />
  );
  const workIn = (e: React.FocusEvent) => {
    const id = (e.target as HTMLElement).closest<HTMLElement>("[data-section]")?.dataset.section;
    const section = makes.find((s) => id === `${page.id}/${s.id}`);
    if (section) setMaking(section.id);
  };
  const failed = save.isError && !count ? "" : save.isError && (first ? t("بص على الخانة اللي بالأحمر.") : (save.error as Error).message || t("ماتحفظش. جرّب تاني."));

  return (
    // The page fills the height, so that the bar is at the foot of the screen even on a short one.
    <div className="-mb-6 flex min-h-[calc(100svh-3.5rem-1.5rem)] flex-col">
      <div ref={body} className={cn(WIDE, "w-full flex-1 space-y-5 pb-10")}>
        <header className="-mt-1 lg:mt-0">
          {/* On a phone the bar on top says it (SettingsNav.tsx). */}
          <h1 className="text-2xl font-semibold max-lg:sr-only">{tx(page, "title")}</h1>
          <p className="max-w-[62ch] text-sm leading-relaxed text-muted-foreground lg:mt-1">{tx(page, "intro")}</p>
        </header>
        {page.view && view(page.view)}
        {preview && !beside && (
          <Button variant="outline" className="h-11 w-full bg-card sm:w-auto sm:px-5" onClick={() => setLooking(true)}><Receipt className="size-4.5" aria-hidden />{tx(page.preview!, "open")}</Button>
        )}
        <div className={cn(preview && beside && "grid grid-cols-[minmax(0,1fr)_23.5rem] items-start gap-7")}>
          <div className="space-y-5" onFocus={workIn}>
            {sections.map((section) => (
              <Section key={section.id} section={section} answer={answer} view={section.view && view(section.view)} open={at === `${page.id}/${section.id}` || section.settings.some((s) => s.name === at || problems[s.name])}
                row={(s, partner) => <SettingRow key={s.name} setting={s} value={values[s.name]} onChange={(v) => set(s.name, v)} problem={problems[s.name]} lit={lit === s.name}
                  idle={!!s.needs && values[s.needs] !== true} asked={!!answer.values[s.name] || toWrite.has(s.name)}
                  beside={section.beside && { column: section.beside, setting: partner, ...(partner && { value: values[partner.name], problem: problems[partner.name], lit: lit === partner.name }), onChange: (v) => partner && set(partner.name, v) }} />} />
            ))}
          </div>
          {preview && beside && <aside aria-label={tx(page.preview!, "title")} className="sticky top-22 max-h-[calc(100dvh-7rem)]">{preview}</aside>}
        </div>
      </div>
      {preview && !beside && (
        <Sheet open={looking} onOpenChange={setLooking}>
          <SheetContent side="bottom" className="max-h-[92dvh] gap-0 overflow-auto rounded-t-xl pb-[env(safe-area-inset-bottom)]">
            <SheetHeader className="pb-1"><SheetTitle>{tx(page.preview!, "title")}</SheetTitle></SheetHeader>
            <div className="px-4 pb-4">{preview}</div>
          </SheetContent>
        </Sheet>
      )}

      {(count > 0 || saved) && (
        <div className="sticky bottom-0 z-20 -mx-4 flex flex-wrap items-center justify-end gap-x-3 gap-y-2 border-t border-border bg-card px-4 pt-3 pb-[calc(0.75rem+env(safe-area-inset-bottom))] shadow-[0_-6px_20px_rgb(38_35_33/0.06)] md:-mx-6 md:px-6 lg:-mx-[25px] lg:px-[25px]">
          <p role={failed ? "alert" : "status"} className={cn("me-auto text-sm font-medium max-sm:w-full", failed && "text-destructive-ink")}>
            {failed || (count === 0 ? t("اتحفظ") : count === 1 ? t("تغيير واحد مش محفوظ") : tf("{n} تغييرات مش محفوظة", { n: count }))}
          </p>
          {count > 0 && <>
            <Button variant="ghost" className="h-11 md:h-10" disabled={save.isPending} onClick={discard}>{t("تراجع")}</Button>
            <Button className="h-11 min-w-28 max-sm:flex-1 md:h-10" disabled={save.isPending} onClick={() => save.mutate()}>{save.isPending ? t("بنحفظ…") : t("احفظ")}</Button>
          </>}
        </div>
      )}

      <AlertDialog open={leaving.waiting} onOpenChange={(open) => { if (!open) leaving.stay(); }}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t("تخرج من غير ما تحفظ؟")}</AlertDialogTitle>
            <AlertDialogDescription>{t("التغييرات اللي عملتها في الصفحة دي هتضيع.")}</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <Button variant="ghost" onClick={leaving.stay}>{t("كمّل تعديل")}</Button>
            <Button variant="outline" onClick={() => { leaving.leave(); discard(); setBusyViews({}); }}>{t("اخرج من غير حفظ")}</Button>
            {count > 0 && !Object.values(busyViews).some(Boolean) && <Button onClick={() => { leaving.leave(); save.mutate(); }}>{t("احفظ واخرج")}</Button>}
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}

function goTo(row: HTMLElement | null | undefined) {
  row?.scrollIntoView({ block: "center" });
  row?.querySelector<HTMLElement>("input:not([type=file]), textarea, [role=switch], [data-control]")?.focus({ preventScroll: true });
}

function field(root: HTMLElement | null, name: string) {
  return root?.querySelector<HTMLElement>(`[data-setting="${CSS.escape(name)}"], [data-section="${CSS.escape(name)}"]`);
}

function Section({ section, answer, view, row, open }: {
  section: SettingsSection; answer: SettingsAnswer; view: React.ReactNode; row: (setting: Setting, partner?: Setting) => React.ReactNode; open: boolean;
}) {
  const { tf, en } = useErpText();
  const tx = useDeclared();
  const shown = useShown();
  const [unfolded, setUnfolded] = useState(open);
  useEffect(() => { if (open) setUnfolded(true); }, [open]);
  const id = `section-${section.id}`, note = tx(section, "note");

  // A switch about a field stands beside it; one whose field isn't here has a line of its own.
  const partnerOf = (name: string) => section.settings.find((s) => s.beside === name);
  const lines = section.settings.filter((s) => !s.beside || !section.settings.some((x) => x.name === s.beside));
  const column = section.beside && lines.some((s) => partnerOf(s.name)) && <span className={cn(COLUMN, "shrink-0 text-[13px] text-muted-foreground max-md:hidden")}>{tx(section.beside, "title")}</span>;

  // Settings of other pages that matter here too: each is shown as it is, and changed in its own place.
  const here = `${section.page}/${section.id}`;
  const elsewhere = answer.sections.flatMap((s) => s.settings.filter((x) => x.also_on?.includes(here)).map((x) => ({ setting: x, page: answer.pages.find((p) => p.id === s.page)! })));

  // A line that holds no setting is no panel: it says where something is.
  if (note && !tx(section, "title") && !view && !section.settings.length && !elsewhere.length) {
    return <p data-section={here} className={cn(LINE, "text-[13px] leading-relaxed text-muted-foreground transition-colors duration-1000")}>{note}</p>;
  }

  const rows = (note || section.settings.length > 0 || elsewhere.length > 0) && (
    <>
      {note && (
        <div className="space-y-1 border-t border-border px-4 py-3.5 leading-relaxed first:border-t-0 sm:px-5">
          {note.split("\n").map((line, i) => <p key={line} className={i ? "text-[13px] text-muted-foreground" : "text-sm"}>{line}</p>)}
        </div>
      )}
      {lines.map((s) => row(s, partnerOf(s.name)))}
      {elsewhere.map(({ setting, page }) => (
        <GoRow key={setting.name} to={`/settings/${page.id}?at=${setting.name}`} label={tx(setting, "label")} help={tf("من صفحة «{page}»", { page: tx(page, "title") })} now={shown(setting, answer.values[setting.name])} />
      ))}
    </>
  );
  const name = tx(section, "title");
  // One setting says what it is itself: a heading over it would say the same twice.
  const alone = !note && !view && section.settings.length + elsewhere.length === 1;
  const title = name && !alone && <h2 id={id} className="text-base font-semibold">{name}</h2>;

  if (section.advanced) {
    return (
      <section data-section={here} aria-labelledby={id} className={cn(PANEL, !view && LINE)}>
        <button type="button" aria-expanded={unfolded} onClick={() => setUnfolded(!unfolded)}
          className="flex min-h-14 w-full items-center justify-between gap-4 px-4 text-start focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring sm:px-5">
          <span id={id} className="shrink-0 text-base font-semibold">{name}</span>
          <span className="flex min-w-0 items-center gap-2.5 text-muted-foreground">
            {!unfolded && <span className="truncate text-[13px]">{lines.map((s) => tx(s, "label")).join(en ? ", " : "، ")}</span>}
            <ChevronDown className={cn("size-4 shrink-0 transition-transform", unfolded && "rotate-180")} aria-hidden />
          </span>
        </button>
        {unfolded && <div className="border-t border-border">{column && <div className="flex justify-end px-5 pt-3 pb-2 max-md:hidden">{column}</div>}{rows}{view}</div>}
      </section>
    );
  }
  return (
    <section data-section={here} aria-labelledby={title ? id : undefined} className="space-y-3 empty:hidden">
      {rows ? <div className={cn(PANEL, LINE)}>{title && <div className="flex items-baseline justify-between gap-6 border-b border-border px-4 pt-3.5 pb-2.5 sm:px-5">{title}{column}</div>}<div>{rows}</div></div> : title}
      {view}
    </section>
  );
}
