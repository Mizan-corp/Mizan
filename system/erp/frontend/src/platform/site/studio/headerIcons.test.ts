// @vitest-environment jsdom
// Header icons: the label may be per language with the plain string as the fallback, and
// the badge is a closed boolean shape the validator accepts and the preview can draw.
import { describe, expect, it } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { createElement } from 'react';
import { ThemeHeader, type ThemeChrome } from './treerender';
import { chromeProblems } from './sharedChrome';
import type { SiteSettingsValue } from './sitePages';

type Icons = ThemeChrome['icons'];

const head = (icons: Icons, lang: string) =>
  renderToStaticMarkup(createElement(ThemeHeader, { header: { brand: 'Wirya', links: [], actions: [], icons }, lang }));
const settings = (icons: unknown): SiteSettingsValue =>
  ({ header: { brand: 'Wirya', links: [], actions: [], icons } }) as never;

describe('header icon labels', () => {
  it('renders the per-language label on each page language', () => {
    const icons: Icons = [{ icon: 'cart', label: 'Cart', labels: { ar: 'السلة', en: 'Cart' }, href: '/cart' }];
    expect(head(icons, 'ar')).toContain('aria-label="السلة"');
    expect(head(icons, 'en')).toContain('aria-label="Cart"');
  });

  it('keeps the plain label as the fallback for both languages', () => {
    const icons: Icons = [{ icon: 'cart', label: 'Cart', href: '/cart' }];
    expect(head(icons, 'ar')).toContain('aria-label="Cart"');
    expect(head(icons, 'en')).toContain('aria-label="Cart"');
  });
});

describe('header icon badge', () => {
  it('draws a count element for a flagged icon in the preview', () => {
    expect(head([{ icon: 'cart', label: 'Cart', href: '/cart', badge: true }], 'ar')).toContain('mz-header-icon-count');
  });

  it('draws nothing for an icon without the flag', () => {
    expect(head([{ icon: 'cart', label: 'Cart', href: '/cart' }], 'ar')).not.toContain('mz-header-icon-count');
  });

  it('accepts the per-language label and the badge flag without complaints', () => {
    expect(chromeProblems(settings([{ icon: 'cart', label: 'Cart', labels: { ar: 'السلة' }, badge: true, href: '/cart' }]))).toEqual([]);
  });

  it('refuses a count typed into the settings', () => {
    expect(chromeProblems(settings([{ icon: 'cart', label: 'Cart', href: '/cart', count: 3 }])).length).toBeGreaterThan(0);
  });

  it('refuses a per-language label with outer spaces', () => {
    expect(chromeProblems(settings([{ icon: 'cart', label: 'Cart', labels: { ar: ' سلة' }, href: '/cart' }])).length).toBeGreaterThan(0);
  });
});
