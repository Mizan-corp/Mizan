// The storefront chrome and blocks in the canvas (ADR-020). Each component mirrors one function
// of system/core/backend/app/platform/site/render.py for a site that opts in
// (`storefront.version === 1`): the header and footer branches of _theme_chrome, _tab_bar,
// _trust_strip, _page_band_html and _empty_state_html. The markup must stay identical:
// storefrontParity.test.tsx renders the inputs in tests/fixtures/storefront_chrome/parity.json
// and compares them, node for node, with what render.py produced for the same inputs.
import { createContext, useContext, type CSSProperties, type MouseEvent, type ReactNode } from 'react';
import { latinDigits } from '@/lib/format';
import type { PageNode } from './pagetree';
import { deriveTokens } from './storefrontTokens';
import './storefront.generated.css';
import { chromeLabel, HeaderIcon, SocialIcon, SOCIAL_ICON_PATHS, HEADER_ICON_PATHS, isolatePhones, safeUrl } from './treerender';
import type { ThemeChrome } from './treerender';
import { IconGlyph, ICON_MARKUP } from './nativeIcons';

export type LabelMap = { ar?: string; en?: string };
export type StorefrontTab = { icon: string; label?: string; labels?: LabelMap; href?: string };
export type StorefrontTrust = { icon: string; title?: string; title_labels?: LabelMap; text?: string; text_labels?: LabelMap };
export type StorefrontSettings = { version: 1; tabs?: StorefrontTab[]; trust?: StorefrontTrust[] };
export type FooterSpec = {
  lines?: (string | LabelMap)[]; links?: { label?: string; labels?: LabelMap; href: string }[];
  groups?: { title?: string; title_labels?: LabelMap; links?: { label?: string; labels?: LabelMap; href: string }[] }[];
  socials?: { icon: string; label: string; href: string }[]; surface?: 'default' | 'dark'; layout?: string;
};
/** How links resolve: the canvas keeps them as written, the parity test applies render.py's _site_link. */
export type Linker = (href: string) => string;
export type LocaleSwitch = { code: string; label: string; href: string };
/** What a block may know about its page (render.py _PAGE_CTX). */
export type PageContext = { title?: string; isHome?: boolean; notice?: boolean; homeHref?: string | null; search?: { action: string; placeholder: string } | null };

const AR = (lang: string) => lang.split('-')[0] === 'ar';
const ui = (lang: string, ar: string, en: string) => AR(lang) ? ar : en;
const stop = (e: MouseEvent) => e.preventDefault();
const identity: Linker = h => h;

export function storefrontOf(theme: { storefront?: unknown } | undefined): StorefrontSettings | null {
  const sf = theme?.storefront as StorefrontSettings | undefined;
  return sf && typeof sf === 'object' && sf.version === 1 ? sf : null;
}

function linkRows(entries: { label?: unknown; labels?: LabelMap; href?: unknown }[] | undefined, limit: number, lang: string, link: Linker) {
  const out: { href: string; label: string }[] = [];
  for (const entry of (entries ?? []).slice(0, limit)) {
    if (!entry || typeof entry !== 'object') continue;
    const href = safeUrl(entry.href, 'href');
    const label = chromeLabel(entry.labels, lang, 80, typeof entry.label === 'string' ? entry.label : '');
    if (!href || !label) continue;
    out.push({ href: link(href), label: label.slice(0, 40) });
  }
  return out;
}

const menuOpen = <svg className="mz-menu-open" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" aria-hidden="true"><path d="M4 6h16M4 12h16M4 18h16" /></svg>;
const menuClose = <svg className="mz-menu-close" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>;

/** The storefront header (render.py _theme_chrome, storefront=True). */
type ChromeLink = { label?: unknown; labels?: LabelMap; href?: unknown; icon?: unknown; badge?: unknown };
type ThemeParts = { header?: ThemeChrome; footer?: FooterSpec };
const SF_ICON_ORDER = ['whatsapp', 'user', 'cart'];
const SF_ICON_LABELS: Record<string, [string, string]> = { whatsapp: ['واتساب', 'WhatsApp'], user: ['حسابي', 'My account'], cart: ['السلة', 'Cart'] };
const TRACK_LABEL: LabelMap = { ar: 'تتبع جهازك', en: 'Track device' };
const LOCALE_SHORT: Record<string, string> = { ar: 'ع', en: 'EN' };

/** render.py _chrome_entries: every link the chrome names. */
function chromeEntries(theme: ThemeParts): ChromeLink[] {
  const h = (theme.header ?? {}) as { links?: ChromeLink[]; actions?: ChromeLink[] };
  const f = theme.footer ?? {};
  const out: ChromeLink[] = [];
  for (const src of [h.links, h.actions, f.links as ChromeLink[] | undefined, f.socials as ChromeLink[] | undefined]) out.push(...(src ?? []).filter(e => e && typeof e === 'object'));
  for (const g of f.groups ?? []) if (g && typeof g === 'object') out.push(...((g.links ?? []) as ChromeLink[]).filter(e => e && typeof e === 'object'));
  return out;
}
/** render.py _whatsapp_href. */
export function whatsappHref(theme: ThemeParts): string | null {
  const icons = ((theme.header as { icons?: ChromeLink[] } | undefined)?.icons ?? []) as ChromeLink[];
  for (const e of [...icons, ...chromeEntries(theme)]) {
    if (!e || typeof e !== 'object') continue;
    const href = safeUrl(e.href, 'href');
    if (href && (e.icon === 'whatsapp' || /^https:\/\/(?:wa\.me|api\.whatsapp\.com)\//.test(href))) return href;
  }
  return null;
}
/** render.py follows_devices: customers follow their devices on this site. */
function followsDevices(theme: ThemeParts): boolean {
  return chromeEntries(theme).some(e => { const h = safeUrl(e.href, 'href'); return !!h && h.startsWith('/') && linkPath(h) === '/track'; });
}
/** render.py _names_whatsapp: a footer line that says the shop's WhatsApp and its number becomes the link. */
function namesWhatsapp(line: string, href: string): boolean {
  const number = /(?:wa\.me\/|[?&]phone=)\+?(\d{8,15})/.exec(href)?.[1];
  const digits = latinDigits(line).replace(/\D/g, '');
  return !!number && /واتس|whats/i.test(line) && digits.includes(number.slice(-9));
}
/** render.py _storefront_icons. */
export function storefrontIcons(theme: ThemeParts): ChromeLink[] {
  const icons = (((theme.header as { icons?: ChromeLink[] } | undefined)?.icons ?? []) as ChromeLink[]).filter(e => e && typeof e === 'object').map(e => ({ ...e }));
  const have = new Set(icons.map(e => e.icon));
  const paths = new Set(chromeEntries(theme).map(e => safeUrl(e.href, 'href')).filter((h): h is string => !!h && h.startsWith('/')).map(linkPath));
  const derived: [string, string][] = [];
  if (!have.has('whatsapp')) { const wa = whatsappHref(theme); if (wa) derived.push(['whatsapp', wa]); }
  if (!have.has('user') && paths.has('/account')) derived.push(['user', '/account']);
  if (!have.has('cart') && paths.has('/cart')) derived.push(['cart', '/cart']);
  for (const [name, href] of derived) icons.push({ icon: name, label: SF_ICON_LABELS[name][0], labels: { en: SF_ICON_LABELS[name][1] }, href, ...(name === 'cart' ? { badge: true } : {}) });
  const rank = (e: ChromeLink) => { const i = SF_ICON_ORDER.indexOf(String(e.icon)); return i < 0 ? SF_ICON_ORDER.length : i; };
  return icons.map((e, i) => [e, i] as const).sort((a, b) => rank(a[0]) - rank(b[0]) || a[1] - b[1]).map(([e]) => e);
}
/** render.py _shop_categories. */
export function shopCategories(header: ThemeChrome | undefined, categories?: ChromeLink[] | null): ChromeLink[] {
  const own = (((header as { bar_links?: ChromeLink[] } | undefined)?.bar_links ?? []) as ChromeLink[]).filter(e => e && typeof e === 'object');
  if (own.length) return own;
  return (categories ?? []).filter(e => e && typeof e === 'object').slice(0, 12);
}

export function StorefrontHeader({ header, footer, categories, lang, link = identity, homeHref, linkLang, locale = [], pagePath, cartCount }: {
  header?: ThemeChrome; footer?: FooterSpec; categories?: ChromeLink[] | null; lang: string; link?: Linker; homeHref?: string | null; linkLang?: string | null;
  locale?: LocaleSwitch[]; pagePath?: string | null; cartCount?: number | null;
}) {
  if (!header) return null;
  const brand = chromeLabel(header.brand_labels, lang, 80, typeof header.brand === 'string' ? header.brand : '');
  const order = header.element_order?.length ? header.element_order : null;
  const orderMap: Record<string, number> = {};
  if (order) { order.forEach((tok, i) => { orderMap[tok] = i + 1; }); for (const tok of ['brand', 'search', 'icons']) if (!(tok in orderMap)) orderMap[tok] = Object.keys(orderMap).length + 1; }
  const ordStyle = (key: string) => order ? ({ [`--ord-${key}`]: orderMap[key] } as CSSProperties) : undefined;
  const logo = header.logo ? safeUrl(header.logo, 'url') : null;
  const showBrand = header.show_brand_with_logo === true;
  const logoAlt = (typeof header.logo_alt === 'string' && header.logo_alt.trim()) ? header.logo_alt : brand;
  let logoEl: ReactNode = logo ? <img className="mz-site-logo" style={ordStyle('brand')} src={logo} alt={logoAlt.trim().slice(0, 120)} /> : null;
  let brandEl: ReactNode = brand && (!logo || showBrand) ? <span className="mz-site-brand" style={ordStyle('brand')}>{brand.slice(0, 80)}</span> : null;
  if (homeHref && (brandEl || logoEl)) {
    brandEl = <a className="mz-site-brand-link" style={ordStyle('brand')} href={homeHref} onClick={stop}>{logoEl}{brandEl}</a>;
    logoEl = null;
  }
  const own = [...linkRows(header.links, 8, lang, link), ...linkRows(header.actions, 4, lang, link)];
  const cats = linkRows(shopCategories(header, categories) as never, 12, lang, link);
  const current = pagePath && pagePath.replace(/^\/+|\/+$/g, '') ? link('/' + pagePath.replace(/^\/+|\/+$/g, '')) : null;
  const marked = (rows: { href: string; label: string }[], key: string) => rows.map((l, i) => <a key={key + i} href={l.href} aria-current={current && l.href === current ? 'page' : undefined} onClick={stop}>{l.label}</a>);
  let search: ReactNode = null;
  const target = header.search_target;
  if (header.search_enabled === true && typeof target === 'string' && target.startsWith('/') && safeUrl(target, 'href')) {
    const placeholder = chromeLabel(header.search_placeholder_labels, lang, 80, String(header.search_placeholder ?? '')).slice(0, 80);
    search = <form className="mz-header-search" style={ordStyle('search')} role="search" action={link(target).split('?')[0]} method="get" onSubmit={e => e.preventDefault()}>
      <input type="search" name="q" placeholder={placeholder} aria-label={placeholder} />
      {linkLang ? <input type="hidden" name="lang" value={linkLang} /> : null}
      <button type="submit" aria-label={placeholder || 'Search'}><HeaderIcon name="search" /></button>
    </form>;
  }
  const icons = (storefrontIcons({ header, footer }) as NonNullable<ThemeChrome['icons']>).slice(0, 6).map(e => ({ icon: String(e?.icon ?? ''), href: safeUrl(e?.href, 'href'), label: chromeLabel(e?.labels, lang, 80, String(e?.label ?? '')).slice(0, 40), badge: e?.badge === true }))
    .filter(e => e.href && e.label && e.icon in HEADER_ICON_PATHS);
  const iconsEl = icons.length ? <div className="mz-header-icons" style={ordStyle('icons')}>{icons.map((ic, i) => (
    <a key={i} className={ic.icon === 'whatsapp' ? 'mz-header-icon mz-header-icon-whatsapp' : 'mz-header-icon'} href={link(ic.href as string)} aria-label={ic.label} title={ic.label} onClick={stop}>
      <HeaderIcon name={ic.icon} />{ic.badge && typeof cartCount === 'number' && ic.icon === 'cart' && cartCount > 0 ? <span className="mz-header-icon-count">{cartCount < 100 ? cartCount : '99+'}</span> : null}
    </a>))}</div> : null;
  const localeEl = locale.length ? <div className="mz-header-locale">{locale.map(s => <a key={s.code} className="mz-locale-switch" href={s.href} hrefLang={s.code} aria-label={s.label} onClick={stop}><span className="mz-locale-long">{s.label}</span><span className="mz-locale-short" aria-hidden="true">{LOCALE_SHORT[s.code] ?? s.code.toUpperCase()}</span></a>)}</div> : null;
  const ctaLabel = chromeLabel(header.bar_cta_labels, lang, 80, String(header.bar_cta_label ?? '')).trim();
  const ctaHref = header.bar_cta_href ? safeUrl(header.bar_cta_href, 'href') : null;
  const cta = ctaLabel && ctaHref ? <a className="mz-header-cta" href={link(ctaHref)} onClick={stop}>{ctaLabel.slice(0, 40)}</a> : null;
  const barItems = marked(cats, 'c');
  const bar = barItems.length || cta ? <div className="mz-header-bar-wrap"><div className="mz-header-bar">{barItems.length ? <nav>{barItems}</nav> : null}{cta}</div></div> : null;
  const menu = own.length || barItems.length || cta ? <details className="mz-header-menu">
    <summary aria-label={ui(lang, 'القائمة', 'Menu')}>{menuOpen}{menuClose}</summary>
    <nav>{marked(own, 'mo')}{marked(cats, 'mc')}{cta}</nav>
  </details> : null;
  if (!logoEl && !brandEl && !own.length && !search && !iconsEl && !localeEl && !bar) return null;
  const dev = (d: 'tablet' | 'mobile', p: string) => {
    const o = header[d] ?? {};
    return `${o.density === 'compact' ? ` ${p}density-compact` : ''}${o.hide_search === true ? ` ${p}hide-search` : ''}${o.hide_bar === true ? ` ${p}hide-bar` : ''}`;
  };
  const gap = typeof header.gap_px === 'number' && Number.isInteger(header.gap_px) && header.gap_px >= 0 && header.gap_px <= 64 ? header.gap_px : null;
  const rich = !!(search || iconsEl || bar);
  const cls = (header.layout === 'centered' ? 'mz-site-header mz-header-centered' : 'mz-site-header') + ' mz-header-band'
    + (header.surface === 'dark' ? ' mz-site-header-dark' : '') + (header.sticky ? ' mz-sticky' : '')
    + (header.search_style === 'outline' ? ' mz-search-outline' : '') + (header.bar_style === 'plain' ? ' mz-bar-plain' : '')
    + (header.density === 'compact' ? ' mz-density-compact' : '')
    + (header.row_align && ['start', 'center', 'end', 'between', 'around', 'evenly'].includes(header.row_align) ? ` mz-row-${header.row_align}` : '')
    + (header.row_gap === 'tight' || header.row_gap === 'wide' ? ` mz-gap-${header.row_gap}` : '')
    + (gap !== null ? ' mz-gap-custom' : '') + (order ? ' mz-reorder' : '') + dev('tablet', 'mz-t-') + dev('mobile', 'mz-m-')
    + (rich ? ' mz-header-rich' : '');
  const style = gap !== null ? ({ '--row-gap': `${gap}px` } as CSSProperties) : undefined;
  if (rich) return <header className={cls} style={style}><div className="mz-header-main">{logoEl}{brandEl}{search}{iconsEl}{localeEl}{menu}</div>{bar}</header>;
  return <header className={cls} style={style}>{logoEl}{brandEl}{localeEl}{menu}</header>;
}

/** The storefront footer (render.py _storefront_footer). */
export function StorefrontFooter({ footer, header, categories, lang, link = identity }: { footer?: FooterSpec; header?: ThemeChrome; categories?: ChromeLink[] | null; lang: string; link?: Linker }) {
  if (!footer) return null;
  const lines = (footer.lines ?? []).slice(0, 4).map(x => chromeLabel(x, lang, 120).slice(0, 120)).filter(Boolean);
  const groups = (footer.groups ?? []).slice(0, 4).map(g => ({ title: chromeLabel(g?.title_labels, lang, 80, String(g?.title ?? '')).trim().slice(0, 40), links: linkRows(g?.links, 6, lang, link) }))
    .filter(g => g.title && g.links.length);
  const wa = whatsappHref({ header, footer });
  const socials = (footer.socials ?? []).slice(0, 6).map(e => ({ icon: String(e?.icon ?? ''), href: safeUrl(e?.href, 'href'), label: String(e?.label ?? '').trim().slice(0, 40) }))
    .filter(e => e.href && e.label && e.icon in SOCIAL_ICON_PATHS && e.href !== wa);
  const title = (ar: string, en: string) => ui(lang, ar, en);
  const columns: { title: string; body: ReactNode[] }[] = [];
  if (groups.length) for (const g of groups) columns.push({ title: g.title, body: g.links.map((l, j) => <a key={j} href={l.href} onClick={stop}>{l.label}</a>) });
  else {
    const cats: ReactNode[] = linkRows(shopCategories(header, categories) as never, 6, lang, link).map((l, j) => <a key={j} href={l.href} onClick={stop}>{l.label}</a>);
    const target = header?.search_target;
    if (cats.length && typeof target === 'string' && target.startsWith('/') && safeUrl(target, 'href')) cats.push(<a key="all" href={link(target)} onClick={stop}>{title('كل المنتجات', 'All products')}</a>);
    columns.push({ title: title('الأقسام', 'Shop'), body: cats });
  }
  const seen = new Set<string>();
  const pageRows = linkRows([...((header as { links?: ChromeLink[] } | undefined)?.links ?? []), ...((header as { actions?: ChromeLink[] } | undefined)?.actions ?? []), ...(footer.links ?? [])] as never, 10, lang, link)
    .filter(l => (seen.has(l.href) ? false : (seen.add(l.href), true)));
  columns.push({ title: title('الصفحات', 'Pages'), body: pageRows.map((l, j) => <a key={j} href={l.href} onClick={stop}>{l.label}</a>) });
  const named = wa ? lines.findIndex((x, i) => i > 0 && namesWhatsapp(x, wa)) : -1;
  const contact: ReactNode[] = lines.slice(1).map((x, i) => i + 1 === named
    ? <a key={i} href={link(wa as string)} onClick={stop}><span dir="auto">{isolatePhones(x)}</span></a>
    : <span key={i} dir="auto">{isolatePhones(x)}</span>);
  if (wa && named < 0) contact.push(<a key="wa" href={link(wa)} onClick={stop}>{title('واتساب', 'WhatsApp')}</a>);
  columns.push({ title: title('تواصل معنا', 'Contact us'), body: contact });
  const shown = columns.filter(c => c.body.length);
  const brand = header ? chromeLabel(header.brand_labels, lang, 80, typeof header.brand === 'string' ? header.brand : '') : '';
  const about = brand || lines.length ? <div className="mz-footer-lines">{brand ? <b dir="auto">{brand.slice(0, 80)}</b> : null}{lines.length ? <span dir="auto">{isolatePhones(lines[0])}</span> : null}</div> : null;
  if (!about && !shown.length && !socials.length) return null;
  return <footer className="mz-site-footer mz-site-footer-dark"><div className="mz-footer-inner">
    {about}
    {shown.length ? <div className="mz-footer-groups">{shown.map((c, i) => <div className="mz-footer-group" key={i}><span className="mz-footer-group-title">{c.title}</span>{c.body}</div>)}</div> : null}
    {socials.length ? <div className="mz-footer-socials">{socials.map((s, i) => <a key={i} className="mz-footer-social" href={link(s.href as string)} aria-label={s.label} title={s.label} onClick={stop}><SocialIcon name={s.icon} /></a>)}</div> : null}
  </div></footer>;
}

// Tab icons (render.py _TAB_ICONS).
const TAB_ICONS: Record<string, ReactNode> = {
  home: <><path d="M3 10.5 12 3l9 7.5" /><path d="M5 9.5V21h5v-6h4v6h5V9.5" /></>,
  grid: <><rect x="3.5" y="3.5" width="7" height="7" rx="1.5" /><rect x="13.5" y="3.5" width="7" height="7" rx="1.5" /><rect x="3.5" y="13.5" width="7" height="7" rx="1.5" /><rect x="13.5" y="13.5" width="7" height="7" rx="1.5" /></>,
  track: <><rect x="5" y="4.5" width="14" height="16.5" rx="2" /><path d="M9 4.5V3h6v1.5" /><path d="m9 13 2 2 4-4" /></>,
  wrench: <path d="M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18v3h3l6.3-6.3a4 4 0 0 0 5.4-5.4l-2.8 2.8-2-2 2.8-2.8z" />,
  cart: <><circle cx="8" cy="21" r="1" /><circle cx="19" cy="21" r="1" /><path d="M2.05 2.05h2l2.66 12.42a2 2 0 0 0 2 1.58h9.78a2 2 0 0 0 1.95-1.57l1.65-7.43H5.12" /></>,
  user: <><path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2" /><circle cx="12" cy="7" r="4" /></>,
  whatsapp: <path d="M7.9 20A9 9 0 1 0 4 16.1L2 22Z" />,
  phone: <path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72 12.84 12.84 0 0 0 .7 2.81 2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45 12.84 12.84 0 0 0 2.81.7A2 2 0 0 1 22 16.92z" />,
  search: <><circle cx="11" cy="11" r="8" /><path d="m21 21-4.3-4.3" /></>,
};
export const TAB_ICON_NAMES = Object.keys(TAB_ICONS);
const linkPath = (href: string) => '/' + href.split('?')[0].split('#')[0].replace(/^\/+|\/+$/g, '');

/** The tab bar's rows: explicit ones, else derived from the header (render.py _derived_tabs). */
export function storefrontTabs(sf: StorefrontSettings, header?: ThemeChrome, footer?: FooterSpec): StorefrontTab[] {
  if (Array.isArray(sf.tabs) && sf.tabs.length) return sf.tabs;
  const tabs: StorefrontTab[] = [{ icon: 'home', href: '/', labels: { ar: 'الرئيسية', en: 'Home' } }];
  const rows = [...(header?.links ?? []), ...(header?.bar_links ?? []), ...(header?.actions ?? [])].filter(r => r && typeof r === 'object');
  const first = (match: (path: string) => boolean) => rows.find(r => typeof r.href === 'string' && match(linkPath(r.href)));
  const shop = first(p => p === '/shop' || p.startsWith('/category'));
  if (shop) tabs.push({ icon: 'grid', href: shop.href, label: shop.label || '', labels: shop.labels });
  const services = first(p => p === '/services');
  if (services) tabs.push({ icon: 'wrench', href: services.href, label: services.label || '', labels: services.labels });
  if (followsDevices({ header, footer })) tabs.push({ icon: 'track', href: '/track', labels: TRACK_LABEL });
  for (const icon of ['cart', 'user']) {
    const entry = (header?.icons ?? []).find(r => r && r.icon === icon);
    if (entry) tabs.push({ icon, href: entry.href, label: entry.label || '', labels: entry.labels });
  }
  return tabs.length <= 5 ? tabs : tabs.filter(t => t.icon !== 'wrench');
}

/** The tabs that draw: icon known, a safe link and a label (render.py _tab_bar). */
export function tabRows(sf: StorefrontSettings, header: ThemeChrome | undefined, lang: string, footer?: FooterSpec) {
  const out: { icon: string; href: string; label: string }[] = [];
  for (const tab of storefrontTabs(sf, header, footer).slice(0, 5)) {
    if (!tab || !(tab.icon in TAB_ICONS)) continue;
    const href = safeUrl(tab.href, 'href');
    const label = chromeLabel(tab.labels, lang, 80, String(tab.label ?? '')).trim().slice(0, 40);
    if (href && label) out.push({ icon: tab.icon, href, label });
  }
  return out;
}

export function StorefrontTabBar({ sf, header, footer, lang, link = identity, pagePath, isHome, cartCount }: {
  sf: StorefrontSettings; header?: ThemeChrome; footer?: FooterSpec; lang: string; link?: Linker; pagePath?: string | null; isHome?: boolean; cartCount?: number | null;
}) {
  const current = pagePath && pagePath.replace(/^\/+|\/+$/g, '') ? linkPath(pagePath) : null;
  const rows = tabRows(sf, header, lang, footer);
  if (rows.length < 3) return null;
  return <nav className="mz-tabbar" aria-label={ui(lang, 'التنقل السريع', 'Quick navigation')}>{rows.map((tab, i) => {
    const path = tab.href.startsWith('/') ? linkPath(tab.href) : null;
    const here = path !== null && ((path === '/' && !!isHome) || (path !== '/' && path === current));
    return <a key={i} href={link(tab.href)} aria-current={here ? 'page' : undefined} onClick={stop}>
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{TAB_ICONS[tab.icon]}</svg>
      {tab.icon === 'cart' && typeof cartCount === 'number' && cartCount > 0 ? <span className="mz-tabbar-count">{cartCount < 100 ? cartCount : '99+'}</span> : null}
      <span>{tab.label}</span>
    </a>;
  })}</nav>;
}

export function TrustStrip({ sf, lang }: { sf: StorefrontSettings; lang: string }) {
  const items = (sf.trust ?? []).slice(0, 4).map(row => ({
    icon: row && row.icon in ICON_MARKUP ? row.icon : 'Check',
    title: chromeLabel(row?.title_labels, lang, 80, String(row?.title ?? '')).trim().slice(0, 40),
    text: chromeLabel(row?.text_labels, lang, 120, String(row?.text ?? '')).trim().slice(0, 80),
  })).filter(r => r.title);
  if (!items.length) return null;
  return <section className="mz-trust" aria-label={ui(lang, 'اللي بنلتزم بيه', 'What we promise')}><ul>{items.map((r, i) => (
    <li key={i}><IconGlyph name={r.icon} /><p><b dir="auto">{r.title}</b>{r.text ? <span dir="auto">{r.text}</span> : null}</p></li>
  ))}</ul></section>;
}

const BAND_SURFACES = ['dark', 'primary', 'card'];
/** render.py _page_band_html. */
export function PageBand({ s, c, lang, ctx }: { s: Record<string, unknown>; c: Record<string, unknown>; lang: string; ctx: PageContext }) {
  const own = typeof c.title === 'string' ? c.title.trim() : '';
  const title = own || String(ctx.title ?? '').trim();
  if (!title) return null;
  const surface = BAND_SURFACES.includes(String(s.surface)) ? String(s.surface) : 'dark';
  const classes = ['mz-band', `mz-band-${surface}`];
  if (s.size === 'compact') classes.push('mz-band-compact');
  const image = safeUrl(c.image, 'url');
  if (image) classes.push('mz-band-has-photo');
  const crumbs = s.crumbs !== false && ctx.homeHref && !ctx.isHome
    ? <nav aria-label={ui(lang, 'مسار الصفحة', 'Breadcrumb')}><ol className="mz-crumbs"><li><a href={ctx.homeHref} onClick={stop}>{ui(lang, 'الرئيسية', 'Home')}</a></li><li><span aria-current="page" dir="auto">{title}</span></li></ol></nav>
    : null;
  const lead = typeof c.lead === 'string' ? c.lead.trim() : '';
  const alt = typeof c.image_alt === 'string' ? c.image_alt.trim().slice(0, 120) : '';
  return <section className={classes.join(' ')}>
    {image ? <figure className="mz-band-photo"><img src={image} alt={alt} decoding="async" /></figure> : null}
    <div className="mz-band-inner">{crumbs}<h1 dir="auto">{title}</h1>{lead ? <p className="mz-band-lead" dir="auto">{lead}</p> : null}</div>
  </section>;
}

/** render.py _empty_state_html. */
export function EmptyState({ s, c, lang, ctx, link = identity, linkLang, inLang }: { s: Record<string, unknown>; c: Record<string, unknown>; lang: string; ctx: PageContext; link?: Linker; linkLang?: string | null;
  /** Copy written only in Arabic, shown on the English page (render.py _in_language): marked as Arabic. */
  inLang?: 'ar' }) {
  const title = typeof c.title === 'string' ? c.title.trim() : '';
  const text = typeof c.text === 'string' ? c.text.trim() : '';
  const icon = typeof s.icon === 'string' && s.icon in ICON_MARKUP ? s.icon : 'Package';
  const Tag = ctx.notice ? 'h1' : 'h2';
  const label = ctx.search?.placeholder || ui(lang, 'ابحث في الموقع', 'Search the site');
  const links = (['primary', 'secondary'] as const).map(key => {
    const l = c[`${key}_label`], href = safeUrl(c[`${key}_href`], 'href');
    return typeof l === 'string' && l.trim() && href ? <a key={key} className={`mz-empty-${key}`} href={link(href)} onClick={stop}>{l.trim()}</a> : null;
  }).filter(Boolean);
  return <div lang={inLang} dir={inLang ? 'rtl' : undefined} className="mz-empty">
    <span className="mz-empty-icon"><IconGlyph name={icon} /></span>
    <Tag dir="auto">{title}</Tag>
    {text ? <p dir="auto">{text}</p> : null}
    {s.search === true && ctx.search ? <form className="mz-empty-search" role="search" action={ctx.search.action} method="get" onSubmit={e => e.preventDefault()}>
      <input type="search" name="q" placeholder={label} aria-label={label} />
      {linkLang ? <input type="hidden" name="lang" value={linkLang} /> : null}
      <button type="submit" aria-label={label}><HeaderIcon name="search" /></button>
    </form> : null}
    {links.length ? <div className="mz-empty-actions">{links}</div> : null}
  </div>;
}

export function storefrontStyle(theme?: { colors?: { light?: Record<string, unknown> }; shape?: { radius?: unknown } }): CSSProperties {
  return deriveTokens(theme?.colors?.light, theme?.shape?.radius) as CSSProperties;
}

/** render.py uses_storefront_blocks: a tree with a band, an empty state or a shop block gets the tokens. */
const STOREFRONT_BLOCK_TYPES = ['page_band', 'empty_state', 'product_listing', 'product_detail', 'product_rail', 'category_tiles', 'shop_hero'];
export function usesStorefrontBlocks(node: PageNode | undefined): boolean {
  if (!node) return false;
  if (STOREFRONT_BLOCK_TYPES.includes(String(node.type))) return true;
  return (node.children ?? []).some(usesStorefrontBlocks);
}

type ThemeLike = { header?: ThemeChrome; footer?: FooterSpec; storefront?: unknown; colors?: { light?: Record<string, unknown> }; shape?: { radius?: unknown } };
type PageInfo = { title?: string; path?: string | null; isHome?: boolean; languages?: string[];
  /** The shop's categories (GET /site/data/shop-categories), for the bar and the footer. */
  categories?: ChromeLink[] | null };
const PageCtx = createContext<PageContext>({});
const LOCALE_LABELS: Record<string, string> = { ar: 'العربية', en: 'English' };

/** The page context the canvas gives its blocks: render.py's preview rules (no link base, so
 * the crumbs point at the site root) and the header's search. */
export function canvasPageContext(theme: ThemeLike | undefined, lang: string, page?: PageInfo): PageContext {
  const header = theme?.header;
  const target = header?.search_target;
  const search = header?.search_enabled === true && typeof target === 'string' && target.startsWith('/') && safeUrl(target, 'href')
    ? { action: target, placeholder: chromeLabel(header.search_placeholder_labels, lang, 80, String(header.search_placeholder ?? '')).slice(0, 80) } : null;
  return { title: page?.title ?? '', isHome: !!page?.isHome, notice: false, homeHref: '/', search };
}

export function StorefrontPage({ lang, theme, page, children }: { lang: string; theme?: ThemeLike; page?: PageInfo; children: ReactNode }) {
  return <PageCtx.Provider value={canvasPageContext(theme, lang, page)}>{children}</PageCtx.Provider>;
}
export function PageBandNode({ s, c, lang }: { s: Record<string, unknown>; c: Record<string, unknown>; lang: string }) {
  return <PageBand s={s} c={c} lang={lang} ctx={useContext(PageCtx)} />;
}
export function EmptyStateNode({ s, c, lang, inLang }: { s: Record<string, unknown>; c: Record<string, unknown>; lang: string; inLang?: 'ar' }) {
  return <EmptyState s={s} c={c} lang={inLang ?? lang} ctx={useContext(PageCtx)} inLang={inLang} />;
}

/** render.py _COPY_BLOCKS for the empty state: its title in the page's language, else on the English
 * page the Arabic copy marked as Arabic, else nothing. */
export function emptyStateCopy(node: PageNode, lang: string): { c: Record<string, unknown>; inLang?: 'ar' } | null {
  const content = (node.content ?? {}) as Record<string, Record<string, unknown>>;
  const own = content[lang] ?? {};
  if (typeof own.title === 'string' && own.title.trim()) return { c: own };
  const ar = content.ar ?? {};
  if (lang.split('-')[0] === 'en' && typeof ar.title === 'string' && ar.title.trim()) return { c: ar, inLang: 'ar' };
  return null;
}

/** A storefront site in the canvas: render.py render_document's storefront body. */
export function StorefrontSite({ lang, theme, page, baseStyle, body }: { lang: string; theme: ThemeLike; page?: PageInfo; baseStyle: CSSProperties; body: ReactNode }) {
  const sf = storefrontOf(theme)!;
  const ctx = canvasPageContext(theme, lang, page);
  const locale = (page?.languages ?? []).filter(code => code !== lang && code in LOCALE_LABELS).map(code => ({ code, label: LOCALE_LABELS[code], href: '#' }));
  const tabs = <StorefrontTabBar sf={sf} header={theme.header} footer={theme.footer as FooterSpec | undefined} lang={lang} pagePath={page?.path} isHome={page?.isHome} />;
  const hasTabs = tabRows(sf, theme.header, lang, theme.footer as FooterSpec | undefined).length >= 3;
  return <div className={hasTabs ? 'mz-site mz-sf mz-has-tabbar' : 'mz-site mz-sf'} dir={AR(lang) ? 'rtl' : 'ltr'} style={{ ...baseStyle, ...storefrontStyle(theme) }}>
    <a className="mz-skip" href="#mz-main" onClick={stop}>{ui(lang, 'روح للمحتوى', 'Skip to content')}</a>
    <StorefrontHeader header={theme.header} footer={theme.footer} categories={page?.categories} lang={lang} homeHref="/" locale={locale} pagePath={page?.path} />
    <PageCtx.Provider value={ctx}><main id="mz-main">{body}</main></PageCtx.Provider>
    <TrustStrip sf={sf} lang={lang} />
    <StorefrontFooter footer={theme.footer} header={theme.header} categories={page?.categories} lang={lang} />
    {tabs}
  </div>;
}
