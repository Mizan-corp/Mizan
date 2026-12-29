// The Simple Studio's API contract (ADR-017 D4), typed once so the wizard, its tests and the
// mocks agree. Every call goes through the same headers as the rest of the Studio: the hosted
// bearer session or the cookie plus the double-submit CSRF echo (sitePages.siteRequestHeaders).
import { SiteApiError, siteRequestHeaders } from '../studio/sitePages';
import type { PageNode } from '../studio/pagetree';
import type { SiteSettingsValue } from '../studio/sitePages';
import type { PhoneRule } from '@app/lib/phone';

export type Lang = 'ar' | 'en';
export type Role = 'home' | 'shop' | 'product' | 'category' | 'cart' | 'checkout' | 'contact' | 'services' | 'track' | 'account' | 'policies';
export type KitState = 'untouched' | 'edited' | 'owner' | 'archived';
export type Sells = { products: boolean; services: boolean; track: boolean; accounts: boolean };
export type Colors = { primary: string; dark: string; background: string; card: string; foreground: string };
export type LogoAnswer =
  | { kind: 'upload'; url: string }
  | { kind: 'name'; style: 'cairo' | 'plex-arabic' | 'exo' }
  | { kind: 'none' };

export const PRODUCTS_CONSENT_VERSION = 'mizan.inventory-website-cards.experimental.v5';
export const PRODUCTS_WORDING = 'mizan.simple-studio.products.v2';
export const SERVICES_CONSENT_VERSION = 'mizan.helpdesk-website-services.experimental.v1';

export type SimplePage = { id: string; slug: string; role: Role | null; kit_state: KitState; status: 'draft' | 'published' | 'archived'; is_home: boolean; has_draft: boolean };

export type SimpleState = {
  enabled: boolean;
  built?: boolean;
  kit_version?: number | null;
  answers?: SavedAnswers | null;
  prefill?: {
    name?: string | Partial<Record<Lang, string>> | null;
    phone?: string | null;
    logo?: string | null;
    activity?: string | null;
    has_inventory?: boolean;
    has_helpdesk?: boolean;
    /** An active module has records customers follow on the site (repair tickets). */
    has_tracking?: boolean;
    product_count?: number;
    category_count?: number;
    service_count?: number;
    /** What the activity's kit copy sells by default (site_kit.json). */
    sells?: Partial<Sells>;
  };
  /** The activities whose words the wizard offers; without it, all it knows. */
  activities?: string[];
  /** The signed-in user's permissions for the products and services steps. */
  can?: { products?: boolean; services?: boolean };
  pages?: SimplePage[];
  live?: boolean;
  /** The site is made of sections (ADR-021): it opens in the section editor. */
  sections?: boolean;
  /** How the shop's country writes a phone number. */
  phone_rule?: PhoneRule;
  state_token?: string;
};

/** The shop's name for the share message, in the language the owner wrote it first. */
export function shopName(s: SimpleState): string {
  const n = s.answers?.name, p = s.prefill?.name;
  return n?.ar || n?.en || (typeof p === 'string' ? p : p?.ar || p?.en || '') || '';
}

/** What the kit records in `site_simple_studio_v0.answers` (D2.4). */
export type SavedAnswers = {
  name?: Partial<Record<Lang, string>>;
  whatsapp?: string | null;
  logo?: { kind?: string; url?: string; style?: string };
  colors?: Partial<Colors>;
  languages?: Lang[];
  activity?: string;
  sells?: Partial<Sells>;
};

export type ProductsChoice = {
  selection: 'all_active' | 'none';
  show_prices: boolean;
  show_images: boolean;
  currency: string | null;
  consent_version: string;
  wording: string;
};

export type ServicesChoice = {
  selection: 'all_active';
  show_description: boolean;
  show_starting_price: boolean;
  consent_version: string;
};

export type BuildBody = {
  state_token: string;
  name: Partial<Record<Lang, string>>;
  whatsapp: string | null;
  logo: LogoAnswer;
  colors: Colors;
  languages: Lang[];
  activity: string;
  sells: Sells;
  products?: ProductsChoice;
  services?: ServicesChoice;
  existing: 'keep';
  /** Kit roles (their slugs are the role names) and `chrome` to take over from the owner's own. */
  replace: string[];
};

export type PlanAction = 'create' | 'refresh' | 'unchanged' | 'keep' | 'replace' | 'skipped';
export type PlanItem = { role: Role; slug: string; action: PlanAction | string; reason?: string; newer?: boolean; page_id?: string | null; skipped?: string };
/** Header, footer and colours (D2.2/D2.4): one entry beside the pages. */
export type ChromePlan = { action: PlanAction | string; reason?: string; draft?: boolean; menu_added?: { role: string; slug: string; where: 'header' | 'footer' }[] };
export type RecordPlan = { action?: string; reason?: string; on_site?: number; categories?: number; offerings?: number; dropped_inactive?: unknown };

export type BuildPreview = {
  plan: PlanItem[];
  pages: { role: Role; slug: string; titles: Record<string, string>; tree: PageNode }[];
  settings: SiteSettingsValue | null;
  chrome?: ChromePlan | null;
  products?: RecordPlan | null;
  services?: RecordPlan | null;
  warnings?: unknown[];
};

export type BuildResult = {
  plan: PlanItem[];
  state_token: string;
  settings: { value: SiteSettingsValue; edit_token: string } | null;
  chrome?: ChromePlan | null;
  products?: RecordPlan | null;
  services?: RecordPlan | null;
  warnings?: unknown[];
};

/** `GET /site/module-settings/inventory/simple` (D4). */
export type ProductSwitches = {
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
};

/** `medicine`: one the site never shows (`controlled`), or shows with no way to order it (`prescription`). */
export type ProductRow = { id: string; name: string; name_en: string | null; price: string | number | null; image_url: string | null; has_image_record: boolean; on_site: boolean; category_id: string | null; subcategory_id: string | null; medicine?: 'controlled' | 'prescription' | null };
export type ProductPage = { items: ProductRow[]; total: number; page: number; pages: number };
export type ProductFilter = 'all' | 'on' | 'off' | 'no_photo';
export type ProductChanges = { on_site_count: number; changed: string[] | number; unchanged: string[] | number; dropped_inactive: string[] | number; categories_added: string[] | number };

/** The products the wizard's peek draws (`/site/module-settings/inventory/choices`). */
export type ChoiceProduct = { id: string; name: string; name_en: string | null; price: string | null; image_url: string | null };

export type Me = { permissions: string[]; full_name?: string | null; tenant?: { slug?: string; name?: string; active_modules?: string[] } | null };

type FetchLike = (input: string, init?: RequestInit) => Promise<Response>;

export function createSimpleClient(options: { baseUrl: string; fetchImpl?: FetchLike }) {
  const { baseUrl } = options;
  const fetchImpl: FetchLike = options.fetchImpl ?? ((input, init) => fetch(input, init));
  async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
    const headers = siteRequestHeaders(baseUrl, method, body !== undefined, typeof document === 'undefined' ? '' : document.cookie);
    const response = await fetchImpl(`${baseUrl}${path}`, {
      method, credentials: 'include', cache: 'no-store', headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    if (!response.ok) {
      let detail = '';
      try {
        const data: unknown = await response.json();
        const d = data && typeof data === 'object' ? (data as { detail?: unknown }).detail : undefined;
        if (typeof d === 'string') detail = d;
      } catch { /* non-JSON error body: keep the generic message */ }
      throw new SiteApiError(response.status, detail);
    }
    return (await response.json()) as T;
  }
  const inv = '/site/module-settings/inventory';
  return {
    state: () => call<SimpleState>('GET', '/site/simple/state'),
    preview: (body: BuildBody) => call<BuildPreview>('POST', '/site/simple/build/preview', body),
    build: (body: BuildBody) => call<BuildResult>('POST', '/site/simple/build', body),
    /** One page as a visitor gets it (the site's own styles), drawn in a sandboxed frame. */
    pagePreview: (pageId: string, language: Lang, device: 'desktop' | 'mobile') =>
      call<{ html: string; status: 'draft' | 'published' | 'archived'; draft: boolean }>('POST', '/site/simple/preview', { page_id: pageId, language, device }),
    /** The workspace's own opt-in (D6): `enabled` is the effective flag (opt-in or server setting). */
    optIn: (enabled: boolean) => call<{ opted_in: boolean; env: boolean; enabled: boolean }>('PUT', '/site/simple/opt-in', { enabled }),
    me: () => call<Me>('GET', '/auth/me'),
    choices: () => call<{ products?: { items?: ChoiceProduct[] }; categories?: { items?: { id: string; name: string }[] } }>('GET', `${inv}/choices`),
    switches: () => call<ProductSwitches>('GET', `${inv}/simple`),
    products: (q: { filter?: ProductFilter; q?: string; page?: number; per_page?: number } = {}) => {
      const params = new URLSearchParams();
      params.set('filter', q.filter ?? 'all');
      if (q.q && q.q.trim()) params.set('q', q.q.trim());
      params.set('page', String(q.page ?? 1));
      params.set('per_page', String(Math.min(100, q.per_page ?? 50)));
      return call<ProductPage>('GET', `${inv}/simple/products?${params.toString()}`);
    },
    setProducts: (consentVersion: string, changes: { product_id: string; on_site: boolean }[]) =>
      call<ProductChanges>('PUT', `${inv}/simple/products`, { consent_version: consentVersion, wording: PRODUCTS_WORDING, changes }),
    setDisplay: (consentVersion: string, value: { show_prices: boolean; show_images: boolean; currency?: string | null }) =>
      call<ProductSwitches>('PUT', `${inv}/simple/display`, { consent_version: consentVersion, wording: PRODUCTS_WORDING, ...value }),
    /** Selling without stock for the whole shop (sf3 trial): the counts, and the one action. */
    backorder: () => call<BackorderView>('GET', `${inv}/simple/backorder`),
    setBackorder: (days: { days_min: number | null; days_max: number | null }) =>
      call<BackorderView & { changed: number }>('PUT', `${inv}/simple/backorder`, days),
  };
}

/** Active products; those allowed to sell without stock; those counting stock; those with a preparation time. */
export type BackorderView = { products: number; allowed: number; tracked: number; with_days: number;
  /** How many active products take each preparation time, most first (absent on older servers). */
  lead_days?: { days_min: number; days_max: number; count: number }[] };

export type SimpleClient = ReturnType<typeof createSimpleClient>;
