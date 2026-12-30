import { ArrowLeft, ArrowRight, ChevronDown, CircleAlert, ExternalLink, Search } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { cn } from "@/lib/utils";
import { Button } from "@/components/kit/button";
import { iconFor } from "@app/lib/nav";
import { useErpText } from "@app/lib/erpStrings";
import { useTenantNav } from "@app/lib/tenant";
import { useDeclared, useSettings } from "./data";
import { FindBox } from "./FindBox";
import { usePlace } from "./place";
import { addressOf } from "./search";
import type { SettingsPageInfo } from "./types";

/** On a phone, a page's own bar: back to the list, the page's name (or that of what is open in it), search. */
export function SettingsBar() {
  const { t, tf, en } = useErpText();
  const tx = useDeclared();
  const { tenantTo, isPathActive } = useTenantNav();
  const page = useSettings().data?.pages.find((p) => isPathActive(`/settings/${p.id}`));
  const within = usePlace();
  const Back = en ? ArrowLeft : ArrowRight;
  return (
    <header className="no-print sticky top-0 z-30 flex h-14 items-center gap-1 border-b border-border bg-card px-1.5 lg:hidden">
      <Link to={tenantTo(within?.back ?? "/settings")} aria-label={within && page ? tf("ارجع لـ{page}", { page: tx(page, "title") }) : t("ارجع للإعدادات")}
        className="grid size-11 shrink-0 place-items-center rounded-lg text-primary transition hover:bg-muted focus-visible:outline-2 focus-visible:outline-ring">
        <Back className="size-5" aria-hidden />
      </Link>
      {/* The page's heading, further down, is what a screen reader hears. */}
      <span aria-hidden className="min-w-0 flex-1 truncate font-semibold">{within?.title ?? (page ? tx(page, "title") : t("الإعدادات"))}</span>
      <Button variant="ghost" size="icon" className="size-11 text-primary" nativeButton={false} render={<Link to={tenantTo("/settings?q=")} aria-label={t("دوّر في الإعدادات")} />}><Search className="size-5" aria-hidden /></Button>
    </header>
  );
}

/** The settings' list, where the work's menu was. `back`: the screen of the work one came from. `find`: with
 * a search box, on every page but the first, which has its own. */
export function SettingsNav({ back, shop, find }: { back: string; shop: string; find?: boolean }) {
  const { t, en } = useErpText();
  const tx = useDeclared();
  const { tenantTo, isPathActive } = useTenantNav();
  const settings = useSettings();
  const pagesIn = (group: string) => settings.data!.pages.filter((p) => p.group === group);
  const navigate = useNavigate();
  const [text, setText] = useState("");
  // The first page shows what is found, and takes over the typing. Until the settings are there it has no box:
  // this one keeps what is typed.
  const ready = !!settings.data;
  const handOver = (typed: string) => {
    // One step back for the whole word: only its first letter leaves the page.
    if (typed.trim()) navigate(tenantTo(`/settings?q=${encodeURIComponent(typed)}`), { replace: window.location.pathname.endsWith("/settings") });
  };
  const search = (next: string) => {
    setText(next);
    if (ready) handOver(next);
  };
  useEffect(() => {
    if (ready && find) handOver(text);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready]);
  useEffect(() => { if (!find) setText(""); }, [find]);
  const [open, setOpen] = useState<Record<string, boolean>>({});
  // The list is longer than most screens: the open page's line is brought into sight.
  const list = useRef<HTMLElement>(null);
  const current = settings.data?.pages.find((p) => isPathActive(`/settings/${p.id}`))?.id;
  useEffect(() => {
    const box = list.current?.getBoundingClientRect(), at = list.current?.querySelector('[aria-current="page"]')?.getBoundingClientRect();
    if (box && at && (at.top < box.top || at.bottom > box.bottom)) list.current!.scrollTop += (at.top + at.bottom - box.top - box.bottom) / 2;
  }, [current]);
  const Back = en ? ArrowLeft : ArrowRight;
  const item = "flex min-h-[35px] items-center gap-3 rounded-[8px] px-3 text-sm text-sidebar-foreground transition-colors hover:bg-sidebar-accent hover:text-sidebar-accent-foreground focus-visible:outline-2 focus-visible:outline-sidebar-ring";

  const line = (page: SettingsPageInfo) => {
    const here = isPathActive(`/settings/${page.id}`);
    const Icon = iconFor(page.icon);
    return (
      <li key={page.id}>
        <Link to={tenantTo(addressOf(page))} aria-current={here ? "page" : undefined}
          className={cn(item, here && "bg-sidebar-accent font-medium text-sidebar-accent-foreground")}>
          <Icon className={cn("size-4 shrink-0", here && "text-sidebar-primary")} aria-hidden />
          <span className="truncate">{tx(page, "title")}</span>
          <span className="-ms-2 flex shrink-0 grow items-center justify-end gap-1 empty:hidden">
            {settings.data!.checks.some((c) => c.page === page.id && !c.done) && <CircleAlert className="size-4 text-warning-ink" role="img" aria-label={t("ناقص حاجة")} />}
            {page.to && <ExternalLink className="size-3.5 opacity-60" aria-hidden />}
          </span>
        </Link>
      </li>
    );
  };
  // What is a person's own, and no part of the shop's: at the foot of the list.
  const own = settings.data?.pages.filter((p) => !p.group) ?? [];

  return (
    <div className="flex h-full flex-col border-e border-sidebar-border bg-sidebar text-sidebar-foreground">
      <div className="flex h-14 shrink-0 items-center gap-2 border-b border-sidebar-border px-3">
        <Link to={back} aria-label={t("ارجع للشغل")} title={t("ارجع للشغل")}
          className="grid size-10 shrink-0 place-items-center rounded-lg transition hover:bg-sidebar-accent focus-visible:outline-2 focus-visible:outline-sidebar-ring">
          <Back className="size-5" aria-hidden />
        </Link>
        <Link to={tenantTo("/settings")} className="min-w-0 rounded-md leading-tight focus-visible:outline-2 focus-visible:outline-sidebar-ring">
          <span className="block font-bold">{t("الإعدادات")}</span>
          <span className="block truncate text-[13px] text-sidebar-foreground/70">{shop}</span>
        </Link>
      </div>
      {find && <div className="shrink-0 px-3 pt-3"><FindBox value={text} onChange={search} /></div>}
      <nav ref={list} aria-label={t("الإعدادات")} className="flex-1 overflow-y-auto px-3 py-4">
        {settings.isPending && (
          <div className="grid gap-2 px-3" role="status" aria-label={t("جاري التحميل")}>
            {Array.from({ length: 8 }).map((_, i) => <div key={i} className="h-7 animate-pulse rounded-md bg-sidebar-accent/50" />)}
          </div>
        )}
        <ul className="grid grid-cols-1 gap-4">
          {settings.data?.groups.map((group) => {
            const pages = pagesIn(group.id);
            const shown = !group.folded || (open[group.id] ?? pages.some((p) => isPathActive(`/settings/${p.id}`)));
            const name = "px-3 text-[13px] font-medium text-sidebar-foreground/70";
            return (
              <li key={group.id}>
                {group.folded ? (
                  <button type="button" aria-expanded={shown} onClick={() => setOpen({ ...open, [group.id]: !shown })}
                    className={cn(name, "flex min-h-[35px] w-full items-center gap-1.5 rounded-[8px] hover:bg-sidebar-accent focus-visible:outline-2 focus-visible:outline-sidebar-ring")}>
                    {tx(group, "title")}<ChevronDown className={cn("size-4 transition-transform", shown && "rotate-180")} aria-hidden />
                  </button>
                ) : <p className={cn(name, "pb-1")}>{tx(group, "title")}</p>}
                {shown && (
                  <ul className="grid grid-cols-1 gap-0.5">
                    {pages.map(line)}
                  </ul>
                )}
              </li>
            );
          })}
        </ul>
      </nav>
      {own.length > 0 && <ul className="grid shrink-0 grid-cols-1 gap-0.5 border-t border-sidebar-border px-3 py-2.5">{own.map(line)}</ul>}
    </div>
  );
}
