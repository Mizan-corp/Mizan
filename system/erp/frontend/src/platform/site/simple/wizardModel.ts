// The start wizard's answers and the pure rules around them: defaults from the shop's own
// records, step checks, and the exact build body ADR-017 D4 names. No React, no fetch.
import {
  PRODUCTS_CONSENT_VERSION, PRODUCTS_WORDING, SERVICES_CONSENT_VERSION,
  type BuildBody, type Colors, type Lang, type ProductSwitches, type Sells, type SimpleState,
} from './simpleApi';
import { callableNumber, type PhoneRule } from '@app/lib/phone';

/** keep: the site's current logo · upload: a new picture · name: the shop's name in a clear typeface. */
export type LogoKind = 'keep' | 'upload' | 'name' | 'none';
export type NameStyle = 'cairo' | 'plex-arabic' | 'exo';
export type LangChoice = 'both' | 'ar' | 'en';
export type PaletteId = 'site' | 'logo' | 'brick' | 'olive' | 'orange' | 'navy' | 'teal' | 'ink';

export type Answers = {
  nameAr: string;
  nameEn: string;
  whatsapp: string;
  phoneRule: PhoneRule | null;
  logo: LogoKind;
  logoUrl: string;
  /** The logo the site shows today (its header), offered first as «خلّي الشعار الحالي». */
  currentLogo: string;
  logoStyle: NameStyle;
  palette: PaletteId;
  logoColors: Colors | null;
  /** The colours the site has today, offered first as «ألوان موقعك الحالية». */
  siteColors: Colors | null;
  activity: string;
  sells: Sells;
  languages: LangChoice;
  products: { selection: 'all_active' | 'none'; showPrices: boolean; showImages: boolean; currency: string };
  replace: string[];
};

/** The mockup's six ready palettes (studio-simple/data.js): primary, dark, soft surface. */
export const PALETTES: { id: Exclude<PaletteId, 'logo' | 'site'>; ar: string; p: string; d: string; s: string }[] = [
  { id: 'brick', ar: 'طوبي', p: '#B3412A', d: '#2B1712', s: '#FBEDE8' },
  { id: 'olive', ar: 'زيتوني', p: '#5C6B1F', d: '#1F2410', s: '#F1F3E4' },
  { id: 'orange', ar: 'برتقالي', p: '#D2600A', d: '#2A1A0C', s: '#FDEFE2' },
  { id: 'navy', ar: 'كحلي ودهبي', p: '#1D3A6E', d: '#0E1A30', s: '#F6EFD9' },
  { id: 'teal', ar: 'تركواز', p: '#0F7C80', d: '#0B2627', s: '#E3F3F3' },
  { id: 'ink', ar: 'أسود وأصفر', p: '#1A1A1A', d: '#111111', s: '#FFF6CC' },
];

/** Mizan's activities, worded as the ERP names them; the kit ships copy for some and falls back
    to `general` for the rest (D2.1). Choosing one here only picks the copy. */
export const ACTIVITIES: { id: string; ar: string }[] = [
  { id: 'retail', ar: 'تجارة، تجزئة، وسوبرماركت' },
  { id: 'electronics', ar: 'محل صيانة وإلكترونيات' },
  { id: 'healthcare', ar: 'عيادات ومراكز طبية ومستشفيات' },
  { id: 'restaurant', ar: 'مطاعم، كافيهات، وضيافة' },
  { id: 'pharmacy', ar: 'صيدليات ومستلزمات طبية' },
  { id: 'general', ar: 'نشاط تاني' },
];

/** Activities the wizard used to offer (ADR-023), in the saved answers of sites built then. The
    server reads them the same way (site_kit.py). */
const MOVED: Record<string, string> = { maintenance: 'electronics', salon: 'general', ecommerce: 'general' };
const current = (id: unknown) => { const a = String(id ?? ''); return MOVED[a] ?? a; };

export const STEPS = 5;
const HEX = /^#[0-9A-Fa-f]{6}$/;
const ARABIC = /[\u0600-\u06FF]/;

export function paletteColors(id: PaletteId, logoColors: Colors | null, siteColors: Colors | null = null): Colors {
  if (id === 'logo' && logoColors) return logoColors;
  if (id === 'site' && siteColors) return siteColors;
  const p = PALETTES.find(x => x.id === id) ?? PALETTES[0];
  return { primary: p.p, dark: p.d, background: '#FFFFFF', card: p.s, foreground: p.d };
}

/** White or near-black, whichever reads better on `hex` (the server does the same, D2.2). */
export function readableOn(hex: string): string {
  if (!HEX.test(hex)) return '#FFFFFF';
  const ch = (i: number) => { const c = parseInt(hex.slice(i, i + 2), 16) / 255; return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; };
  const l = 0.2126 * ch(1) + 0.7152 * ch(3) + 0.0722 * ch(5);
  const onWhite = 1.05 / (l + 0.05), onInk = (l + 0.05) / (0.0144 + 0.05);
  return onWhite >= onInk ? '#FFFFFF' : '#111111';
}

/**
 * A WhatsApp number in the international form the kit turns into `https://wa.me/<digits>`: a mobile of the
 * shop's country, or a number from abroad with its country code. Empty is allowed (null). Without the
 * country's rule the server alone checks it.
 */
export function normalizeWhatsapp(raw: string, rule: PhoneRule | null): { ok: boolean; value: string | null } {
  if (!raw.trim()) return { ok: true, value: null };
  if (!rule) return { ok: true, value: raw.trim() };
  const found = callableNumber(raw, rule);
  if (!found || found.landline) return { ok: false, value: null };
  return { ok: true, value: found.number.startsWith('+') ? found.number : `+${rule.cc}${found.number.slice(rule.trunk.length)}` };
}

export function langList(choice: LangChoice): Lang[] {
  return choice === 'both' ? ['ar', 'en'] : [choice];
}

function prefillName(name: unknown): { ar: string; en: string } {
  if (typeof name === 'string') {
    const n = name.trim().slice(0, 80);
    return ARABIC.test(n) ? { ar: n, en: '' } : { ar: n, en: n };
  }
  if (name && typeof name === 'object') {
    const [ar, en] = (['ar', 'en'] as const).map(l => { const v = (name as Partial<Record<Lang, unknown>>)[l]; return typeof v === 'string' ? v.trim().slice(0, 80) : ''; });
    return { ar, en: en === ar && ARABIC.test(en) ? '' : en }; // the Arabic name again isn't an English one
  }
  return { ar: '', en: '' };
}

/** The activity's usual offer, as the mockup sets it when the owner picks an activity. */
export function sellsFor(activity: string, can: { products: boolean; services: boolean }): Sells {
  const serviceFirst = activity === 'healthcare';
  return {
    products: can.products && !serviceFirst,
    services: can.services && (serviceFirst || activity === 'electronics' || activity === 'retail'),
    track: activity === 'electronics',
    accounts: false,
  };
}

/**
 * First answers: the saved ones when the kit already ran (the owner is changing them), otherwise
 * the shop's own records (`prefill`) and the products record's current display switches.
 */
export function initialAnswers(state: SimpleState, switches: ProductSwitches | null, site: SiteLook | null = null): Answers {
  const pre = state.prefill ?? {};
  const saved = state.answers ?? null;
  const brand = typeof site?.header?.brand === 'string' ? site.header.brand.trim().slice(0, 80) : '';
  const fromStore = prefillName(pre.name);
  // The header brand is one string the site shows in every language: it fills the field of its
  // own script, and the other field too unless the shop's records name it in that language.
  const fromBrand = brand ? (ARABIC.test(brand)
    ? { ar: brand, en: fromStore.en && !ARABIC.test(fromStore.en) ? fromStore.en : brand }
    : { ar: ARABIC.test(fromStore.ar) ? fromStore.ar : brand, en: brand }) : null;
  // A name the header already carries per language (header.brand_labels) is that language's name.
  const labels = site?.header?.brand_labels as Partial<Record<Lang, unknown>> | undefined;
  for (const l of ['ar', 'en'] as const) {
    const own = typeof labels?.[l] === 'string' ? (labels[l] as string).trim().slice(0, 80) : '';
    if (fromBrand && own) fromBrand[l] = own;
  }
  const name = saved?.name ? { ar: saved.name.ar ?? '', en: saved.name.en ?? '' } : fromBrand ?? fromStore;
  const known = ACTIVITIES.some(a => a.id === current(pre.activity)) ? current(pre.activity) : 'general';
  const activity = saved?.activity && ACTIVITIES.some(a => a.id === current(saved.activity)) ? current(saved.activity) : known;
  const can = { products: pre.has_inventory !== false && (pre.product_count ?? 0) > 0, services: !!pre.has_helpdesk && (pre.service_count ?? 0) > 0 };
  const kitSells = pre.sells && activity === known ? pre.sells : null;
  const tracks = pre.has_tracking !== false; // no active module has records to follow: no page for it
  const sells: Sells = saved?.sells
    ? { products: !!saved.sells.products, services: !!saved.sells.services, track: !!saved.sells.track && tracks, accounts: !!saved.sells.accounts }
    : kitSells
      // The activity's default, plus services whenever Help Desk already lists some.
      ? { products: !!kitSells.products && can.products, services: (!!kitSells.services || (pre.service_count ?? 0) > 0) && can.services, track: !!kitSells.track && tracks, accounts: !!kitSells.accounts }
      : { ...sellsFor(activity, can), ...(tracks ? {} : { track: false }) };
  const savedLogo = saved?.logo;
  const headerLogo = typeof site?.header?.logo === 'string' && /^(\/|https:\/\/)/.test(site.header.logo) ? site.header.logo : '';
  const savedUrl = savedLogo?.kind === 'upload' && typeof savedLogo.url === 'string' ? savedLogo.url : '';
  // The logo the site shows today: its header's, else the one recorded last time, else the workspace's.
  const currentLogo = headerLogo || savedUrl || (pre.logo ?? '');
  const logo: LogoKind = savedLogo?.kind === 'name' || savedLogo?.kind === 'none' ? 'name' : currentLogo ? 'keep' : 'name';
  const style = savedLogo?.style === 'plex-arabic' || savedLogo?.style === 'exo' ? savedLogo.style : 'cairo';
  const siteColors = colorsOf(site?.colors?.light) ?? colorsOf(saved?.colors);
  const savedColors = saved?.colors;
  const named = savedColors?.primary ? PALETTES.find(p => p.p.toLowerCase() === String(savedColors.primary).toLowerCase())?.id : undefined;
  const palette: PaletteId = named ?? (siteColors ? 'site' : 'brick');
  const logoColors: Colors | null = null;
  const langs = saved?.languages;
  const languages: LangChoice = langs && langs.length === 1 ? langs[0] : 'both';
  const showPrices = switches?.recorded_schema ? switches.show_prices : true;
  const showImages = switches?.recorded_schema ? switches.show_images : true;
  // Products already chosen on the site (an existing shop) stay as they are unless the owner
  // asks for every product; a shop with none on the site starts with the ones it has now.
  const selection = switches && switches.counts.on_site > 0 ? 'none' : 'all_active';
  return {
    nameAr: name.ar, nameEn: name.en,
    whatsapp: saved?.whatsapp ?? pre.phone ?? '', phoneRule: state.phone_rule ?? null,
    logo, logoUrl: '', currentLogo, logoStyle: style,
    palette, logoColors, siteColors,
    activity, sells, languages,
    products: { selection, showPrices, showImages, currency: switches?.currency || 'EGP' },
    replace: [],
  };
}

/** The parts of the site settings the wizard starts from (GET /site/settings). */
export type SiteLook = { header?: { brand?: unknown; brand_labels?: unknown; logo?: unknown }; colors?: { light?: Record<string, string> } };

function colorsOf(light: Partial<Record<string, unknown>> | undefined | null): Colors | null {
  if (!light) return null;
  const hex = (k: string) => (typeof light[k] === 'string' && HEX.test(light[k] as string) ? (light[k] as string).toUpperCase() : '');
  const primary = hex('primary'), dark = hex('dark');
  if (!primary || !dark) return null;
  return { primary, dark, background: hex('background') || '#FFFFFF', card: hex('card') || '#F4F4F4', foreground: hex('foreground') || dark };
}

export type StepProblem = '' | 'name' | 'whatsapp' | 'logo' | 'too_many';

export function stepProblem(step: number, a: Answers, activeProducts: number | null, limit = 200): StepProblem {
  if (step === 1) {
    if (!a.nameAr.trim() && !a.nameEn.trim()) return 'name';
    if (a.nameAr.length > 80 || a.nameEn.length > 80) return 'name';
    if (!normalizeWhatsapp(a.whatsapp, a.phoneRule).ok) return 'whatsapp';
  }
  if (step === 2 && a.logo === 'upload' && !a.logoUrl) return 'logo';
  if (step === 4 && a.sells.products && a.products.selection === 'all_active' && activeProducts !== null && activeProducts > limit) return 'too_many';
  return '';
}

/** The shop name per site language; a missing translation borrows the other one so every
    language the kit writes has a name (D2.3). */
export function namesFor(a: Answers): Partial<Record<Lang, string>> {
  const ar = a.nameAr.trim(), en = a.nameEn.trim();
  const out: Partial<Record<Lang, string>> = {};
  for (const l of langList(a.languages)) out[l] = (l === 'ar' ? ar || en : en || ar);
  return out;
}

export function buildBody(a: Answers, stateToken: string, consentVersion: string = PRODUCTS_CONSENT_VERSION): BuildBody {
  const body: BuildBody = {
    state_token: stateToken,
    name: namesFor(a),
    whatsapp: normalizeWhatsapp(a.whatsapp, a.phoneRule).value,
    logo: a.logo === 'keep' && a.currentLogo ? { kind: 'upload', url: a.currentLogo }
      : a.logo === 'upload' && a.logoUrl ? { kind: 'upload', url: a.logoUrl }
      : a.logo === 'name' ? { kind: 'name', style: a.logoStyle } : { kind: 'none' },
    colors: paletteColors(a.palette, a.logoColors, a.siteColors),
    languages: langList(a.languages),
    activity: a.activity,
    sells: { ...a.sells },
    existing: 'keep',
    replace: [...a.replace].sort(),
  };
  if (a.sells.products) {
    body.products = {
      selection: a.products.selection,
      show_prices: a.products.showPrices,
      show_images: a.products.showImages,
      currency: a.products.showPrices ? (a.products.currency || 'EGP') : null,
      consent_version: consentVersion,
      wording: PRODUCTS_WORDING,
    };
  }
  if (a.sells.services) {
    body.services = { selection: 'all_active', show_description: true, show_starting_price: true, consent_version: SERVICES_CONSENT_VERSION };
  }
  return body;
}
