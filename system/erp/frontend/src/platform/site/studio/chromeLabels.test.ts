// @vitest-environment jsdom
// Per-language site chrome: nav links, the category bar CTA, the search placeholder and the
// footer labels render in the page's language, a plain label stays the fallback, and the
// shared-settings validator round-trips the value instead of stripping it.
import { describe, expect, it } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { createElement } from 'react';
import { ThemeHeader, ThemeFooter, chromeLabel, linkLabel, type ThemeChrome } from './treerender';
import { chromeProblems, labelProblem } from './sharedChrome';
import type { SiteSettingsValue } from './sitePages';

const header: ThemeChrome = {
  brand: 'Wirya',
  actions: [],
  links: [
    { label: 'About', labels: { ar: 'من نحن', en: 'About' }, href: '/about' },
    { label: 'Contact', href: '/contact' },
  ],
  search_enabled: true,
  search_target: '/search',
  search_placeholder: 'Search products',
  search_placeholder_labels: { ar: 'دوّر على منتج', en: 'Search products' },
  bar_links: [{ label: 'All products', labels: { ar: 'كل المنتجات' }, href: '/products' }],
  bar_cta_label: 'Book a repair',
  bar_cta_labels: { ar: 'احجز صيانة', en: 'Book a repair' },
  bar_cta_href: '/contact',
};

const footer = {
  surface: 'dark' as const,
  links: [],
  lines: [{ ar: 'وريا السويس', en: 'Wirya Suez' }],
  groups: [{ title: 'Shop', title_labels: { ar: 'المتجر' }, links: [{ label: 'All products', labels: { ar: 'كل المنتجات' }, href: '/products' }] }],
};

const head = (lang: string) => renderToStaticMarkup(createElement(ThemeHeader, { header, lang }));
const foot = (lang: string) => renderToStaticMarkup(createElement(ThemeFooter, { footer: footer as never, lang }));

describe('per-language chrome labels in the editor preview', () => {
  it('renders the Arabic labels on the Arabic page', () => {
    const html = head('ar') + foot('ar');
    for (const text of ['من نحن', 'كل المنتجات', 'احجز صيانة', 'دوّر على منتج', 'المتجر', 'وريا السويس']) {
      expect(html).toContain(text);
    }
    expect(head('ar')).not.toContain('>About<');
  });

  it('renders the English labels on the English page', () => {
    const html = head('en') + foot('en');
    for (const text of ['About', 'Book a repair', 'Search products', 'Shop', 'Wirya Suez']) {
      expect(html).toContain(text);
    }
    expect(html).not.toContain('من نحن');
    expect(html).not.toContain('المتجر');
  });

  it('gives the plain label the English page when only an Arabic label was added', () => {
    // The order is active language, then the plain label, then the other language. A site
    // whose plain labels are English keeps English pages English after Arabic is typed in.
    const html = head('en') + foot('en');
    expect(html).toContain('All products');
    expect(html).not.toContain('كل المنتجات');
  });

  it('falls back to the plain label, then to the other language, then drops the row', () => {
    expect(head('ar')).toContain('Contact');
    const only = { links: [{ label: '', labels: { en: 'Only English' }, href: '/a' }] } as ThemeChrome;
    expect(renderToStaticMarkup(createElement(ThemeHeader, { header: only, lang: 'ar' }))).toContain('Only English');
    const none = { links: [{ label: '', href: '/gone' }] } as ThemeChrome;
    expect(renderToStaticMarkup(createElement(ThemeHeader, { header: none, lang: 'ar' }))).not.toContain('/gone');
  });

  it('resolves a label the same way the renderer does', () => {
    expect(chromeLabel({ ar: 'عربي', en: 'English' }, 'ar')).toBe('عربي');
    expect(chromeLabel({ en: 'English' }, 'ar')).toBe('English');
    expect(chromeLabel({ ar: 'عربي' }, 'en', 40, 'Plain')).toBe('Plain');
    expect(chromeLabel({ ar: 'عربي' }, 'ar', 40, 'Plain')).toBe('عربي');
    expect(chromeLabel('plain', 'en')).toBe('plain');
    expect(chromeLabel(undefined, 'en')).toBe('');
    expect(linkLabel({ label: 'plain', labels: { ar: 'عربي' } }, 'ar')).toBe('عربي');
    expect(linkLabel({ label: 'Shop', labels: { ar: 'المتجر' } }, 'en')).toBe('Shop');
    expect(linkLabel({ label: '', labels: { ar: 'المتجر' } }, 'en')).toBe('المتجر');
  });
});

describe('shared settings keep the per-language labels', () => {
  const value = { header, footer } as unknown as SiteSettingsValue;

  it('accepts the labels without refusing the save', () => {
    expect(chromeProblems(value)).toEqual([]);
  });

  it('still accepts a theme that never set one', () => {
    const plain = { header: { brand: 'Wirya', links: [{ label: 'About', href: '/about' }], actions: [] }, footer: { lines: ['Wirya Suez'], links: [] } } as unknown as SiteSettingsValue;
    expect(chromeProblems(plain)).toEqual([]);
  });

  it('refuses a label object that carries an unsupported language or an empty value', () => {
    expect(labelProblem({ fr: 'x' })).not.toBeNull();
    expect(labelProblem({ ar: '   ' })).not.toBeNull();
    expect(labelProblem({ ar: 5 })).not.toBeNull();
    expect(labelProblem({ ar: 'من نحن' })).toBeNull();
    const bad = { header: { links: [{ label: 'About', labels: { fr: 'x' }, href: '/about' }] } } as unknown as SiteSettingsValue;
    expect(chromeProblems(bad).length).toBeGreaterThan(0);
  });
});
