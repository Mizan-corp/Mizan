// @vitest-environment jsdom
// ADR-020 D8: the canvas draws the storefront chrome and blocks with the markup render.py publishes.
// tests/fixtures/storefront_chrome/parity.json (written by the backend's storefront_parity_cases.py,
// kept current by test_storefront_chrome.py) holds the inputs and render.py's HTML; every case is
// rendered here and compared node for node, attributes in any order.
import { describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { createElement as h } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { EmptyState, emptyStateCopy, PageBand, StorefrontFooter, StorefrontHeader, StorefrontTabBar, TrustStrip, type PageContext } from './storefrontChrome';
import { deriveTokens } from './storefrontTokens';
import TreePreview from './treerender';

const FIXTURE = join(__dirname, '../../../../../../core/backend/tests/fixtures/storefront_chrome/parity.json');
const data = JSON.parse(readFileSync(FIXTURE, 'utf8'));

// render.py _site_link with link_base "/site/s" and the page's non-default language.
const linker = (linkLang: string | null) => (href: string) => {
  if (!href.startsWith('/') || href.startsWith('//')) return href;
  const out = '/site/s' + href;
  if (!linkLang) return out;
  const [path, hash = ''] = out.split('#');
  const [, query = ''] = path.split('?');
  if (query.split('&').some(p => p.split('=')[0] === 'lang')) return out;
  return path + (path.includes('?') ? (query ? '&' : '') : '?') + 'lang=' + linkLang + (out.includes('#') ? '#' + hash : '');
};

function nodes(html: string): Node {
  const t = document.createElement('template');
  t.innerHTML = html;
  t.content.normalize();
  return t.content;
}
function same(python: string, react: string) {
  // React's server renderer adds a <link rel="preload"> for images; the client never draws it.
  const a = nodes(python), b = nodes(react.replace(/<link rel="preload"[^>]*>/g, ''));
  if (!a.isEqualNode(b)) {
    // Say where they part, not just that they do.
    expect((b as DocumentFragment).firstElementChild?.outerHTML ?? '').toBe((a as DocumentFragment).firstElementChild?.outerHTML ?? '');
  }
  expect(a.isEqualNode(b)).toBe(true);
}

type Case = {
  name: string; lang: string; page_path: string; is_home: boolean; cart_count: number | null; categories: any[] | null;
  theme: any; locale: { switches: [string, string, string][] }; page_ctx: any; tokens: Record<string, string>;
  header: string; footer: string; tabbar: string; trust: string; blocks: Record<string, string>;
};

describe('storefront chrome markup matches render.py', () => {
  for (const c of data.cases as Case[]) {
    const linkLang = c.lang === 'ar' ? null : c.lang;
    const link = linker(linkLang);
    const ctx: PageContext = { title: c.page_ctx.title, isHome: c.page_ctx.is_home, notice: c.page_ctx.notice,
      homeHref: c.page_ctx.home_href, search: c.page_ctx.search };
    it(`${c.name}: tokens`, () => {
      expect(deriveTokens(c.theme.colors.light, c.theme.shape?.radius)).toEqual(c.tokens);
    });
    it(`${c.name}: header`, () => {
      same(c.header, renderToStaticMarkup(h(StorefrontHeader, {
        header: c.theme.header, footer: c.theme.footer, categories: c.categories, lang: c.lang, link, homeHref: c.page_ctx.home_href, linkLang,
        locale: c.locale.switches.map(([code, label, href]) => ({ code, label, href })), pagePath: c.page_path, cartCount: c.cart_count })));
    });
    it(`${c.name}: footer, trust strip and tab bar`, () => {
      same(c.footer, renderToStaticMarkup(h(StorefrontFooter, { footer: c.theme.footer, header: c.theme.header, categories: c.categories, lang: c.lang, link })));
      same(c.trust, renderToStaticMarkup(h(TrustStrip, { sf: c.theme.storefront, lang: c.lang })));
      same(c.tabbar, renderToStaticMarkup(h(StorefrontTabBar, { sf: c.theme.storefront, header: c.theme.header, footer: c.theme.footer, lang: c.lang,
        link, pagePath: c.page_path, isHome: c.is_home, cartCount: c.cart_count })));
    });
    it(`${c.name}: page_band and empty_state`, () => {
      for (const block of data.blocks) {
        const s = block.settings?.desktop ?? {}, content = block.content?.[c.lang] ?? {};
        const copy = emptyStateCopy(block, c.lang);
        const react = block.type === 'page_band'
          ? renderToStaticMarkup(h(PageBand, { s, c: content, lang: c.lang, ctx }))
          : (copy ? renderToStaticMarkup(h(EmptyState, { s, c: copy.c, lang: copy.inLang ?? c.lang, ctx, link, linkLang, inLang: copy.inLang })) : '');
        same(c.blocks[block.id], react);
      }
    });
  }
});

describe('the canvas draws a storefront site', () => {
  const c = (data.cases as Case[])[0];
  const tree = { id: 'n_root0000', type: 'section', settings: {}, content: {}, children: [
    { id: 'n_cols0000', type: 'columns', settings: { desktop: { columns: 1 } }, content: {}, children: [
      { id: 'n_col00000', type: 'column', settings: {}, content: {}, children: [data.blocks[0]] }] }] };
  it('wraps the page in the storefront shell with tokens, the tab bar and the band', () => {
    const html = renderToStaticMarkup(h(TreePreview, { tree: tree as any, lang: 'ar', device: 'mobile', theme: c.theme,
      page: { title: 'المتجر', path: 'shop', isHome: false, languages: ['ar', 'en'] } }));
    expect(html).toContain('class="mz-site mz-sf mz-has-tabbar"');
    expect(html).toContain('--sf-primary:#00A8E8');
    expect(html).toContain('<h1 dir="auto">المتجر</h1>');
    expect(html).toContain('class="mz-tabbar"');
    expect(html).toContain('<span class="mz-locale-short" aria-hidden="true">EN</span>');
  });
  it('a site without the opt-in keeps the classic shell but still styles the new blocks', () => {
    const theme = { ...c.theme, storefront: undefined };
    const html = renderToStaticMarkup(h(TreePreview, { tree: tree as any, lang: 'ar', device: 'desktop', theme, page: { title: 'المتجر' } }));
    expect(html).not.toContain('mz-sf');
    expect(html).toContain('--sf-primary:#00A8E8');
    expect(html).toContain('class="mz-band mz-band-dark"');
  });
});
