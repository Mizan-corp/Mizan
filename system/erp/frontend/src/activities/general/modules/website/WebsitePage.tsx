// /website: the site itself (its pages, what of the catalogue shows on it, its data) for a role that
// designs it; another role goes on to its first screen. The other screens are in screens.tsx.
import { Globe } from "lucide-react";
import { Navigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/kit/button";
import { useI18nStore } from "@/i18n";
import { useAuth } from "@/stores/auth";
import { useTenantNav } from "@app/lib/tenant";
import { t, useUILang } from "@app/platform/site/studio/uiStrings";
import { createSitePagesClient, type PageSummary } from "@app/platform/site/studio/sitePages";
import WebsiteModuleSettings from "@app/platform/site/studio/WebsiteModuleSettings";
import { API_BASE } from "./api";
import { openStudio } from "./studioLink";
import { WebsiteLayout } from "./WebsiteLayout";
import WebsitePublishedProducts, { PUBLISHED_PRODUCTS } from "./WebsitePublishedProducts";
import { WEBSITE_SCREENS } from "./websiteScreens";

/** The site's pages: names and addresses only, each row a way into the editor. */
function SitePages() {
  useUILang();
  const locale = useI18nStore((s) => s.locale);
  const query = useQuery({
    queryKey: ["website", "pages"],
    queryFn: async () => (await createSitePagesClient({ baseUrl: API_BASE }).listPages()).items,
  });
  const pages = query.data ?? null;
  const pageName = (page: PageSummary) =>
    page.titles[locale] ?? page.titles.ar ?? page.titles.en ?? Object.values(page.titles)[0] ?? page.slug;
  return (
      <section aria-label={t("صفحات الموقع")} className="flex flex-col gap-3">
        <h2 className="text-lg font-semibold">{t("صفحات الموقع")}</h2>
        {query.isPending ? (
          <p role="status" className="text-sm text-muted-foreground">{t("بنحمّل الصفحات…")}</p>
        ) : query.isError ? (
          <p role="alert" className="flex items-center gap-3 text-sm">
            {t("مقدرناش نحمّل الصفحات. مفيش حاجة اتغيرت.")}
            <Button type="button" variant="outline" onClick={() => query.refetch()}>
              {t("حاول تاني")}
            </Button>
          </p>
        ) : !pages?.length ? (
          <div className="flex flex-wrap items-center gap-3 rounded-lg border border-dashed border-border p-4">
            <p className="grow text-sm text-muted-foreground">{t("لسه مفيش صفحات. ابني موقعك، وبعدها انشره.")}</p>
            <Button type="button" onClick={() => openStudio()}>{t("ابني موقعك")}</Button>
          </div>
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
  );
}

export default function WebsitePage() {
  const can = useAuth((s) => s.can);
  const qc = useQueryClient();
  useUILang(); // the headings below follow the language WebsiteLayout sets
  const { tenantTo } = useTenantNav();
  if (!can("site.design")) {
    const first = WEBSITE_SCREENS.find((s) => can(s.perm));
    return first ? <Navigate to={tenantTo(first.path)} replace /> : null;
  }
  return (
    <WebsiteLayout screen="site">
      <div className="flex flex-col gap-8">
        <SitePages />
        <WebsitePublishedProducts apiBase={API_BASE} />
        <section aria-label={t("بيانات الموقع")} className="flex flex-col gap-3">
          <h2 className="text-lg font-semibold">{t("بيانات الموقع")}</h2>
          <WebsiteModuleSettings apiBase={API_BASE} onSaved={() => void qc.invalidateQueries({ queryKey: PUBLISHED_PRODUCTS })} onDirty={() => {}} />
        </section>
      </div>
    </WebsiteLayout>
  );
}
