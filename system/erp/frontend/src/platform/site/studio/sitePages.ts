// Storage client for the site pages API (feat/s2-page-storage, ADR-015 S2/S3).
// Talks to the workspace backend's /site/pages routes with the session cookie, like
// the rest of the ERP frontend. This is the studio's only path to persisted pages;
// the local Project model stays the editing model and is converted with toPageTree.
import { errorWords } from '@/lib/errorWords';
import { previewPayload, toPageTree, type PageNode } from './pagetree';
import { validChromeLinks, validFooterGroups, type Project } from './model';
import { safeNativeUrl } from './nativeTree';

export type PageStatus = 'draft' | 'published' | 'archived';

export type PageSummary = {
  is_home?: boolean;
  id: string;
  slug: string;
  titles: Record<string, string>;
  status: PageStatus;
  has_draft: boolean;
  published: boolean;
  created_at: string | null;
  updated_at: string | null;
};

export type PageDetail = PageSummary & {
  edit_token?: string;
  draft_tree: PageNode | null;
  published_tree: PageNode | null;
  // Card sections of the saved draft with no plan for one of the page's languages (publish notice).
  card_language_gaps?: import('./CardLanguageGaps').CardLanguageGap[];
};

export type PublicAccess = { enabled: boolean; host: string | null; url: string | null; connected_data?: boolean; sources?: string[] };
export type Revision = {
  id: string;
  number: number;
  titles: Record<string, string>;
  created_by: string | null;
  created_at: string | null;
};

export type DraftSnapshot = {
  id: string;
  titles: Record<string, string>;
  created_by: string | null;
  created_at: string | null;
};

type ListResponse<T> = { items: T[] };

/** `message` is a sentence for the person (lib/errorWords); `detail` is the server's own text, for code that decides. */
export class SiteApiError extends Error {
  /** `detailEn`: the same reason in English, from the few answers that have one (`detail_en`). */
  constructor(public status: number, public detail: string, public detailEn = '') {
    super(errorWords(status, { detail, detail_en: detailEn }));
    this.name = 'SiteApiError';
  }
  get isAuth() { return this.status === 401; }
  get isForbidden() { return this.status === 403; }
  get isNotFound() { return this.status === 404; }
  get isConflict() { return this.status === 409; }
  get isInvalid() { return this.status === 422; }
}

type FetchLike = (input: string, init?: RequestInit) => Promise<Response>;

/**
 * Single sign-on: Studio opened from the ERP on the same host reuses the ERP session token.
 * Only for the one configured production API origin, never for a caller-supplied origin.
 * Pure so it is testable: `raw` is the stored `mizan.session` JSON.
 */
export function ssoToken(baseUrl: string, hosted: string | undefined, raw: string | null): string | null {
  if (!hosted || baseUrl !== hosted) return null;
  try {
    const token = (JSON.parse(raw ?? 'null') as { token?: unknown } | null)?.token;
    return typeof token === 'string' && token ? token : null;
  } catch { return null; /* no ERP session: the API answers 401 */ }
}

/**
 * The workspace the ERP is signed into (shared `mizan.tenant`), so Studio names the real
 * workspace instead of a default. Pure: `raw` is the stored JSON. Falls back to `fallback`.
 */
export function ssoWorkspace(raw: string | null, fallback: string): { slug: string; label: string } {
  try {
    const t = JSON.parse(raw ?? 'null') as { slug?: unknown; name?: unknown } | null;
    const slug = typeof t?.slug === 'string' && t.slug ? t.slug : '';
    const name = typeof t?.name === 'string' && t.name.trim() ? t.name.trim().slice(0, 80) : '';
    if (slug || name) return { slug: slug || fallback, label: name || slug };
  } catch { /* no ERP workspace: keep the default */ }
  return { slug: fallback, label: fallback };
}

/**
 * The API origins the ERP session token may go to: the Studio's hosted API and the ERP's own
 * API (VITE_API_URL). The ERP's Website tab calls its own API cross-origin in production
 * (app.allmizan.live → api.allmizan.live), where the readable CSRF cookie is out of reach: with
 * no bearer token every write there was refused 403 «CSRF token missing or invalid».
 */
export function sessionApis(env: { VITE_STUDIO_API?: string; VITE_API_URL?: string }): string[] {
  return [env.VITE_STUDIO_API, env.VITE_API_URL].filter((v): v is string => typeof v === 'string' && v !== '');
}

export function siteRequestHeaders(baseUrl: string, method: string, hasBody: boolean, cookies: string): Record<string, string> {
  const headers: Record<string, string> = hasBody ? { 'Content-Type': 'application/json' } : {};
  const raw = typeof localStorage === 'undefined' ? null : localStorage.getItem('mizan.session');
  const sso = sessionApis(import.meta.env as { VITE_STUDIO_API?: string; VITE_API_URL?: string })
    .map(api => ssoToken(baseUrl, api, raw)).find(Boolean) ?? null;
  if (sso) headers['Authorization'] = `Bearer ${sso}`;
  // Match the native workspace client's double-submit cookie protocol. Never forward
  // this readable cookie to a caller-supplied external API origin.
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method) && (baseUrl === '' || (baseUrl.startsWith('/') && !baseUrl.includes('//')))) {
    const csrf = cookies.split(';').map(part => part.trim()).find(part => part.startsWith('csrf_token='))?.slice('csrf_token='.length);
    if (csrf) { try { headers['X-CSRF-Token'] = decodeURIComponent(csrf); } catch { /* malformed cookie: server refuses write */ } }
  }
  return headers;
}

async function request<T>(fetchImpl: FetchLike, baseUrl: string, method: string, path: string, body?: unknown): Promise<T> {
  const headers = siteRequestHeaders(baseUrl, method, body !== undefined, typeof document === 'undefined' ? '' : document.cookie);
  const response = await fetchImpl(`${baseUrl}${path}`, {
    method,
    credentials: 'include',
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) {
    let detail = '';
    try {
      const data: unknown = await response.json();
      if (data && typeof data === 'object' && typeof (data as { detail?: unknown }).detail === 'string') {
        detail = (data as { detail: string }).detail;
      }
    } catch { /* non-JSON error body: keep the generic message */ }
    throw new SiteApiError(response.status, detail);
  }
  return (await response.json()) as T;
}

// The API accepts lowercase latin letters, digits and hyphens only (service.check_slug).
export function slugFromName(name: string): string {
  const slug = name
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 80)
    .replace(/-+$/g, '');
  return slug || 'home';
}

export function createPayload(project: Project, slugOverride?: string): { slug: string; titles: Record<string, string>; tree: PageNode } {
  const requested = (slugOverride ?? '').trim();
  if (requested && !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(requested)) {
    throw new Error('Use lowercase letters, numbers and single hyphens for the page address.');
  }
  return { slug: requested || slugFromName(project.name), titles: { [project.language]: project.name }, tree: toPageTree(project) };
}

export function draftPayload(project: Project): { tree: PageNode; titles: Record<string, string> } {
  return { tree: toPageTree(project), titles: { [project.language]: project.name } };
}

// Durable site settings (theme + chrome): one record per workspace, read back on load
// so theme choices survive a wiped browser. Same validation rules as the renderer.
/** Per-language chrome labels. A plain `label` string stays valid and is the fallback. */
export type ChromeLabels = { ar?: string; en?: string };
export type SiteSettingsValue = {
  colors?: { light?: Record<string, string> };
  typography?: { family?: string; display?: string };
  shape?: { radius?: number };
  header?: { layout?: 'inline'|'centered'|'band'; surface?: 'default'|'dark'; sticky?: boolean; brand?: string; brand_labels?: { ar?: string; en?: string }; logo?: string; logo_alt?: string; show_brand_with_logo?: boolean; links?: { label: string; href: string; labels?: ChromeLabels }[]; actions?: { label: string; href: string; labels?: ChromeLabels }[]; search_enabled?: boolean; search_target?: string; search_placeholder?: string; search_style?: 'filled'|'outline'; bar_style?: 'pills'|'plain'; density?: 'comfortable'|'compact'; row_align?: 'start'|'center'|'end'|'between'|'around'|'evenly'; row_gap?: 'tight'|'wide'; gap_px?: number; tablet?: { density?: 'comfortable'|'compact'; hide_search?: boolean; hide_bar?: boolean }; mobile?: { density?: 'comfortable'|'compact'; hide_search?: boolean; hide_bar?: boolean }; element_order?: ('brand'|'search'|'icons')[]; icons?: { icon: 'whatsapp'|'cart'|'heart'|'user'|'phone'|'globe'|'search'; label: string; labels?: ChromeLabels; badge?: boolean; href: string }[]; bar_links?: { label: string; href: string; labels?: ChromeLabels }[]; bar_cta_label?: string; bar_cta_labels?: ChromeLabels; bar_cta_href?: string; search_placeholder_labels?: ChromeLabels };
  footer?: { layout?: 'split'|'stacked'; surface?: 'default'|'dark'; lines?: (string | ChromeLabels)[]; links?: { label: string; href: string; labels?: ChromeLabels }[]; groups?: { title: string; title_labels?: ChromeLabels; links: { label: string; href: string; labels?: ChromeLabels }[] }[]; socials?: { icon: string; label: string; href: string }[] };
  /** Server-owned flag the editor does not edit but must round-trip untouched. */
  follow_workspace?: boolean;
  /** ADR-020: the storefront chrome opt-in (version 1, optional tabs and trust rows). */
  storefront?: import('./storefrontChrome').StorefrontSettings;
  /** «يظهر في جوجل»: search engines may index the site. Off is the key's absence; the Simple
      Studio sets it, this editor round-trips it untouched. */
  seo?: { index: true };
};

export function settingsPayload(project: Project): SiteSettingsValue {
  return previewPayload(project, 'desktop').theme as SiteSettingsValue;
}

/** The settings GET/PUT payload: the stored doc plus read-only preview views - what
    visitors get (workspace base merged under stored settings) and the base alone. */
export type SiteSettingsResponse = { value: SiteSettingsValue; resolved?: SiteSettingsValue; base?: SiteSettingsValue; edit_token?: string };

/** Mirror of the server's _merge_site_settings: explicit site settings win over the
    workspace base, per token for colors and per key for the header. */
export function mergeSiteSettings(base: SiteSettingsValue | undefined, explicit: SiteSettingsValue | undefined): SiteSettingsValue {
  const b = base ?? {}, e = explicit ?? {};
  const out: SiteSettingsValue = { ...b };
  if (e.colors) out.colors = { light: { ...(b.colors?.light ?? {}), ...(e.colors.light ?? {}) } };
  if (e.typography) out.typography = e.typography;
  if (e.shape) out.shape = e.shape;
  if (e.header) out.header = { ...(b.header ?? {}), ...e.header };
  if (e.footer) out.footer = e.footer;
  // Mirrors the server: the storefront opt-in belongs to the site, never to the workspace base.
  if (e.storefront) out.storefront = e.storefront;
  if (e.seo) out.seo = e.seo;
  return out;
}

const HEX = /^#[0-9a-fA-F]{6}$/;
const FONTS = new Set(['sans-serif', 'serif', 'monospace', 'plex-arabic', 'exo']);

// Applies a stored settings value onto a project, refusing anything invalid. Only the
// fields the studio owns: palette, typeface, radius, brand name.
export function applySettings(project: Project, value: SiteSettingsValue): Project {
  if (!value || typeof value !== 'object') return project;
  const next = structuredClone(project);
  const light = value.colors?.light;
  if (light) {
    if (typeof light.background === 'string' && HEX.test(light.background)) next.colors.background = light.background;
    if (typeof light.foreground === 'string' && HEX.test(light.foreground)) next.colors.foreground = light.foreground;
    if (typeof light.primary === 'string' && HEX.test(light.primary)) next.colors.accent = light.primary;
  }
  const family = value.typography?.family;
  if (typeof family === 'string' && FONTS.has(family)) next.font = family as Project['font'];
  const radius = value.shape?.radius;
  if (typeof radius === 'number' && Number.isInteger(radius) && radius >= 0 && radius <= 40) next.radius = radius;
  const links = value.header?.links, actions = value.header?.actions, lines = value.footer?.lines, footerLinks = value.footer?.links, logo = value.header?.logo, footerGroups = value.footer?.groups;
  if (links !== undefined || actions !== undefined || lines !== undefined || footerLinks !== undefined || logo !== undefined || footerGroups !== undefined) {
    const base = next.chrome ?? { links: [], actions: [], footer: [] };
    const chrome = { ...base };
    if (validChromeLinks(footerLinks, 8)) chrome.footerLinks = footerLinks.map(l => ({ label: l.label.trim(), href: l.href }));
    if (validChromeLinks(links, 8)) chrome.links = links.map(l => ({ label: l.label.trim(), href: l.href }));
    if (validChromeLinks(actions, 4)) chrome.actions = actions.map(l => ({ label: l.label.trim(), href: l.href }));
    if (Array.isArray(lines) && lines.length <= 4 && lines.every(x => (typeof x === 'string' && x.trim() && x.length <= 120) || (x && typeof x === 'object' && ['ar','en'].some(k => typeof (x as ChromeLabels)[k as 'ar'|'en'] === 'string')))) chrome.footer = lines.map(x => (typeof x === 'string' ? x.trim() : (x.ar ?? x.en ?? '').trim())).filter(Boolean);
    if (typeof logo === 'string' && logo.trim() && logo.length <= 300 && safeNativeUrl(logo, true) && /^(\/|https:\/\/)/.test(logo)) chrome.logo = logo;
    if (validFooterGroups(footerGroups)) chrome.footerGroups = footerGroups.map(g => ({ title: g.title, links: g.links.map(l => ({ label: l.label, href: l.href })) }));
    next.chrome = chrome;
  }
  const brand = value.header?.brand;
  if (typeof brand === 'string' && brand.trim() && brand.length <= 100) next.name = brand.trim();
  return next;
}

export function createSitePagesClient(options: { baseUrl: string; fetchImpl?: FetchLike }) {
  const { baseUrl } = options;
  const fetchImpl = options.fetchImpl ?? fetch;
  const call = <T>(method: string, path: string, body?: unknown) => request<T>(fetchImpl, baseUrl, method, path, body);
  return {
    baseUrl,
    discoverData: () => call<{modules:unknown[];collections?:unknown[]}>('GET','/site/data'),
    // The shop's categories the storefront header bar and footer draw (ADR-020 D3).
    shopCategories: () => call<{items:{label:string;href:string}[]}>('GET','/site/data/shop-categories'),
    // A listing-mode card column renders one page of the catalogue. The canvas asks for
    // page one and the answer says how many pages there are, so the author sees the grid
    // they are shipping instead of an empty section.
    previewData: (tree:PageNode,language:string,device:string,page=1) => call<{tree:PageNode;html:string;listing?:{page:number;pages:number}|null}>('POST','/site/data/preview',{tree,language,device,page}),
    // The shop's blocks drawn by the server for the canvas (ADR-020 P2-D7).
    shopBlockPreview: (node:PageNode,language:string,device:string) => call<{html:string;sample:boolean}>('POST','/site/storefront/block-preview',{node,language,device}),
    listPages: () => call<ListResponse<PageSummary>>('GET', '/site/pages'),
    createPage: (project: Project, slug?: string) => call<PageDetail>('POST', '/site/pages', createPayload(project, slug)),
    createNativePage: (payload: {slug:string;titles:Record<string,string>;tree:PageNode}) => call<PageDetail>('POST', '/site/pages', payload),
    getPage: (pageId: string) => call<PageDetail>('GET', `/site/pages/${pageId}`),
    saveTreeDraft: (pageId: string, tree: PageNode, expectedToken?: string, titles?:Record<string,string>) => call<PageDetail>('PUT', `/site/pages/${pageId}/draft`, { tree, ...(expectedToken?{expected_token:expectedToken}:{}),...(titles?{titles}:{}) }),
    // Rename: the titles only. The address and both trees stay, and a published page
    // keeps its public title until the next publish (page-engine.md).
    renamePage: (pageId: string, titles: Record<string, string>) => call<PageDetail>('PUT', `/site/pages/${pageId}/titles`, { titles }),
    saveDraft: (pageId: string, project: Project, titles?: Record<string, string>) => call<PageDetail>('PUT', `/site/pages/${pageId}/draft`, { ...draftPayload(project), ...(titles ? { titles } : {}) }),
    publish: (pageId: string) => call<PageDetail>('POST', `/site/pages/${pageId}/publish`),
    getPublicAccess: (pageId: string) => call<PublicAccess>('GET', `/site/pages/${pageId}/public-access`),
    setPublicAccess: (pageId: string, enabled: boolean) => call<PublicAccess>('PUT', `/site/pages/${pageId}/public-access`, { enabled }),
    setConnectedDataAccess: (pageId: string, enabled: boolean, audienceVersion: string) => call<PublicAccess>('PUT', `/site/pages/${pageId}/connected-data-access`, { enabled, audience_version: audienceVersion }),
    // Must mirror AUDIENCE_POLICY_CONNECTED in system/core/backend app/platform/site/service.py;
    // the writer refuses any other version so stale cached wording can never approve silently.
    connectedDataAudienceVersion: 'mizan.site-audience.connected-data.v1' as const,
    listRevisions: (pageId: string) => call<ListResponse<Revision>>('GET', `/site/pages/${pageId}/revisions`),
    rollback: (pageId: string, revisionId: string) => call<PageDetail>('POST', `/site/pages/${pageId}/rollback/${revisionId}`),
    setHome: (pageId: string) => call<PageDetail>('POST', `/site/pages/${pageId}/home`),
    clearHome: (pageId: string) => call<PageDetail>('DELETE', `/site/pages/${pageId}/home`),
    listDraftSnapshots: (pageId: string) => call<ListResponse<DraftSnapshot>>('GET', `/site/pages/${pageId}/draft-snapshots`),
    restoreDraftSnapshot: (pageId: string, snapshotId: string) => call<PageDetail>('POST', `/site/pages/${pageId}/draft-snapshots/${snapshotId}/restore`),
    discardDraft: (pageId: string) => call<PageDetail>('POST', `/site/pages/${pageId}/discard-draft`),
    getSettings: () => call<SiteSettingsResponse>('GET', '/site/settings'),
    saveSharedSettings: (value:SiteSettingsValue, expectedToken:string) => call<SiteSettingsResponse>('PUT','/site/settings',{value,expected_token:expectedToken}),
    putSettings: (project: Project) => call<{ value: SiteSettingsValue }>('PUT', '/site/settings', { value: settingsPayload(project) }),
    archive: (pageId: string) => call<PageSummary>('POST', `/site/pages/${pageId}/archive`),
    reopen: (pageId: string) => call<PageSummary>('POST', `/site/pages/${pageId}/reopen`),
  };
}

/** The client the page lists and the create form share. */
export type SitePagesClient = ReturnType<typeof createSitePagesClient>;
