import { Check, ChevronLeft, ChevronRight, CircleAlert, ExternalLink } from "lucide-react";
import { type KeyboardEvent, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useNavigationType, useSearchParams } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Button } from "@/components/kit/button";
import { iconFor } from "@app/lib/nav";
import { useErpText } from "@app/lib/erpStrings";
import { useTenantNav } from "@app/lib/tenant";
import { useDeclared, useSettingsKey, useShown } from "./data";
import { FindBox } from "./FindBox";
import { addressOf, entriesOf, type Entry, find, offered, marked, openAt } from "./search";
import { PANEL } from "./SettingRow";
import type { SettingsAnswer, SettingsPageInfo } from "./types";

const LEAD = "text-base font-semibold";

/** Words worth trying in the box, the likeliest first. Only those that find something here are offered. */
const TRY = { ar: ["طابعة", "خصم", "توصيل"], en: ["printer", "discount", "shipping"] };

/** The settings' first page: search, what the shop still has to finish, and every page with how it is set
 * now. What is typed is in the address (?q=), so Back returns to what was found. */
export function SettingsHome({ answer }: { answer: SettingsAnswer }) {
  const { t, tf, en } = useErpText();
  const { tenantTo } = useTenantNav();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const asked = params.get("q");
  const [text, setText] = useState(asked ?? "");
  const box = useRef<HTMLInputElement>(null), list = useRef<HTMLUListElement>(null);

  // Whoever came to search types right away. Back is to read what was found, not to type.
  const how = useNavigationType(), { key } = useLocation();
  useLayoutEffect(() => {
    if (asked === null || how === "POP") return;
    const input = box.current!;
    input.focus();
    input.setSelectionRange(input.value.length, input.value.length);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  // The address follows the box as one types; Back, Forward and links are the other way round. Drawn together:
  // set once the page is on the screen, it would undo what was pressed in between.
  const [at, setAt] = useState(key);
  if (at !== key) {
    setAt(key);
    if (how !== "REPLACE") setText(asked ?? "");
  }
  const ask = (next: string) => {
    setText(next);
    setParams(next.trim() ? { q: next } : {}, { replace: true });
  };

  const entries = useMemo(() => entriesOf(answer), [answer]);
  const found = useMemo(() => find(entries, text), [entries, text]);
  const words = useMemo(() => offered(entries, en ? TRY.en : TRY.ar), [entries, en]);
  const hint = words.length ? tf("جرّب: {words}", { words: words.join(en ? ", " : "، ") }) : t("اكتب اللي عايز تغيّره");

  const press = (e: KeyboardEvent) => {
    const links = [...(list.current?.querySelectorAll("a") ?? [])], at = links.indexOf(document.activeElement as HTMLAnchorElement);
    if (e.key === "Enter" && at < 0 && found[0]) { e.preventDefault(); navigate(tenantTo(openAt(found[0]))); }
    else if (e.key === "Escape" && text) { e.preventDefault(); ask(""); box.current?.focus(); }
    else if (e.key === "ArrowDown" && links.length) { e.preventDefault(); links[Math.min(at + 1, links.length - 1)].focus(); }
    else if (e.key === "ArrowUp" && at >= 0) { e.preventDefault(); (links[at - 1] ?? box.current)?.focus(); }
  };

  return (
    <div className="max-w-[60rem]">
      <h1 className="mb-5 text-2xl font-semibold">{t("إعدادات المحل")}</h1>
      <div onKeyDown={press}>
        <FindBox ref={box} large hint={hint} value={text} onChange={ask} />
        {text.trim() && <Found ref={list} answer={answer} found={found} text={text} onAll={() => { ask(""); box.current?.focus(); }} />}
      </div>
      {!text.trim() && <><ToFinish answer={answer} /><Now answer={answer} /></>}
    </div>
  );
}

/** What was found, each with where it is and how it is set. */
function Found({ answer, found, text, onAll, ref }: { answer: SettingsAnswer; found: Entry[]; text: string; onAll: () => void; ref: React.Ref<HTMLUListElement> }) {
  const { t, tf } = useErpText();
  const tx = useDeclared(), shown = useShown();
  const { tenantTo } = useTenantNav();
  const n = found.length;
  return (
    <>
      <p role="status" className={cn("mx-0.5 mt-4 mb-2 text-[13px] text-muted-foreground", !n && "sr-only")}>
        {n === 0 ? t("مفيش نتايج") : n === 1 ? t("نتيجة واحدة") : n === 2 ? t("نتيجتين") : tf(n <= 10 ? "{n} نتايج" : "{n} نتيجة", { n })}
      </p>
      {!n ? (
        <div className={cn(PANEL, "mt-4 px-4 py-4 text-sm sm:px-5")}>
          <p className="font-semibold break-words">{tf("مفيش إعداد لـ «{q}»", { q: text.trim() })}</p>
          <p className="mt-0.5 text-muted-foreground">{t("جرّب كلمة تانية، أو شوف")} <button type="button" onClick={onAll} className="rounded-sm text-primary underline underline-offset-4 focus-visible:outline-2 focus-visible:outline-ring">{t("كل الإعدادات")}</button></p>
        </div>
      ) : (
        <ul ref={ref} className={PANEL}>
          {found.map((entry) => {
            const { page, setting } = entry, group = answer.groups.find((g) => g.id === page.group);
            const value = setting && shown(setting, answer.values[setting.name]);
            return (
              <li key={entry.id} className="border-t border-border first:border-t-0">
                <Link to={tenantTo(openAt(entry))} className="flex gap-x-6 gap-y-1 px-4 py-3.5 text-sm transition-colors hover:bg-secondary/40 focus-visible:bg-secondary/40 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring max-sm:flex-col sm:items-start sm:justify-between sm:px-5">
                  <span className="min-w-0">
                    <span className="block font-medium">
                      {marked(tx(entry, "title"), text).map((p, i) => (p.hit ? <mark key={i} className="rounded-[3px] bg-warning/25 px-px text-inherit">{p.text}</mark> : p.text))}
                    </span>
                    <span className="block text-[13px] text-muted-foreground">{[group && tx(group, "title"), tx(page, "title")].filter(Boolean).join(" › ")}</span>
                  </span>
                  {page.to ? <ExternalLink className="size-4 shrink-0 text-muted-foreground max-sm:hidden" aria-hidden />
                    : value && <span className="min-w-0 truncate sm:max-w-[45%]"><bdi>{value}</bdi></span>}
                </Link>
              </li>
            );
          })}
        </ul>
      )}
    </>
  );
}

/** What the shop has to finish before it works well, while there is any. */
function ToFinish({ answer }: { answer: SettingsAnswer }) {
  const { t, en, named } = useErpText();
  const tx = useDeclared();
  const { tenantTo } = useTenantNav();
  const qc = useQueryClient(), key = useSettingsKey();
  // The button goes with its question: whoever pressed it goes on from what is left.
  const answered = useRef(false);
  useEffect(() => {
    if (!answered.current) return;
    answered.current = false;
    (document.getElementById("to-finish") ?? document.getElementById("set-now"))?.focus();
  }, [answer]);
  // "The shop has none": kept for the whole shop, and undone from the message that says so.
  const none = useMutation({
    mutationFn: (said: { page: string; none: boolean }) => api.put("/settings/none", said),
    onSuccess: (_, said) => {
      answered.current = said.none;
      void qc.invalidateQueries({ queryKey: key });
      if (said.none) toast.success(t("تمام، مش هنسأل عنه تاني."), { action: { label: named("رجّعه", "Undo"), onClick: () => none.mutate({ ...said, none: false }) } });
    },
    onError: (e) => toast.error((e as Error).message || t("ماتحفظش. جرّب تاني.")),
  });
  const todo = answer.checks.filter((c) => !c.done), done = answer.checks.filter((c) => c.done);
  if (!todo.length) return null;
  return (
    <section aria-labelledby="to-finish" className="mt-8">
      <h2 id="to-finish" tabIndex={-1} className={cn("outline-none", LEAD, "mb-2.5")}>{t("كمّل دول الأول")}</h2>
      <div className={PANEL}>
        <ul>
          {todo.map((c) => (
            <li key={c.page} className="flex items-center gap-3.5 border-t border-border px-4 py-3.5 text-sm first:border-t-0 sm:px-5">
              <CircleAlert className="size-5 shrink-0 text-warning-ink" aria-hidden />
              <div className="min-w-0 flex-1">
                <p className="font-medium">{tx(c, "title")}</p>
                <p className="text-[13px] leading-relaxed text-muted-foreground">{tx(c, "help")}</p>
                {c.none && (
                  <button type="button" disabled={none.isPending} onClick={() => none.mutate({ page: c.page, none: true })}
                    className="-ms-1 mt-0.5 min-h-11 rounded-md px-1 text-start text-[13px] text-muted-foreground underline underline-offset-3 hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring md:min-h-8">
                    {tx(c, "none")}
                  </button>
                )}
              </div>
              <Button variant="outline" className="h-11 shrink-0 bg-card px-4 md:h-10" nativeButton={false}
                render={<Link to={tenantTo(c.missing?.[0] ? `/settings/${c.page}?at=${c.missing[0]}` : addressOf(answer.pages.find((p) => p.id === c.page)!))} aria-label={`${t("كمّلها")}: ${tx(c, "title")}`} />}>{t("كمّلها")}</Button>
            </li>
          ))}
        </ul>
        {done.length > 0 && (
          <p className="flex items-center gap-2 border-t border-border px-4 py-3 text-[13px] text-muted-foreground sm:px-5">
            <Check className="size-4 shrink-0 text-success-ink" aria-hidden />{t("خلصت:")} {done.map((c) => tx(c, "name")).join(en ? ", " : "، ")}
          </p>
        )}
      </div>
    </section>
  );
}

/** Every page, and how it is set in one line: two columns of lines, and on a phone the list itself. */
function Now({ answer }: { answer: SettingsAnswer }) {
  const { t, en } = useErpText();
  const tx = useDeclared();
  const { tenantTo } = useTenantNav();
  const Go = en ? ChevronRight : ChevronLeft;
  const line = (page: SettingsPageInfo) => {
    const Icon = iconFor(page.icon), Leads = page.to ? ExternalLink : Go;
    const now = answer.now[page.id], amiss = answer.checks.some((c) => c.page === page.id && !c.done);
    return (
      <li key={page.id} className="border-t border-border">
        <Link to={tenantTo(addressOf(page))} className="group flex items-center gap-3 text-sm focus-visible:outline-2 focus-visible:outline-ring max-lg:min-h-15 max-lg:px-4 max-lg:py-2.5 max-lg:-outline-offset-2 max-lg:hover:bg-secondary/40 lg:py-2">
          <Icon className="size-5 shrink-0 text-muted-foreground lg:hidden" aria-hidden />
          <span className="min-w-0 flex-1 lg:flex lg:items-baseline lg:justify-between lg:gap-3">
            <span className="block font-medium lg:shrink-0 lg:underline-offset-4 lg:group-hover:text-primary lg:group-hover:underline">{tx(page, "title")}</span>
            {now && <span className={cn("block min-w-0 truncate text-[13px]", amiss ? "text-warning-ink" : "text-muted-foreground")}>{en ? now.en : now.ar}</span>}
          </span>
          <Leads className={cn("size-4 shrink-0 text-muted-foreground", !page.to && "lg:hidden", page.to && "lg:size-3.5 lg:opacity-60")} aria-hidden />
        </Link>
      </li>
    );
  };
  // Wide, the list beside it has it at its foot.
  const own = answer.pages.filter((p) => !p.group);
  return (
    <section aria-labelledby="set-now" className="mt-8">
      <h2 id="set-now" tabIndex={-1} className={cn("outline-none", LEAD, "mb-2.5")}>{t("متظبطة إزاي دلوقتي")}</h2>
      <div className="max-lg:space-y-3.5 lg:columns-2 lg:gap-x-10">
        {answer.groups.map((group) => (
          <section key={group.id} aria-labelledby={`group-${group.id}`} className="break-inside-avoid max-lg:overflow-hidden max-lg:rounded-lg max-lg:border max-lg:border-border max-lg:bg-card lg:pb-4.5">
            <h3 id={`group-${group.id}`} className="text-[13px] font-medium text-muted-foreground max-lg:px-4 max-lg:py-2.5 lg:py-1">{tx(group, "title")}</h3>
            <ul>
              {answer.pages.filter((p) => p.group === group.id).map(line)}
            </ul>
          </section>
        ))}
      </div>
      {own.length > 0 && <ul className="mt-3.5 overflow-hidden rounded-lg border border-border bg-card *:first:border-t-0 lg:hidden">{own.map(line)}</ul>}
    </section>
  );
}
