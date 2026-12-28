// What the Website module's screens share: the header, the sub-menu and the language of the Studio
// parts embedded in them.
import { createContext, useContext, useEffect, useId, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { ChevronDown } from "lucide-react";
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
import { WEBSITE_SCREENS, type WebsiteScreen } from "./websiteScreens";
import { inLang } from "./websiteStrings";
import "./website.css";

/** Where a screen's own buttons go: beside the menu. undefined = drawn without the layout, null = not there yet. */
const ToolsSlot = createContext<HTMLElement | null | undefined>(undefined);

/** A screen's own buttons (refresh, filter), on the menu's line. */
export function ScreenTools({ children }: { children: ReactNode }) {
  const slot = useContext(ToolsSlot);
  if (slot === undefined) return <div className="flex justify-end gap-2">{children}</div>;
  return slot && createPortal(children, slot);
}

/** The role's screens. On a phone they fold behind one button that names the open one; on the site's own
 * screen, where the page's title names it, the others stay in view with what waits in them. */
function WebsiteMenu({ current }: { current: WebsiteScreen["id"] }) {
  const can = useAuth((s) => s.can);
  const { tenantTo } = useTenantNav();
  const [open, setOpen] = useState(false);
  const hub = current === "site";
  const listId = useId();
  const counts = useWaitingCounts(can("site.orders|site.messages"));
  const waiting = (id: WebsiteScreen["id"]) => (id === "orders" ? counts?.orders : id === "messages" ? counts?.messages : 0) ?? 0;
  const screens = WEBSITE_SCREENS.filter((s) => can(s.perm));
  const here = screens.find((s) => s.id === current);
  if (screens.length < 2 || !here) return null;
  return (
    <nav aria-label={inLang("أقسام الموقع", "Website sections")} className="w-full md:w-auto">
      {!hub && (
        <Button type="button" variant="outline" aria-expanded={open} aria-controls={listId} onClick={() => setOpen(!open)}
          className="h-11 w-full justify-between px-4 md:hidden">
          {inLang(here.label, here.label_en)}
          <ChevronDown aria-hidden="true" className={cn("size-4 transition-transform", open && "rotate-180")} />
        </Button>
      )}
      <ul id={listId} className={cn("m-0 list-none p-0 md:flex md:flex-row md:flex-wrap md:gap-2",
        hub ? "grid grid-cols-2 gap-2" : open ? "mt-2 flex flex-col gap-1" : "hidden")}>
        {screens.map((s) => (
          <li key={s.id} className={cn(hub && s.id === current && "hidden md:block")}>
            <Link to={tenantTo(s.path)} aria-current={s.id === current ? "page" : undefined}
              className={cn("flex min-h-11 items-center gap-2 rounded-full border px-4 py-2 text-sm font-medium transition-colors md:min-h-0",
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

export function WebsiteLayout({ screen, description, actions, children }: {
  screen: WebsiteScreen["id"]; description?: string; actions?: ReactNode; children: ReactNode;
}) {
  // Embedded Studio components follow the ERP locale here (not the Studio's own
  // saved preference): the settings copy is consent wording and must read in the
  // language the ERP runs in. syncUILang never writes the Studio's stored choice.
  const locale = useI18nStore((s) => s.locale);
  useEffect(() => {
    syncUILang(locale);
  }, [locale]);
  useUILang();
  const [tools, setTools] = useState<HTMLElement | null>(null);
  const can = useAuth((s) => s.can);
  const mine = WEBSITE_SCREENS.filter((s) => can(s.perm));
  // A role with one screen has no menu to name it.
  const title = mine.length === 1 ? inLang(mine[0].label, mine[0].label_en) : t("الموقع");
  return (
    <div className="website-module-page flex flex-col gap-6">
      <PageHeader title={title} description={description} actions={actions} />
      <div className="flex flex-wrap items-center justify-between gap-2">
        <WebsiteMenu key={screen} current={screen} />
        <div ref={setTools} className="ms-auto flex items-center gap-2 empty:hidden" />
      </div>
      <ToolsSlot.Provider value={tools}>{children}</ToolsSlot.Provider>
    </div>
  );
}
