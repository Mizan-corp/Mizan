// /website: the site at a glance for a role that designs it (open it, edit it, which products show on it),
// with its pages and data folded under «متقدّم»; another role goes on to its first screen. The other
// screens are in screens.tsx.
import { ChevronDown, ExternalLink, Pencil } from "lucide-react";
import { Link, Navigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Button, buttonVariants } from "@/components/kit/button";
import { useI18nStore } from "@/i18n";
import { cn } from "@/lib/utils";
import { useAuth } from "@/stores/auth";
import { useTenantNav } from "@app/lib/tenant";
import { useUILang } from "@app/platform/site/studio/uiStrings";
import { createSitePagesClient, type PageSummary } from "@app/platform/site/studio/sitePages";
import { createDeliveryClient } from "@app/platform/site/simple/deliveryModel";
import { t, tf } from "@app/platform/site/simple/simpleStrings";
import { API_BASE, LIVE } from "./api";
import { openStudio, openStudioData } from "./studioLink";
import { WebsiteLayout } from "./WebsiteLayout";
import WebsitePublishedProducts from "./WebsitePublishedProducts";
import WebsiteTryOut from "./WebsiteTryOut";
import { CloseSite, SiteClosedNote, useSiteClosed } from "./WebsiteClosing";
import { WEBSITE_SCREENS } from "./websiteScreens";

/** Full height under a thumb, the kit's own beside a mouse. */
const TOUCH = "h-11 px-4 md:h-9 md:px-3";

/** The site's pages, and its public address once the home page is open to visitors. The Studio works in
 * another tab, so both are asked for again on coming back. */
function useSite() {
  const again = { ...LIVE, refetchOnWindowFocus: true } as const;
  const pages = useQuery({
    queryKey: ["website", "pages"],
    queryFn: async () => (await createSitePagesClient({ baseUrl: API_BASE }).listPages()).items,
    ...again,
  });
  const home = pages.data?.find((p) => p.is_home && p.status === "published");
  const address = useQuery({
    queryKey: ["website", "address", home?.id],
    queryFn: () => createSitePagesClient({ baseUrl: API_BASE }).getPublicAccess(home!.id),
    enabled: !!home,
    ...again,
  });
  const url = address.data?.enabled && address.data.url ? new URL("/", address.data.url).href : null;
  const state = pages.isError || address.isError ? "error"
    : pages.isPending || (home && address.isPending) ? "loading"
      : !pages.data.length ? "none" : url ? "live" : "hidden";
  return {
    state, url, pages: pages.data ?? [],
    retry: () => { void pages.refetch(); if (home) void address.refetch(); },
  } as const;
}

/** Said only while the shop set no delivery at all: the site then tells customers that it will be agreed. */
function DeliveryUnset() {
  const { tenantTo } = useTenantNav();
  const { data } = useQuery({
    queryKey: ["website", "delivery", "unset"],
    queryFn: () => createDeliveryClient({ baseUrl: API_BASE }).get(),
    ...LIVE,
  });
  if (!data || data.pickup.enabled || data.zones.some((z) => z.active)) return null;
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-card px-4 py-3">
      <p className="m-0 text-sm">{t("لسه ما حددتش مناطق التوصيل وأسعارها، فموقعك بيقول للعميل إنكم هتتفقوا عليه.")}</p>
      <Link to={tenantTo("/settings/delivery")} className={cn(buttonVariants({ variant: "outline" }), TOUCH)}>{t("حدّد التوصيل")}</Link>
    </div>
  );
}

/** The site's pages: names and addresses only, each row a way into the editor. */
function SitePages({ pages }: { pages: PageSummary[] }) {
  const locale = useI18nStore((s) => s.locale);
  const name = (page: PageSummary) =>
    page.titles[locale] ?? page.titles.ar ?? page.titles.en ?? Object.values(page.titles)[0] ?? page.slug;
  return (
    <ul aria-label={t("صفحات الموقع")} className="m-0 grid list-none gap-2 p-0 md:grid-cols-2 xl:grid-cols-3">
      {pages.map((page) => (
        <li key={page.id}>
          <button
            type="button"
            onClick={() => openStudio(page.id)}
            className="flex min-h-11 w-full items-center justify-between gap-3 rounded-lg border border-border bg-background px-3 py-2 text-start hover:bg-muted"
          >
            <span className="flex min-w-0 flex-col">
              <b className="truncate text-sm font-semibold">{name(page)}</b>
              <small dir="ltr" className="truncate text-start text-muted-foreground">/{page.slug}</small>
            </span>
            {page.status !== "published" && (
              <span className="shrink-0 text-xs text-muted-foreground">{t(page.status === "draft" ? "مسودة" : "مؤرشفة")}</span>
            )}
          </button>
        </li>
      ))}
    </ul>
  );
}

/** What an owner rarely needs here, closed until asked for. */
function Advanced({ pages }: { pages: PageSummary[] }) {
  const home = pages.find((p) => p.is_home) ?? pages[0];
  return (
    <details className="group rounded-lg border border-border bg-card">
      <summary className="flex min-h-11 cursor-pointer list-none items-center justify-between gap-3 px-4 py-2 text-sm [&::-webkit-details-marker]:hidden">
        <span><b className="font-semibold">{t("متقدّم")}</b> <span className="text-muted-foreground">· {t("صفحات الموقع وبياناته")}</span></span>
        <ChevronDown aria-hidden="true" className="size-4 shrink-0 transition-transform group-open:rotate-180" />
      </summary>
      <div className="flex flex-col gap-4 border-t border-border p-4">
        <SitePages pages={pages} />
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="m-0 text-sm text-muted-foreground">{t("اسم الموقع، والأقسام والخدمات اللي بتظهر عليه، بتتظبط من الاستوديو.")}</p>
          <Button type="button" variant="outline" className={TOUCH} onClick={() => openStudioData(home.id)}>{t("بيانات الموقع")}</Button>
        </div>
      </div>
    </details>
  );
}

function Site() {
  useUILang(); // the words below follow the language WebsiteLayout sets
  const can = useAuth((s) => s.can);
  const { state, url, pages, retry } = useSite();
  const closed = useSiteClosed() && state === "live";
  const build = state === "none" || state === "hidden";
  return (
    <WebsiteLayout
      screen="site"
      description={closed ? undefined : state === "live" ? tf("شغّال على {host}", { host: `\u2068${new URL(url!).host}\u2069` })
        : state === "hidden" ? t("موقعك لسه مش ظاهر للناس. كمّله وانشره.")
          : state === "none" ? t("لسه ما بنيتش موقعك.") : undefined}
      actions={
        <>
          {url && !closed && (
            <a href={url} target="_blank" rel="noopener noreferrer" className={cn(buttonVariants(), TOUCH)}>
              <ExternalLink data-icon="inline-start" aria-hidden="true" />
              {t("افتح موقعك")}
            </a>
          )}
          <Button type="button" variant={build ? "default" : "outline"} className={TOUCH} onClick={() => openStudio()}>
            <Pencil data-icon="inline-start" aria-hidden="true" />
            {t(state === "none" ? "ابني موقعك" : state === "hidden" ? "كمّل موقعك" : "عدّل موقعك")}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-6">
        {state === "error" && (
          <p role="alert" className="m-0 flex flex-wrap items-center gap-3 text-sm">
            {t("مقدرناش نوصل لبيانات موقعك. مفيش حاجة اتغيرت.")}
            <Button type="button" variant="outline" className={TOUCH} onClick={retry}>{t("حاول تاني")}</Button>
          </p>
        )}
        {closed && <SiteClosedNote url={url!} />}
        {state === "live" && can("site.settings") && <DeliveryUnset />}
        {state === "live" && <WebsiteTryOut />}
        {state !== "error" && can("inventory") && <WebsitePublishedProducts apiBase={API_BASE} />}
        {pages.length > 0 && <Advanced pages={pages} />}
        {state === "live" && !closed && can("site.settings") && <CloseSite />}
      </div>
    </WebsiteLayout>
  );
}

export default function WebsitePage() {
  const can = useAuth((s) => s.can);
  const { tenantTo } = useTenantNav();
  if (!can("site.design")) {
    const first = WEBSITE_SCREENS.find((s) => can(s.perm));
    return first ? <Navigate to={tenantTo(first.path)} replace /> : null;
  }
  return <Site />;
}
