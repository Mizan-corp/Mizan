// The wizard's live peek: the top of the owner's home page drawn by the Studio's own renderer
// (TreePreview), with the colours, logo and name being chosen and a few of the shop's real
// products (ADR-017 D1: names, prices and pictures from inventory/choices). It is a sketch of
// the page the kit builds; the real draft is shown once it is built.
import type { PageNode } from '../studio/pagetree';
import type { ThemeSpec } from '../studio/treerender';
import type { ChoiceProduct, Lang } from './simpleApi';
import { langList, namesFor, paletteColors, readableOn, type Answers } from './wizardModel';

const L = (ar: string, en: string) => ({ ar, en });

export function peekTheme(a: Answers): ThemeSpec {
  const c = paletteColors(a.palette, a.logoColors, a.siteColors);
  const logoUrl = a.logo === 'keep' ? a.currentLogo : a.logo === 'upload' ? a.logoUrl : '';
  const langs = langList(a.languages);
  const names = namesFor(a);
  const brand = (names[langs[0]] ?? '').slice(0, 80);
  const links = [
    { label: 'الرئيسية', href: '/', labels: L('الرئيسية', 'Home') },
    ...(a.sells.products ? [{ label: 'المتجر', href: '/shop', labels: L('المتجر', 'Shop') }] : []),
    ...(a.sells.services ? [{ label: 'الخدمات', href: '/services', labels: L('الخدمات', 'Services') }] : []),
    { label: 'تواصل معنا', href: '/contact', labels: L('تواصل معنا', 'Contact') },
  ];
  return {
    colors: { light: { background: c.background, foreground: c.foreground, card: c.card, primary: c.primary, 'primary-foreground': readableOn(c.primary), dark: c.dark, 'dark-foreground': readableOn(c.dark) } },
    typography: { family: langs.includes('ar') ? 'plex-arabic' : 'sans-serif', ...(a.logo === 'name' ? { display: a.logoStyle } : {}) },
    header: {
      brand,
      ...(logoUrl ? { logo: logoUrl, logo_alt: brand } : {}),
      links,
      // No badge: a sketch has no cart, and a made-up count reads as real.
      icons: [{ icon: 'cart', label: 'السلة', labels: L('السلة', 'Cart'), badge: false, href: '/cart' }],
      layout: 'inline',
    },
  };
}

function money(price: string | null, lang: Lang): string {
  const n = Number(price);
  if (price === null || !Number.isFinite(n)) return '';
  const v = n.toLocaleString('en-US', { maximumFractionDigits: 2 });
  return lang === 'ar' ? `${v} ج.م` : `EGP ${v}`;
}

export function peekTree(a: Answers, products: ChoiceProduct[], lang: Lang): PageNode {
  const names = namesFor(a);
  const name = names[lang] ?? names.ar ?? names.en ?? '';
  const text = (id: string, html: string, settings: PageNode['settings'] = {}): PageNode => ({ id, type: 'text', settings, content: { [lang]: { html } } });
  const esc = (s: string) => s.replace(/[&<>"]/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[ch]!));
  const banner: PageNode = {
    id: 'n_peekbanner01', type: 'columns', content: {},
    settings: { desktop: { columns: 1, gap: 'm', bleed: true, background: 'primary' }, mobile: { stack: true } },
    children: [{
      id: 'n_peekbannerc1', type: 'column', content: {}, settings: { desktop: { padding: 'm', align: 'start' } },
      children: [
        { id: 'n_peektitle001', type: 'heading', content: { [lang]: { text: name } }, settings: { desktop: { level: 1, size: 'l' } } },
        text('n_peekline0001', `<p>${esc(lang === 'ar' ? 'اطلب من الموقع، والدفع عند الاستلام.' : 'Order online and pay on delivery.')}</p>`),
        { id: 'n_peekbutton01', type: 'button', content: { [lang]: { label: lang === 'ar' ? 'تسوّق دلوقتي' : 'Shop now', href: a.sells.products ? '/shop' : '/contact' } }, settings: { desktop: { style: 'soft' } } },
      ],
    }],
  };
  const shown = a.sells.products ? products.slice(0, 2) : [];
  const cards: PageNode[] = shown.length ? [
    { id: 'n_peekhead0001', type: 'heading', content: { [lang]: { text: lang === 'ar' ? 'من منتجاتنا' : 'From our shop' } }, settings: { desktop: { level: 2, size: 's' } } },
    {
      id: 'n_peekcards001', type: 'columns', content: {}, settings: { desktop: { columns: shown.length, gap: 's' }, mobile: { stack: false } },
      children: shown.map((p, i) => ({
        id: `n_peekcard${String(i).padStart(4, '0')}`, type: 'column', content: {}, settings: { desktop: { padding: 's', background: 'card', rounded: true } },
        children: [
          ...(a.products.showImages && p.image_url ? [{ id: `n_peekimg${String(i).padStart(5, '0')}`, type: 'image', content: { [lang]: { src: p.image_url, alt: p.name } }, settings: { desktop: { frame: 'square', rounded: true } } } as PageNode] : []),
          { id: `n_peekname${String(i).padStart(4, '0')}`, type: 'heading', content: { [lang]: { text: (lang === 'en' && p.name_en) || p.name } }, settings: { desktop: { level: 3, size: 's' } } },
          ...(a.products.showPrices && money(p.price, lang) ? [text(`n_peekprice${String(i).padStart(3, '0')}`, `<p>${esc(money(p.price, lang))}</p>`)] : []),
        ],
      })),
    },
  ] : [];
  const shelf: PageNode[] = cards.length ? [{
    id: 'n_peekshelf001', type: 'columns', content: {}, settings: { desktop: { columns: 1 } },
    children: [{ id: 'n_peekshelfc1', type: 'column', content: {}, settings: { desktop: { padding: 's' } }, children: cards }],
  }] : [];
  return { id: 'n_peekroot0001', type: 'section', content: {}, settings: { desktop: { padding: 'none' } }, children: [banner, ...shelf] };
}
