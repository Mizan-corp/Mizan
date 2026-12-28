/**
 * «يظهر في الموقع»: the product's own switch for the website, and the shop-wide «اعرض الأسعار» /
 * «اعرض الصور» (ADR-017 D3, the Simple Studio's product switches).
 *
 * The switches write Inventory's two website records through /site/module-settings/inventory/
 * simple, which keeps them together: a product on the site is in the catalogue selection AND in
 * the display policy, so it is listed, its category page lists it and its own address works. The
 * server answers 404 while the Simple Studio is off for the workspace, and 403 without both
 * site.design and inventory: then nothing here shows, and the product form is exactly as before.
 *
 * Every write names the wording it showed (`SITE_WORDING`) and the consent version that wording
 * is recorded under. A client holding an older text gets a 409 and must reload, so a switch can
 * never record a consent the owner was not shown.
 */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Settings2 } from "lucide-react";
import { ApiError, api } from "@/lib/api";
import { useAuth } from "@/stores/auth";
import { useI18nStore } from "@/i18n";
import { Button, ConfirmDialog } from "@/components/ui";
import { Switch } from "@/components/kit/switch";

export const SITE_PATH = "/site/module-settings/inventory/simple";
export const SITE_SWITCHES_KEY = ["site-switches"] as const;
export const SITE_CONSENT_VERSION = "mizan.inventory-website-cards.experimental.v5";
export const SITE_WORDING_ID = "mizan.simple-studio.products.v2";

/** The text the switches record consent under (ADR-017 D3.1), in both languages. */
export const SITE_WORDING = {
  ar: "المنتج بيظهر في صفحات موقعك: في قوايم المنتجات، وفي صفحة فئته، وفي صفحته على عنوانه، باسمه وماركته ومواصفاته ووصفه ولو متوفر ولا لأ. السعر (والسعر قبل الخصم لو كتبته) وصوره كلها بيظهروا لو «اعرض الأسعار» و«اعرض الصور» شغالين. اقفله والمنتج يختفي من الموقع ويفضل يتباع عادي في الكاشير.",
  en: "This product appears on your site: in product lists, on its category's page and on its own page at its address, with its name, brand, specs, description and whether it is in stock. Its price (and your previous price when you set one) and all its photos show when \"Show prices\" and \"Show photos\" are on. Turn it off and it leaves the site; it is still sold at the till.",
};

export interface SiteSwitches {
  consent_version: string;
  wording: string;
  recorded_schema: string | null;
  show_prices: boolean;
  show_images: boolean;
  currency: string | null;
  on_site: string[];
  counts: { active: number; on_site: number; no_photo: number };
  limit: number;
  needs_align: string[];
  public_ready: boolean;
}

export interface SiteVisibilityResult {
  on_site_count: number;
  changed: string[];
  unchanged: string[];
  dropped_inactive: string[];
  categories_added: string[];
}

/** The two languages for this file's own lines; the rest of the page keeps its own text. */
export function useSiteText() {
  const en = useI18nStore((s) => s.locale) === "en";
  return { en, L: (ar: string, english: string) => (en ? english : ar) };
}

/** The switches' state, or null where they do not apply (Simple Studio off, or no permission). */
export function useSiteSwitches() {
  const can = useAuth((s) => s.can);
  const allowed = can("site.design") && can("inventory");
  return useQuery({
    queryKey: SITE_SWITCHES_KEY,
    enabled: allowed,
    retry: false,
    staleTime: 30_000,
    queryFn: async (): Promise<SiteSwitches | null> => {
      try {
        return await api.get<SiteSwitches>(SITE_PATH);
      } catch (e) {
        if (e instanceof ApiError && (e.status === 404 || e.status === 403)) return null;
        throw e;
      }
    },
  });
}

export function putSiteProducts(changes: { product_id: string; on_site: boolean }[]) {
  return api.put<SiteVisibilityResult>(`${SITE_PATH}/products`, {
    consent_version: SITE_CONSENT_VERSION, wording: SITE_WORDING_ID, changes,
  });
}

export function putSiteDisplay(show_prices: boolean, show_images: boolean) {
  return api.put<SiteSwitches>(`${SITE_PATH}/display`, {
    consent_version: SITE_CONSENT_VERSION, wording: SITE_WORDING_ID, show_prices, show_images,
  });
}

/** The product form's switch. A new product's switch starts off (no product is on the site by default). */
export function ProductSiteSwitch({ id, checked, onChange }: { id: string; checked: boolean; onChange: (v: boolean) => void }) {
  const { en, L } = useSiteText();
  return (
    <div className="flex items-start justify-between gap-3 rounded-lg border border-line/80 bg-elevated/40 p-3">
      <div className="min-w-0">
        <label htmlFor={id} className="block text-sm font-semibold text-foreground">{L("يظهر في الموقع", "Shows on the site")}</label>
        <p className="mt-0.5 text-xs leading-relaxed text-muted-foreground">{L("بيظهر للزبون في موقعك، ولو قفلته يفضل يتباع في الكاشير.", "Customers see it on your site. Turned off, it still sells at the till.")}</p>
        {/* The whole text the switch records consent under stays one tap away. */}
        <details className="text-xs leading-relaxed text-muted-foreground">
          <summary className="flex w-fit cursor-pointer items-center underline underline-offset-4 max-md:min-h-11">{L("تفاصيل", "Details")}</summary>
          <p className="mt-0.5">{en ? SITE_WORDING.en : SITE_WORDING.ar}</p>
        </details>
      </div>
      <Switch id={id} checked={checked} onCheckedChange={(v: boolean) => onChange(v)} aria-label={L("يظهر في الموقع", "Shows on the site")} />
    </div>
  );
}

/**
 * «إعدادات الموقع»: the shop-wide «اعرض الأسعار» / «اعرض الصور», the counts, and a plain line when
 * the products are not public yet (an older consent, or the two lists drifted apart). It lives in
 * its own labelled dialog, away from the rows: one switch here changes every product on the site,
 * so turning one off asks first. Any write here re-records the consent at v4 and puts both lists
 * back together.
 */
export function SiteDisplayPanel({ state, busy, onDisplay }: {
  state: SiteSwitches;
  busy: boolean;
  onDisplay: (showPrices: boolean, showImages: boolean) => void;
}) {
  const { en, L } = useSiteText();
  const { counts } = state;
  const older = state.recorded_schema !== null && state.recorded_schema !== SITE_CONSENT_VERSION;
  const drift = state.needs_align.length;
  const [confirm, setConfirm] = useState<null | "prices" | "images">(null);
  return (
    <section aria-label={L("إعدادات الموقع", "Site settings")} className="flex flex-col gap-4">
      <p className="text-sm text-muted-foreground">{L("الإعدادات دي بتأثر على كل المنتجات اللي في الموقع مرة واحدة.", "These settings change every product on the site at once.")}</p>
      <div className="flex flex-col gap-3">
        <DisplayRow id="site-show-prices" title={L("اعرض الأسعار", "Show prices")}
                    hint={L("لو قفلته، الأسعار مش هتظهر في الموقع لأي منتج.", "When off, no product's price shows on the site.")}
                    checked={state.show_prices} disabled={busy}
                    onChange={(v) => (v ? onDisplay(true, state.show_images) : setConfirm("prices"))} />
        <DisplayRow id="site-show-images" title={L("اعرض الصور", "Show photos")}
                    hint={L("صور المنتجات اللي رفعتها في المخزن", "Product photos you uploaded in stock")}
                    checked={state.show_images} disabled={busy}
                    onChange={(v) => (v ? onDisplay(state.show_prices, true) : setConfirm("images"))} />
      </div>
      <p className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted-foreground">
        <span><b className="num text-foreground">{counts.on_site}</b> {L(`من ${counts.active} منتج ظاهرين`, `of ${counts.active} products showing`)}</span>
        <span><b className="num text-foreground">{counts.no_photo}</b> {L("من غير صورة", "without a photo")}</span>
        {counts.on_site >= state.limit && <span className="text-warning-ink">{L("الموقع بيعرض لحد 200 منتج دلوقتي", "The site shows up to 200 products for now")}</span>}
      </p>
      {(older || drift > 0) && (
        <div role="status" className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-warning/40 bg-warning/10 px-3 py-2 text-xs">
          <span>
            {older
              ? L("منتجاتك لسه مش ظاهرة كلها للزوار: الموافقة المتسجلة أقدم من صفحات الفئات وصفحة المنتج. أي تغيير هنا بيسجّلها من جديد.",
                  "Your products are not fully public yet: the recorded consent predates category pages and product pages. Any change here records it again.")
              : L(`${drift} منتج محتاجين يتظبطوا عشان يكون ليهم عنوان في الموقع.`,
                  `${drift} products need fixing to have their own address on the site.`)}
          </span>
          <Button type="button" size="sm" variant="outline" disabled={busy} onClick={() => onDisplay(state.show_prices, state.show_images)}>
            {L("ظبّطها دلوقتي", "Fix it now")}
          </Button>
        </div>
      )}
      <p className="text-xs leading-relaxed text-muted-foreground">
        <b className="text-foreground">{L("يظهر في الموقع.", "Shows on the site.")}</b> {en ? SITE_WORDING.en : SITE_WORDING.ar}{" "}
        {L("المنتج الجديد بيبدأ مقفول لحد ما تشغّله.", "A new product starts off until you turn it on.")}
      </p>
      <ConfirmDialog open={confirm !== null} onClose={() => setConfirm(null)}
        title={confirm === "prices" ? L("تخفي الأسعار من الموقع؟", "Hide prices on the site?") : L("تخفي الصور من الموقع؟", "Hide photos on the site?")}
        message={confirm === "prices"
          ? L("كل المنتجات في الموقع هتظهر من غير سعر لحد ما تشغّله تاني. الأسعار في المخزن والكاشير زي ما هي.", "Every product on the site will show without a price until you turn it back on. Prices in stock and at the till stay as they are.")
          : L("كل المنتجات في الموقع هتظهر من غير صورة لحد ما تشغّله تاني. الصور في المخزن زي ما هي.", "Every product on the site will show without a photo until you turn it back on. Photos in stock stay as they are.")}
        confirmLabel={confirm === "prices" ? L("اخفي الأسعار", "Hide prices") : L("اخفي الصور", "Hide photos")}
        onConfirm={() => { if (confirm === "prices") onDisplay(false, state.show_images); else onDisplay(state.show_prices, false); setConfirm(null); }} />
    </section>
  );
}

/** The switch sits right beside its own label, so it is never read against the wrong line. */
function DisplayRow({ id, title, hint, checked, disabled, onChange }: {
  id: string; title: string; hint: string; checked: boolean; disabled: boolean; onChange: (v: boolean) => void;
}) {
  return (
    <div className="flex items-start gap-3 rounded-lg border border-line/80 p-3">
      <Switch id={id} checked={checked} disabled={disabled} onCheckedChange={(v: boolean) => onChange(v)} className="mt-0.5 shrink-0" />
      <div className="min-w-0">
        <label htmlFor={id} className="block text-sm font-semibold">{title}</label>
        <p className="text-xs text-muted-foreground">{hint}</p>
      </div>
    </div>
  );
}

/** The products list's one-line summary and the way into «إعدادات الموقع». */
export function SiteSummary({ state, onOpen }: { state: SiteSwitches; onOpen: () => void }) {
  const { L } = useSiteText();
  const { counts } = state;
  const notPublic = (state.recorded_schema !== null && state.recorded_schema !== SITE_CONSENT_VERSION) || state.needs_align.length > 0;
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border/80 bg-card px-4 py-3 text-sm max-md:gap-x-2 max-md:gap-y-0 max-md:border-0 max-md:bg-transparent max-md:p-0">
      {notPublic && <span role="status" className="basis-full text-xs text-warning-ink">{L("منتجاتك لسه مش ظاهرة كلها للزوار. افتح «إعدادات الموقع» وظبّطها.", "Your products are not fully public yet. Open “Site settings” to fix it.")}</span>}
      <span className="text-muted-foreground">
        <b className="num text-foreground">{counts.on_site}</b> {L(`من ${counts.active} منتج ظاهرين في الموقع`, `of ${counts.active} products are on the site`)}
        <span className="max-md:hidden">
        {" · "}{state.show_prices ? L("الأسعار ظاهرة", "prices shown") : L("الأسعار مخفية", "prices hidden")}
        {" · "}{state.show_images ? L("الصور ظاهرة", "photos shown") : L("الصور مخفية", "photos hidden")}
        </span>
      </span>
      <Button type="button" size="sm" variant="outline" className="max-md:h-11 max-md:border-0 max-md:bg-transparent max-md:px-0 max-md:text-sm max-md:underline max-md:underline-offset-4 max-md:shadow-none max-md:[&_svg]:hidden" onClick={onOpen}>
        <Settings2 size={15} /> {L("إعدادات الموقع", "Site settings")}
      </Button>
    </div>
  );
}

/** The row's own «يظهر في الموقع» switch. */
export function RowSiteSwitch({ id, name, checked, disabled, onChange }: { id: string; name: string; checked: boolean; disabled: boolean; onChange: (v: boolean) => void }) {
  const { L } = useSiteText();
  return (
    <span className="inline-flex items-center gap-2" onClick={(e) => e.stopPropagation()}>
      <Switch id={id} checked={checked} disabled={disabled} onCheckedChange={(v: boolean) => onChange(v)}
              aria-label={L(`${name}: يظهر في الموقع`, `${name}: shows on the site`)} />
      <span className="hidden text-xs text-muted-foreground xl:inline">{checked ? L("ظاهر", "Showing") : L("مخفي", "Hidden")}</span>
    </span>
  );
}
