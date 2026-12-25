/**
 * PAGE CONTRACT
 * Page: الموقع (/website)
 * User: the owner or staff with any of the site's areas (ERP-GAPS G6). Each part shows for its
 *   own: site.design the Studio, pages, published products and site data; site.orders orders and
 *   repair tracking; site.customers customers and sign-in codes; site.messages form messages;
 *   site.settings delivery.
 * Outcome: manage the module data feeding the site (non-UI records/behavior
 *   configuration only): site-origin orders, published products and consent
 *   settings. The full page lifecycle (create/design/publish) lives in the
 *   standalone Studio, launched here in a NEW full browser tab (revised split,
 *   user-approved 2026-11-25 19:05, superseding the earlier pages-list slice).
 * Source: user decisions 2026-11-25 (17:33 frontstore is renamed Website; 17:36 pages
 *   are managed from Website; 17:37 page edit opens standalone Studio in a new full
 *   browser tab; 17:38 ALL website UI/design stays in Studio, non-UI lives here;
 *   17:41 Website owns the site data flow while Inventory stays the product/stock
 *   source of truth — no duplicated catalog).
 * Data: /site/pages through the same reviewed client the Studio uses; the module
 *   settings sections reuse the same consent components the Studio Data panel mounts,
 *   against the same workspace endpoints and edit tokens.
 * Required states: loading (skeleton), error (retry), empty (no pages yet), populated.
 *
 * Pages list (2026-12-09): the sidebar entry opens this page, and each page row opens
 *   the Studio editor on that page, so the owner reaches any page in two clicks instead
 *   of needing a URL. Navigation only: creating, designing, publishing, renaming and
 *   archiving stay in Studio (the 2026-11-25 split above still holds).
 */
import { Globe } from "lucide-react";
import { useEffect, useState } from "react";
import { PageHeader } from "@/components/app/shared";
import { Button } from "@/components/kit/button";
import { useI18nStore } from "@/i18n";
import { useAuth } from "@/stores/auth";
import { syncUILang, t, useUILang } from "@app/platform/site/studio/uiStrings";
import { createSitePagesClient, type PageSummary } from "@app/platform/site/studio/sitePages";
import WebsiteModuleSettings from "@app/platform/site/studio/WebsiteModuleSettings";
import WebsiteCustomers from "./WebsiteCustomers";
import WebsiteMaintenance from "./WebsiteMaintenance";
import WebsiteOrders from "./WebsiteOrders";
import WebsiteDelivery from "./WebsiteDelivery";
import WebsitePublishedProducts from "./WebsitePublishedProducts";
import WebsiteSubmissions from "./WebsiteSubmissions";
import "./website.css";
import "./websiteStrings";

const API_BASE: string =
  (import.meta.env.VITE_API_URL as string | undefined) ?? "/api";
// The standalone Studio bundle is served same-origin (deploy/studio-test/package.py:
// studio-preview.html is the deployment's root entry; /studio/* is the older
// experimental prototype, kept for prior-route compatibility but never launched).
// The workspace session cookie carries the sign-in across the new tab; the page id
// rides in the query string, never a token.
const STUDIO_URL: string =
  (import.meta.env.VITE_STUDIO_URL as string | undefined) ?? "/studio-preview.html";


export function studioLaunchUrl(pageId?: string): string {
  return pageId ? `${STUDIO_URL}?page=${encodeURIComponent(pageId)}` : STUDIO_URL;
}

export default function WebsitePage() {
  // Embedded Studio components follow the ERP locale here (not the Studio's own
  // saved preference): the settings copy is consent wording and must read in the
  // language the ERP runs in. syncUILang never writes the Studio's stored choice.
  const locale = useI18nStore((s) => s.locale);
  useEffect(() => {
    syncUILang(locale);
  }, [locale]);
  useUILang();
  const can = useAuth((s) => s.can);
  const design = can("site.design");

  const openStudio = (pageId?: string) => {
    window.open(studioLaunchUrl(pageId), "_blank", "noopener,noreferrer");
  };

  // The pages themselves: names and addresses only, each row a way into the editor.
  const [pages, setPages] = useState<PageSummary[] | null>(null);
  const [pagesFailed, setPagesFailed] = useState(false);
  const [pagesReload, setPagesReload] = useState(0);
  useEffect(() => {
    if (!design) return;
    let cancelled = false;
    setPagesFailed(false);
    createSitePagesClient({ baseUrl: API_BASE })
      .listPages()
      .then((result) => { if (!cancelled) setPages(result.items); })
      .catch(() => { if (!cancelled) { setPages([]); setPagesFailed(true); } });
    return () => { cancelled = true; };
  }, [pagesReload, design]);

  const pageName = (page: PageSummary) =>
    page.titles[locale] ?? page.titles.ar ?? page.titles.en ?? Object.values(page.titles)[0] ?? page.slug;

  return (
    <div className="website-module-page flex flex-col gap-8">
      <PageHeader
        title={t("الموقع")}
        description={
          design
            ? t("بيانات موقعك وطلباته. دورة الصفحات كلها (إنشاء، تصميم، نشر) في Studio - بيفتح في تبويب جديد منفصل.")
            : t("اللي وصلك من موقعك، على قد صلاحيات دورك.")
        }
        actions={
          design && (
            <Button type="button" variant="outline" onClick={() => openStudio()}>
              <Globe data-icon="inline-start" />
              {t("فتح Studio")}
            </Button>
          )
        }
      />

      {design && (
        <section aria-label={t("صفحات الموقع")} className="flex flex-col gap-3">
          <h2 className="text-lg font-semibold">{t("صفحات الموقع")}</h2>
          {pages === null ? (
            <p role="status" className="text-sm text-muted-foreground">{t("بنحمّل الصفحات…")}</p>
          ) : pagesFailed ? (
            <p role="alert" className="flex items-center gap-3 text-sm">
              {t("مقدرناش نحمّل الصفحات. مفيش حاجة اتغيرت.")}
              <Button type="button" variant="outline" onClick={() => setPagesReload((n) => n + 1)}>
                {t("حاول تاني")}
              </Button>
            </p>
          ) : pages.length === 0 ? (
            <p className="text-sm text-muted-foreground">{t("لسه مفيش صفحات. اعمل أول صفحة من Studio.")}</p>
          ) : (
            <ul aria-label={t("الصفحات")} className="flex flex-col gap-2">
              {pages.map((page) => (
                <li key={page.id}>
                  <button
                    type="button"
                    onClick={() => openStudio(page.id)}
                    className="flex w-full items-center justify-between gap-3 rounded-lg border border-border bg-background px-3 py-2 text-start hover:bg-muted"
                  >
                    <span className="flex min-w-0 flex-col">
                      <b className="truncate font-semibold">{pageName(page)}</b>
                      <small dir="ltr" className="truncate text-muted-foreground">/{page.slug}</small>
                    </span>
                    <span className="flex shrink-0 items-center gap-2 text-xs text-muted-foreground">
                      {page.is_home ? `${t("الصفحة الرئيسية")} · ` : ""}
                      {t(page.status === "published" ? "منشورة" : page.status === "draft" ? "مسودة" : "مؤرشفة")}
                      <Globe aria-hidden="true" className="size-4" />
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      {can("site.orders") && <WebsiteOrders apiBase={API_BASE} />}

      {can("site.settings") && <WebsiteDelivery apiBase={API_BASE} />}

      {can("site.customers") && <WebsiteCustomers apiBase={API_BASE} />}

      {can("site.orders") && <WebsiteMaintenance apiBase={API_BASE} />}

      {can("site.messages") && <WebsiteSubmissions apiBase={API_BASE} />}

      {design && <WebsitePublishedProducts apiBase={API_BASE} />}

      {design && (
        <section aria-label={t("بيانات الموقع")} className="flex flex-col gap-3">
          <h2 className="text-lg font-semibold">{t("بيانات الموقع")}</h2>
          <WebsiteModuleSettings apiBase={API_BASE} onSaved={() => {}} onDirty={() => {}} />
        </section>
      )}
    </div>
  );
}
