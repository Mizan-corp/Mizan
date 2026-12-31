import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, Loader2 } from "lucide-react";
import { Fragment, Suspense, useCallback, useEffect, useId, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Button } from "@/components/kit/button";
import { Switch } from "@/components/kit/switch";
import { useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { nearDateTime } from "@/lib/format";
import { cn } from "@/lib/utils";
import { moduleDefinitions } from "@app/framework/registry";
import { useDeclared, useSettings } from "@app/framework/settings/data";
import { useWithin } from "@app/framework/settings/place";
import { GoRow, HELP, LINE, PANEL, ROW, RowsLoading, SWITCH } from "@app/framework/settings/SettingRow";
import type { SettingsAnswer, SettingsViewProps } from "@app/framework/settings/types";
import { useErpText } from "@app/lib/erpStrings";
import { iconFor } from "@app/lib/nav";
import { TenantLink, useTenantNav } from "@app/lib/tenant";
import { useModulesStore } from "@app/stores/modules";
import "../marketplaceStrings";

interface Said { ar: string; en: string }
interface Press { name: string; on: boolean }
interface Work { names: string[]; text: string; text_en: string; at: string | null; to: string | null; open: string | null; open_en: string | null }
interface Unfinished { name: string; of: Said | null; work: Work[] }
/** An area of the work, or something inside one: as it is with what was pressed (`on`), and as it is kept (`was`). */
export interface Line {
  name: string; label: Said; about: Said; intro: Said | null; icon: string; on: boolean; was: boolean; may_close: boolean;
  because: { kind: "needed" | "back" | "gone"; name: Said } | null; says: Said | null; inside: Line[];
}
export interface Shape { lines: Line[]; always: Said[]; presses: Press[]; changes: { name: string; label: Said | null; on: boolean }[]; unfinished: Unfinished | null }

const PATH = "/modules/shape", KEY = ["modules", "shape"];
const BUTTON = "h-11 shrink-0 bg-card px-4 md:h-10";
const SHOWN = 3;

/** The settings page that holds most of a module's settings. */
function pageOf(module: string, { pages, sections }: SettingsAnswer) {
  const held = (page: string) => sections.filter((s) => s.page === page).flatMap((s) => s.settings)
    .filter((s) => s.name.startsWith(`${module}.`) && s.type !== "link" && s.type !== "notice").length;
  return pages.map((page) => ({ page, n: held(page.id) })).sort((a, b) => b.n - a.n).find((p) => p.n)?.page;
}

/** «شكل الشغل»: the areas of the shop's work, each on or off, and what is inside one. The server says what follows from
 * every press (framework/shape.py); nothing changes until it is saved. */
export default function ShapePage({ path, onWork }: SettingsViewProps) {
  const { t, tf, en } = useErpText();
  const { toast } = useToast();
  const qc = useQueryClient();
  const kept = useQuery({ queryKey: KEY, queryFn: () => api.get<Shape>(PATH) });
  const fetchModules = useModulesStore((s) => s.fetchModules);
  const [draft, setDraft] = useState<Shape | null>(null);
  const [pressing, setPressing] = useState("");
  const [saving, setSaving] = useState(false);
  const [told, setTold] = useState("");
  const [justOn, setJustOn] = useState<string[]>([]);
  const body = useRef<HTMLDivElement>(null);
  const say = (words: Said) => (en ? words.en : words.ar);
  const names = (list: Said[]) => list.map(say).join(en ? ", " : "، ");
  const page = draft ?? kept.data;
  const changes = draft?.changes.filter((c) => c.label) ?? [];
  const what = changes.map((c) => `${c.name}:${c.on}`).join();

  const look = useCallback((presses: Press[]) => api.post<Shape>(`${PATH}/look`, { presses }), []);
  const press = async (line: Line, on: boolean) => {
    setPressing(line.name);
    try {
      const seen = await look([...(draft?.presses ?? []), { name: line.name, on }]);
      setDraft(seen.changes.length || seen.unfinished ? seen : null);
      setTold(seen.unfinished ? "" : tf(on ? "{name}: هيشتغل. لسه ماتحفظش." : "{name}: هيتقفل. لسه ماتحفظش.", { name: say(line.label) }));
    } catch (e) {
      toast("error", (e as Error).message || t("ماتمّتش. جرّب تاني."));
    } finally {
      setPressing("");
    }
  };
  // Its line may have moved to the other list: whoever pressed it is still on it.
  const last = useRef("");
  if (pressing) last.current = pressing;
  useEffect(() => {
    if (pressing || !last.current) return;
    body.current?.querySelector<HTMLElement>(`[data-press="${last.current}"]`)?.focus();
    last.current = "";
  }, [pressing]);

  useEffect(() => {
    if (!draft || !changes.length) return onWork(null);
    const list = (on: boolean) => names(changes.filter((c) => c.on === on).map((c) => c.label!));
    onWork({
      count: changes.length,
      says: <dl className="space-y-1">{[[t("هيظهر"), list(true)], [t("هيستخبى"), list(false)]].map(([label, value]) => value && (
        <div key={label} className="flex gap-1.5"><dt className="shrink-0 font-medium">{label}:</dt><dd className="text-muted-foreground">{value}</dd></div>
      ))}</dl>,
      save: async () => {
        setSaving(true); // nothing is pressed meanwhile
        try {
          qc.setQueryData(KEY, await api.put<Shape>(PATH, { presses: draft.presses, expects: draft.changes.map((c) => c.name) }));
        } catch (e) {
          setDraft(await look(draft.presses).catch(() => draft)); // as it is now, whoever changed it
          throw e;
        } finally {
          setSaving(false);
        }
        setDraft(null);
        setJustOn(draft.changes.filter((c) => c.on).map((c) => c.name));
        void fetchModules(); // the menu and the routes
      },
      discard: () => { setDraft(null); setTold(t("رجعنا زي ما كانت")); },
    });
    // What it says and saves follows from what would change.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [what, draft, onWork, en]);
  useEffect(() => () => onWork(null), [onWork]);

  if (kept.isPending) return <RowsLoading panels={path ? [2, 2] : [6, 4]} />;
  if (!page) {
    return (
      <div role="alert" className={cn(PANEL, LINE, "flex flex-wrap items-center justify-between gap-3 p-4 text-sm")}>
        {t("شكل الشغل ماتحمّلش.")}<Button variant="outline" className={BUTTON} onClick={() => void kept.refetch()}>{t("جرّب تاني")}</Button>
      </div>
    );
  }
  const shared = { press, pressing, resting: !!pressing || saving, unfinished: page.unfinished };
  const area = path ? page.lines.find((l) => l.name === path) : undefined;
  return (
    <div ref={body} className={cn("space-y-5", LINE)}>
      <p role="status" className="sr-only">{told}</p>
      {area ? <Inside area={area} {...shared} /> : (
        <>
          <Lines title={t("شغّال عندك")} lines={page.lines.filter((l) => l.on)} {...shared}>
            {page.always.length > 0 && <div className={ROW}><p className="font-medium">{t("موجود دايمًا")}</p><p className={HELP}>{names(page.always)}.</p></div>}
          </Lines>
          <Lines title={t("تقدر تشغّله")} lines={page.lines.filter((l) => !l.on)} {...shared} />
        </>
      )}
      {moduleDefinitions.map(({ id, turnedOn: Waiting }) => Waiting && justOn.includes(id)
        ? <Suspense key={id} fallback={null}><Waiting onClose={() => setJustOn((names) => names.filter((name) => name !== id))} /></Suspense> : null)}
    </div>
  );
}

interface Pressable { press: (line: Line, on: boolean) => Promise<void>; pressing: string; resting: boolean; unfinished: Unfinished | null }

function Lines({ title, lines, children, ...shared }: { title: string; lines: Line[]; children?: React.ReactNode } & Pressable) {
  const id = useId();
  if (!lines.length && !children) return null;
  return (
    <section aria-labelledby={id} className={PANEL}>
      <h2 id={id} className="px-4 pt-3.5 pb-2.5 text-base font-semibold sm:px-5">{title}</h2>
      {lines.map((line) => <AreaRow key={line.name} line={line} {...shared} />)}
      {children}
    </section>
  );
}

function AreaRow({ line, ...shared }: { line: Line } & Pressable) {
  const { en } = useErpText();
  const { tenantTo } = useTenantNav();
  const Icon = iconFor(line.icon), Go = en ? ChevronRight : ChevronLeft;
  const words = (
    <>
      <Icon className="size-5 shrink-0 text-muted-foreground" aria-hidden />
      <span className="min-w-0 flex-1">
        <span className="block font-medium">{en ? line.label.en : line.label.ar}</span>
        <span className={cn("block", HELP)}>{en ? line.about.en : line.about.ar}</span>
      </span>
    </>
  );
  if (line.on && line.inside.length) {
    return (
      <div className="border-t border-border">
        <Link to={tenantTo(`/settings/work/${line.name}`)} data-press={line.name}
          className="flex items-center gap-3.5 px-4 py-3.5 text-sm leading-relaxed transition-colors hover:bg-muted/60 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring sm:px-5">
          {words}<Go className="size-4.5 shrink-0 text-muted-foreground" aria-hidden />
        </Link>
        <Follows line={line} unfinished={shared.unfinished} className="px-4 pb-3.5 ps-12.5 sm:px-5 sm:ps-13.5" />
      </div>
    );
  }
  return (
    <div className={ROW}>
      <div className="flex items-center gap-3.5">{words}<Turn line={line} {...shared} /></div>
      <Follows line={line} unfinished={shared.unfinished} className="ps-8.5" />
    </div>
  );
}

/** The button of an area. */
function Turn({ line, all, press, pressing, resting }: { line: Line; all?: boolean } & Pressable) {
  const { t, tf, en, named } = useErpText();
  if (line.on && !line.may_close) return null;
  const name = en ? line.label.en : line.label.ar;
  return (
    <Button variant="outline" className={BUTTON} data-press={line.name} disabled={resting} onClick={() => void press(line, !line.on)}
      aria-label={tf(!line.on ? "شغّل {name}" : all ? "اقفل الكل في {name}" : "اقفل {name}", { name })}>
      {pressing === line.name && <Loader2 className="size-4 animate-spin" aria-hidden />}{line.on && !all ? named("اقفل", "Turn off") : t(line.on ? "اقفل الكل" : "شغّل")}
    </Button>
  );
}

const BECAUSE = {
  needed: "هيشتغل كمان: لازم عشان «{name}».",
  back: "هيرجع كمان: اتقفل مع «{name}».",
  gone: "هيتقفل كمان: مابيشتغلش من غير «{name}».",
};

/** What a press does, under the line it does it to: why it goes along, what will happen, and what has to be finished first. */
function Follows({ line, unfinished, className }: { line: Line; unfinished: Unfinished | null; className?: string }) {
  const { t, tf, en, named } = useErpText();
  const say = (words: Said) => (en ? words.en : words.ar);
  const stop = unfinished?.name === line.name ? unfinished : null;
  const Here = line.was && !line.on ? moduleDefinitions.find((m) => m.id === line.name)?.openWork : undefined;
  if (!line.because && !line.says && !stop && !Here) return null;
  const links = [...new Map(stop?.work.filter((w) => w.to).map((w) => [w.to!, w])).values()];
  return (
    <div className={cn("mt-1 space-y-1 text-[13px] leading-relaxed", className)}>
      {line.because && <p className="font-medium text-primary">{tf(BECAUSE[line.because.kind], { name: say(line.because.name) })}</p>}
      {line.says && <p className="font-medium text-primary">{say(line.says)}</p>}
      {stop && (
        <div role="alert" className="text-warning-ink">
          <p>{stop.of && `${tf("«{name}» مابيشتغلش من غيره.", { name: say(stop.of) })} `}{t("خلّص ده الأول:")}</p>
          <ul className="list-disc ps-4">
            {stop.work.slice(0, SHOWN).map((w, i) => (
              <li key={i}>{w.names.map((name, j) => <Fragment key={j}><bdi className="font-medium">{name}</bdi> · </Fragment>)}{named(w.text, w.text_en).replace("{at}", w.at ? nearDateTime(w.at) : "")}</li>
            ))}
          </ul>
          {stop.work.length > SHOWN && <p>{tf("و {n} كمان", { n: stop.work.length - SHOWN })}</p>}
          {links.map((w) => (
            <TenantLink key={w.to} to={w.to!} className="me-4 inline-flex min-h-11 items-center font-medium underline underline-offset-4 focus-visible:outline-2 focus-visible:outline-ring md:min-h-8">{named(w.open!, w.open_en)}</TenantLink>
          ))}
        </div>
      )}
      {Here && <Suspense fallback={null}><Here /></Suspense>}
    </div>
  );
}

/** An area opened: what can be used in it besides what is always there. */
function Inside({ area, ...shared }: { area: Line } & Pressable) {
  const { t, tf, en } = useErpText();
  const tx = useDeclared();
  const settings = useSettings();
  const id = useId();
  const say = (words: Said) => (en ? words.en : words.ar);
  useWithin(say(area.label), "/settings/work", area.intro ? say(area.intro) : "");
  const page = settings.data && pageOf(area.name, settings.data);
  return (
    <>
      {area.inside.length > 0 && (
        <section aria-labelledby={id} className={PANEL}>
          <h2 id={id} className="px-4 pt-3.5 pb-2.5 text-base font-semibold sm:px-5">{t("كمان تقدر تستخدم")}</h2>
          {area.inside.map((line) => (
            <div key={line.name} className={cn(ROW, "flex items-center justify-between gap-6")}>
              <div className="min-w-0">
                <label htmlFor={`${id}-${line.name}`} className="font-medium">{say(line.label)}</label>
                <div id={`${id}-${line.name}-about`}><p className={HELP}>{say(line.about)}</p><Follows line={line} unfinished={shared.unfinished} /></div>
              </div>
              <Switch id={`${id}-${line.name}`} data-press={line.name} aria-describedby={`${id}-${line.name}-about`} checked={line.on} aria-busy={shared.pressing === line.name}
                disabled={shared.resting || (line.on && !line.may_close)} onCheckedChange={(on) => void shared.press(line, on)} className={cn(SWITCH, "shrink-0")} />
            </div>
          ))}
        </section>
      )}
      <div className={PANEL}>
        {page && <GoRow to={`/settings/${page.id}`} label={tx(page, "title")} help={tx(page, "intro")} />}
        <div className={ROW}>
          <div className="flex items-center justify-between gap-6">
            <div className="min-w-0">
              <p className="font-medium">{area.on ? tf("مش محتاج {name} خالص؟", { name: say(area.label) }) : say(area.label)}</p>
              <p className={HELP}>{t(area.on ? "بيستخبى من عند الكل، وكل اللي سجّلته بيفضل." : "هيستخبى من عند الكل لما تحفظ، وكل اللي سجّلته بيفضل.")}</p>
            </div>
            <Turn line={area} all {...shared} />
          </div>
          <Follows line={area} unfinished={shared.unfinished} />
        </div>
      </div>
    </>
  );
}
