// What the Website module's screens share: the header, the sub-menu and the language of the Studio
// parts embedded in them.
import { useEffect, useId, useState, type ReactNode } from "react";
import { ChevronDown, Globe } from "lucide-react";
import { Link } from "react-router-dom";
import { PageHeader } from "@/components/app/shared";
import { Button } from "@/components/kit/button";
import { useI18nStore } from "@/i18n";
import { cn } from "@/lib/utils";
import { useAuth } from "@/stores/auth";
import { useTenantNav } from "@app/lib/tenant";
import { useWaitingCounts } from "@app/lib/waiting";
import { WaitingCount } from "@app/components/WaitingCount";
import { syncUILang, t, useUILang } from "@app/platform/site/studio/uiStrings";
import { openStudio } from "./studioLink";
import { WEBSITE_SCREENS, type WebsiteScreen } from "./websiteScreens";
import { inLang } from "./websiteStrings";
import "./website.css";

/** The role's screens. On a phone they fold behind one button that names the open one. */
function WebsiteMenu({ current }: { current: WebsiteScreen["id"] }) {
  const can = useAuth((s) => s.can);
  const { tenantTo } = useTenantNav();
  const [open, setOpen] = useState(false);
  const listId = useId();
  const counts = useWaitingCounts(can("site.orders|site.messages"));
  const waiting = (id: WebsiteScreen["id"]) => (id === "orders" ? counts?.orders : id === "messages" ? counts?.messages : 0) ?? 0;
  const screens = WEBSITE_SCREENS.filter((s) => can(s.perm));
  const here = screens.find((s) => s.id === current);
  if (screens.length < 2 || !here) return null;
  return (
    <nav aria-label={inLang("أقسام الموقع", "Website sections")}>
      <Button type="button" variant="outline" aria-expanded={open} aria-controls={listId} onClick={() => setOpen(!open)}
        className="w-full justify-between md:hidden">
        {inLang(here.label, here.label_en)}
        <ChevronDown aria-hidden="true" className={cn("size-4 transition-transform", open && "rotate-180")} />
      </Button>
      <ul id={listId} className={cn("m-0 list-none flex-col gap-1 p-0 md:flex md:flex-row md:flex-wrap md:gap-2", open ? "mt-2 flex" : "hidden")}>
        {screens.map((s) => (
          <li key={s.id}>
            <Link to={tenantTo(s.path)} aria-current={s.id === current ? "page" : undefined}
              className={cn("flex items-center gap-2 rounded-full border px-4 py-2 text-sm font-medium transition-colors",
                s.id === current ? "border-primary bg-primary text-primary-foreground" : "border-border bg-card text-foreground hover:bg-accent")}>
              {inLang(s.label, s.label_en)}
              <WaitingCount n={waiting(s.id)} className={s.id === current ? "bg-primary-foreground text-primary" : undefined} />
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}

export function WebsiteLayout({ screen, children }: { screen: WebsiteScreen["id"]; children: ReactNode }) {
  // Embedded Studio components follow the ERP locale here (not the Studio's own
  // saved preference): the settings copy is consent wording and must read in the
  // language the ERP runs in. syncUILang never writes the Studio's stored choice.
  const locale = useI18nStore((s) => s.locale);
  useEffect(() => {
    syncUILang(locale);
  }, [locale]);
  useUILang();
  const design = useAuth((s) => s.can)("site.design");
  return (
    <div className="website-module-page flex flex-col gap-6">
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
      <WebsiteMenu key={screen} current={screen} />
      {children}
    </div>
  );
}
