// @vitest-environment jsdom
import { describe, expect, it } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { createElement } from 'react';
import TreePreview, { accentHtml, sanitizeHtml, themeStyle } from './treerender';
import { toPageTree, previewPayload } from './pagetree';
import { initialProject } from './model';

const project = structuredClone(initialProject);
const tree = toPageTree(project);

function render(device: 'desktop' | 'tablet' | 'mobile', lang = project.language) {
  return renderToStaticMarkup(
    createElement(TreePreview, { tree, lang, device, theme: previewPayload(project, 'page-1').theme as never }),
  );
}

describe('TreePreview over toPageTree output', () => {
  it('wraps the page in one mz-section and every project section in a columns row', () => {
    // Registry shape: the root section may only contain columns/canvas rows, so each
    // project section maps to one mz-columns row under the single mz-section page wrapper.
    const html = render('desktop');
    expect(html.match(/class="mz-section[ "]/g)!.length).toBe(1);
    expect(html.match(/mz-columns mz-columns-\d/g)!.length).toBe(project.sections.length);
  });
  it('keeps the two-column hero with the media column', () => {
    const p = structuredClone(initialProject);
    p.sections[0].image = 'https://images.northline.example/hero-1.jpg';
    p.sections[1].image = 'https://images.northline.example/story-1.jpg';
    const t = toPageTree(p);
    const html = renderToStaticMarkup(createElement(TreePreview, { tree: t, lang: p.language, device: 'desktop', theme: previewPayload(p, 'page-1').theme as never }));
    expect(html).toContain('mz-columns mz-columns-2');
    expect(html.match(/mz-image/g)!.length).toBe(2); // one art image per section
  });
  it('renders eyebrow and editorial-note variants', () => {
    const html = render('desktop');
    expect(html).toContain('mz-text-eyebrow');
    expect(html).toContain('mz-text-note');
    expect(html).toContain('01 / INTENTIONAL BY DESIGN');
  });
  it('renders theme header and footer chrome', () => {
    const html = render('desktop');
    expect(html).toContain('mz-site-header');
    expect(html).toContain('mz-site-brand');
    expect(html).toContain('Collections');
    expect(html).toContain('Bag (0)');
    expect(html).toContain('mz-site-footer');
    expect(html).toContain('Made to make it yours.');
  });
  it('applies theme typography and radius, refusing unknown families', () => {
    const project = { ...initialProject, font: 'serif' as const, radius: 4 };
    const theme = previewPayload(project, 'page-1').theme as never;
    const style = themeStyle(theme);
    expect(style['--radius' as keyof typeof style]).toBe('4px');
    expect(String((style as Record<string, string>).fontFamily)).toContain('Georgia');
    const bad = themeStyle({ typography: { family: 'evil' }, shape: { radius: 999 } } as never);
    expect((bad as Record<string, string>).fontFamily).toBeUndefined();
    expect((bad as Record<string, string>)['--radius']).toBeUndefined();
  });
  it('exposes the optional heading family as a preview variable', () => {
    const style = themeStyle({ typography: { family: 'plex-arabic', display: 'cairo' } } as never) as Record<string, string>;
    expect(style.fontFamily).toContain('IBM Plex Sans Arabic');
    expect(style['--mz-font-display']).toContain('Cairo');
    const textOnly = themeStyle({ typography: { family: 'plex-arabic' } } as never) as Record<string, string>;
    expect(textOnly['--mz-font-display']).toBeUndefined();
    const bad = themeStyle({ typography: { family: 'sans-serif', display: 'evil' } } as never) as Record<string, string>;
    expect(bad['--mz-font-display']).toBeUndefined();
  });
  it('applies theme color tokens as css variables', () => {
    const html = render('desktop');
    expect(html).toContain('--background:');
  });
  it('passes dark surface tokens through and emits the dark role class', () => {
    const style = themeStyle({ colors: { light: { dark: '#101820', 'dark-foreground': '#F3EEE4', bogus: '#101820' } } } as never);
    const vars = style as Record<string, string>;
    expect(vars['--dark']).toBe('#101820');
    expect(vars['--dark-foreground']).toBe('#F3EEE4');
    expect(vars['--bogus']).toBeUndefined();
    const tree = { type: 'section', id: 's1', settings: { desktop: { background: 'dark' } },
      children: [{ type: 'text', id: 't1', content: { en: { html: '<p>hi</p>' } }, settings: {} }] } as never;
    const html = renderToStaticMarkup(createElement(TreePreview, { tree, lang: 'en', device: 'desktop' }));
    expect(html).toContain('mz-background-dark');
  });
  it('renders the check_list text variant with its class', () => {
    const tree = { type: 'section', id: 's1', settings: {},
      children: [{ type: 'text', id: 't1', content: { en: { html: '<ul><li>Diagnosis first</li></ul>' } },
        settings: { desktop: { variant: 'check_list' } } }] } as never;
    const html = renderToStaticMarkup(createElement(TreePreview, { tree, lang: 'en', device: 'desktop' }));
    expect(html).toContain('mz-text-check_list');
    expect(html).toContain('<li>Diagnosis first</li>');
  });
  it('renders a column background image with an optional scrim, mirroring render.py', () => {
    const tree = { type: 'section', id: 's1', settings: {},
      children: [{ type: 'columns', id: 'r1', content: {}, settings: {},
        children: [{ type: 'column', id: 'c1', content: {},
          settings: { desktop: { background_image: '/site_image/bench.webp', background_dim: 'soft' } },
          children: [{ type: 'heading', id: 'h1', content: { en: { text: 'Hi' } }, settings: {} }] }] }] } as never;
    const html = renderToStaticMarkup(createElement(TreePreview, { tree, lang: 'en', device: 'desktop' }));
    expect(html).toContain('mz-bg-image');
    expect(html).toContain('bench.webp');
    expect(html).toContain('linear-gradient(');
    const t = tree as unknown as { children: { children: object[] }[] };
    const bad = { ...t, children: [{ ...t.children[0], children: [{ ...(t.children[0].children[0] as object),
      settings: { desktop: { background_image: 'https://x.test/a).png' } } }] }] } as never;
    const badHtml = renderToStaticMarkup(createElement(TreePreview, { tree: bad, lang: 'en', device: 'desktop' }));
    expect(badHtml).not.toContain('mz-bg-image');
  });
  it('accents heading text with the bounded inline set, escaping all other markup', () => {
    expect(accentHtml('Good <mark>technology</mark>.')).toBe('Good <mark>technology</mark>.');
    expect(accentHtml('<strong>bold</strong> and <em>italic</em>')).toBe('<strong>bold</strong> and <em>italic</em>');
    expect(accentHtml('line<br>break')).toBe('line<br>break');
    expect(accentHtml('<script>x</script> plain')).toBe('&lt;script&gt;x&lt;/script&gt; plain');
    expect(accentHtml('<mark class=bad>no</mark>')).toBe('&lt;mark class=bad&gt;no&lt;/mark&gt;');
    // quotes escape too, matching python html.escape(quote=True)
    expect(accentHtml('<mark class="bad">no</mark>')).toBe('&lt;mark class=&quot;bad&quot;&gt;no&lt;/mark&gt;');
    expect(accentHtml('<mark><b>nested</b></mark>')).toBe('<mark><b>nested</b></mark>');
    expect(accentHtml('<strong>open')).toBe('<strong>open</strong>');
    expect(accentHtml('close</em> only')).toBe('close&lt;/em&gt; only');
    const tree = { type: 'section', id: 's1', settings: {},
      children: [{ type: 'heading', id: 'h1', content: { en: { text: 'Good <mark>technology</mark>.' } }, settings: {} }] } as never;
    const html = renderToStaticMarkup(createElement(TreePreview, { tree, lang: 'en', device: 'desktop' }));
    expect(html).toContain('<mark>technology</mark>');
  });
  it('honors per-device visibility', () => {
    const p = structuredClone(initialProject);
    p.sections[1].visible.mobile = false;
    const t = toPageTree(p);
    const html = renderToStaticMarkup(createElement(TreePreview, { tree: t, lang: p.language, device: 'mobile' }));
    expect(html).not.toContain(p.sections[1].title);
    const desktop = renderToStaticMarkup(createElement(TreePreview, { tree: t, lang: p.language, device: 'desktop' }));
    expect(desktop).toContain(p.sections[1].title);
  });
  it('keeps copy-first reading order on stacked devices even for reversed sections', () => {
    const html = render('mobile');
    // Section 2 is reversed on desktop, but stacked devices read copy first.
    expect(html.indexOf('Less noise.')).toBeLessThan(html.lastIndexOf('mz-art-sculpture-alt'));
  });
  it('stacks columns for mobile via mz-stack', () => {
    expect(render('mobile')).toContain('mz-stack');
  });
});

describe('sanitizeHtml', () => {
  it('strips script/style/svg with content', () => {
    expect(sanitizeHtml('<p>ok</p><script>alert(1)</script>')).toBe('<p>ok</p>');
  });
  it('strips disallowed tags but keeps inner text', () => {
    expect(sanitizeHtml('<marquee><b>hi</b></marquee>')).toBe('<b>hi</b>');
  });
  it('keeps only safe link schemes', () => {
    expect(sanitizeHtml('<a href="javascript:alert(1)">x</a>')).toBe('<a>x</a>');
    expect(sanitizeHtml('<a href="https://a.b/c">x</a>')).toBe('<a href="https://a.b/c">x</a>');
  });
});

describe('icon_list inline SVG rendering', () => {
  const iconTree = () => ({ id: 'n_iconroot000', type: 'section', settings: {}, content: {}, children: [
    { id: 'n_iconrow0000', type: 'columns', settings: { desktop: { columns: 1 } }, content: {}, children: [
      { id: 'n_iconcol0000', type: 'column', settings: {}, content: {}, children: [
        { id: 'n_iclist0002', type: 'icon_list', settings: {}, content: { en: { items: [
          { icon: 'Wrench', text: 'Repairs covered' },
          { icon: 'NoSuchGlyph', text: 'Unknown falls back' },
        ] } } },
      ] },
    ] },
  ] });
  const renderIcons = () => renderToStaticMarkup(createElement(TreePreview, { tree: iconTree() as never, lang: 'en', device: 'desktop', theme: previewPayload(initialProject, 'page-1').theme as never }));
  it('renders bounded inline SVGs, never data-lucide placeholders', () => {
    const html = renderIcons();
    expect(html).toContain('mz-icon-list');
    expect(html).not.toContain('data-lucide');
    expect(html.match(/class="mz-icon"/g)!.length).toBe(2);
    expect(html).toContain('Repairs covered');
    expect(html).toContain('<circle cx="12" cy="12" r="5"/>'); // fallback dot for the unknown name
  });
});

describe('content fallback for language-neutral refs', () => {
  // Mirrors render.py _content_ref: src/href fall back across languages only when
  // absent; explicit '' stays blank; labels never fall back, so an untranslated
  // button stays hidden.
  const theme = previewPayload(project, 'page-1').theme as never;
  function node(id: string, type: string, content: Record<string, Record<string, unknown>>,
                settings: Record<string, unknown> = {}) {
    return { id, type, content, settings, children: [] } as never;
  }
  function renderNodes(nodes: unknown[], lang: string) {
    const tree = {
      id: 's1', type: 'section', content: {}, settings: {},
      children: [{ id: 'r1', type: 'columns', content: {}, settings: {},
        children: [{ id: 'c1', type: 'column', content: {}, settings: {}, children: nodes }] }],
    } as never;
    return renderToStaticMarkup(createElement(TreePreview, { tree, lang, device: 'desktop', theme }));
  }
  it('renders an image in Arabic from the English src when Arabic never set one', () => {
    const html = renderNodes([node('i1', 'image', { en: { src: '/studio-assets/tech-laptop.svg', alt: 'Laptop' }, ar: { alt: 'لابتوب' } })], 'ar');
    expect(html).toContain('tech-laptop.svg');
    expect(html).toContain('لابتوب');
  });
  it('puts a framed picture in a square tile, mirroring render.py', () => {
    const framed = renderNodes([node('i3', 'image', { en: { src: '/studio-assets/tech-laptop.svg', alt: 'Laptop' } }, { desktop: { frame: 'square' } })], 'en');
    expect(framed).toContain('mz-frame mz-frame-square');
    const bare = renderNodes([node('i4', 'image', { en: { src: '/studio-assets/tech-laptop.svg', alt: 'Laptop' } })], 'en');
    expect(bare).not.toContain('mz-frame');
  });
  it('keeps an explicitly blank Arabic src blank', () => {
    const html = renderNodes([node('i2', 'image', { en: { src: '/studio-assets/tech-laptop.svg' }, ar: { src: '' } })], 'ar');
    expect(html).not.toContain('mz-image');
  });
  it('renders a button in Arabic with a translated label and the fallback href', () => {
    const html = renderNodes([node('b1', 'button', { en: { href: '/x', label: 'Go' }, ar: { label: 'روح' } })], 'ar');
    expect(html).toContain('href="/x"');
    expect(html).toContain('روح');
  });
  it('hides a button with no active-language label', () => {
    const html = renderNodes([node('b2', 'button', { en: { href: '/x', label: 'Go' } })], 'ar');
    expect(html).not.toContain('mz-button');
  });
  it('hides a button whose active-language href is explicitly blank', () => {
    const html = renderNodes([node('b3', 'button', { en: { href: '/x', label: 'Go' }, ar: { label: 'روح', href: '' } })], 'ar');
    expect(html).not.toContain('mz-button');
  });
});

describe('Theme chrome logo and footer groups', () => {
  it('renders a safe header logo before the brand and drops unsafe values', () => {
    const safe = renderToStaticMarkup(createElement(TreePreview, { tree, lang: 'en', device: 'desktop', theme: { header: { brand: 'B', logo: 'https://cdn.example.com/logo.svg', links: [{ label: 'A', href: '/a' }] } } } as never));
    expect(safe).toContain('<img class="mz-site-logo" src="https://cdn.example.com/logo.svg"');
    const unsafe = renderToStaticMarkup(createElement(TreePreview, { tree, lang: 'en', device: 'desktop', theme: { header: { brand: 'B', logo: 'javascript:alert(1)' } } } as never));
    expect(unsafe).not.toContain('javascript:');
    expect(unsafe).not.toContain('mz-site-logo');
  });
  it('renders footer groups with titles and caps groups and links', () => {
    const groups = Array.from({ length: 5 }, (_, i) => ({ title: `G${i + 1}`, links: Array.from({ length: 7 }, (_, j) => ({ label: `L${j + 1}`, href: `/x${j}` })) }));
    const html = renderToStaticMarkup(createElement(TreePreview, { tree, lang: 'en', device: 'desktop', theme: { footer: { lines: ['Line'], groups } } } as never));
    expect(html).toContain('mz-footer-groups');
    expect(html).toContain('>G4<');
    expect(html).not.toContain('>G5<');
    expect((html.match(/mz-footer-group-title/g) || []).length).toBe(4);
    expect(html).toContain('>L6<');
    expect(html).not.toContain('>L7<');
  });
  it('renders footer socials with bounded icons and drops unsafe entries', () => {
    const socials = [
      { icon: 'whatsapp', label: 'WhatsApp', href: 'https://wa.me/201234567890' },
      { icon: 'notanicon', label: 'Bad', href: '/x' },
      { icon: 'x', label: 'X', href: 'javascript:alert(1)' },
      { icon: 'youtube', label: 'YT', href: 'https://youtube.com/@shop' },
    ];
    const html = renderToStaticMarkup(createElement(TreePreview, { tree, lang: 'en', device: 'desktop', theme: { footer: { socials } } } as never));
    expect(html).toContain('mz-footer-socials');
    expect((html.match(/mz-footer-social"/g) || []).length).toBe(2);
    expect(html).toContain('https://wa.me/201234567890');
    expect(html).not.toContain('javascript:');
    expect(html).toContain('aria-label="WhatsApp"');
  });
});

describe('form block (contact-form V1)', () => {
  const formTree = {
    id: 'n_root1', type: 'section', settings: { desktop: {} }, content: {},
    children: [{
      id: 'n_cols01', type: 'columns', settings: { desktop: {} }, content: {},
      children: [{
        id: 'n_col001', type: 'column', settings: {}, content: {},
        children: [{
          id: 'n_form01', type: 'form',
          settings: { desktop: { visible: true, field_name: true, field_phone: false } },
          content: { en: { title: 'Contact us', submit_label: 'Send' } },
        }],
      }],
    }],
  };
  function renderForm() {
    return renderToStaticMarkup(createElement(TreePreview, { tree: formTree as never, lang: 'en', device: 'desktop' }));
  }
  it('renders inert: no form element, disabled button, fields by toggle', () => {
    const html = renderForm();
    expect(html).not.toContain('<form');
    expect(html).toContain('mz-form-inert');
    expect(html).toContain('disabled');
    expect(html).toContain('Contact us');
    expect(html).toContain('>Name</label>');
    expect(html).not.toContain('>Phone</label>');
    expect(html).toContain('type="email"');
  });
});

describe('account block preview', () => {
  const accountTree = {
    id: 'n_rootacct', type: 'section', settings: { desktop: {} }, content: {},
    children: [{
      id: 'n_colsacct', type: 'columns', settings: { desktop: {} }, content: {},
      children: [{
        id: 'n_colacct', type: 'column', settings: {}, content: {},
        children: [{
          id: 'n_acct01', type: 'account',
          settings: { desktop: { visible: true } },
          content: { en: { title: 'Your account', phone_label: 'Phone number', send_label: 'Send me a code' } },
        }],
      }],
    }],
  };
  it('renders the signed-out sample inert: no form, disabled input and button', () => {
    const html = renderToStaticMarkup(createElement(TreePreview, { tree: accountTree as never, lang: 'en', device: 'desktop' }));
    expect(html).not.toContain('<form');
    expect(html).toContain('mz-account');
    expect(html).toContain('mz-form-inert');
    expect(html).toContain('Your account');
    expect(html).toContain('Phone number');
    expect(html).toContain('Send me a code');
    expect(html).toContain('disabled');
  });
  it('escapes edited copy instead of rendering markup', () => {
    const edited = structuredClone(accountTree) as typeof accountTree;
    edited.children[0].children[0].children[0].content.en.title = '<img src=x onerror=alert(1)>';
    const html = renderToStaticMarkup(createElement(TreePreview, { tree: edited as never, lang: 'en', device: 'desktop' }));
    expect(html).not.toContain('<img');
    expect(html).toContain('&lt;img');
  });
});

describe('account_addresses block preview', () => {
  const addressesTree = {
    id: 'n_rootaddr', type: 'section', settings: { desktop: {} }, content: {},
    children: [{
      id: 'n_colsaddr', type: 'columns', settings: { desktop: {} }, content: {},
      children: [{
        id: 'n_coladdr', type: 'column', settings: {}, content: {},
        children: [{
          id: 'n_addr01', type: 'account_addresses',
          settings: { desktop: { visible: true } },
          content: { en: { title: 'Your addresses', save_label: 'Save address', name_label: 'Recipient name' } },
        }],
      }],
    }],
  };
  it('renders the sample inert: no form element, disabled fields and button', () => {
    const html = renderToStaticMarkup(createElement(TreePreview, { tree: addressesTree as never, lang: 'en', device: 'desktop' }));
    expect(html).not.toContain('<form');
    expect(html).toContain('mz-addresses');
    expect(html).toContain('mz-form-inert');
    expect(html).toContain('Your addresses');
    expect(html).toContain('Recipient name');
    expect(html).toContain('Save address');
    expect(html).toContain('disabled');
  });
});

describe('account_orders block preview', () => {
  const ordersTree = {
    id: 'n_rootord', type: 'section', settings: { desktop: {} }, content: {},
    children: [{
      id: 'n_colsord', type: 'columns', settings: { desktop: {} }, content: {},
      children: [{
        id: 'n_colord', type: 'column', settings: {}, content: {},
        children: [{
          id: 'n_ord01', type: 'account_orders',
          settings: { desktop: { visible: true } },
          content: { en: { title: 'Your orders', status_pending: 'Pending' } },
        }],
      }],
    }],
  };
  it('renders the sample inert: two rows, no form element', () => {
    const html = renderToStaticMarkup(createElement(TreePreview, { tree: ordersTree as never, lang: 'en', device: 'desktop' }));
    expect(html).not.toContain('<form');
    expect(html).toContain('mz-orders');
    expect(html).toContain('mz-form-inert');
    expect(html).toContain('Your orders');
    expect(html).toContain('Pending');
    expect((html.match(/mz-order-row/g) || []).length).toBe(2);
  });
});

describe('account_wishlist block preview', () => {
  const wishTree = {
    id: 'n_rootwl', type: 'section', settings: { desktop: {} }, content: {},
    children: [{
      id: 'n_colswl', type: 'columns', settings: { desktop: {} }, content: {},
      children: [{
        id: 'n_colwl', type: 'column', settings: {}, content: {},
        children: [{
          id: 'n_wl01', type: 'account_wishlist',
          settings: { desktop: { visible: true } },
          content: { en: { title: 'Saved items', remove_label: 'Remove' } },
        }],
      }],
    }],
  };
  it('renders the sample inert: no form element, disabled remove', () => {
    const html = renderToStaticMarkup(createElement(TreePreview, { tree: wishTree as never, lang: 'en', device: 'desktop' }));
    expect(html).not.toContain('<form');
    expect(html).toContain('mz-wishlist');
    expect(html).toContain('mz-form-inert');
    expect(html).toContain('Saved items');
    expect(html).toContain('Sample product');
    expect(html).toContain('disabled');
  });
});

describe('a column edge and a link that carries an apostrophe', () => {
  const bandTree = {
    id: 'n_rootedge', type: 'section', settings: { desktop: {} }, content: {},
    children: [{
      id: 'n_colsedge', type: 'columns', settings: { desktop: { columns: 1 } }, content: {},
      children: [{
        id: 'n_coledge', type: 'column',
        settings: { desktop: { background: 'card', padding: 'm', border: 'hairline' } }, content: {},
        children: [{
          id: 'n_btnedge', type: 'button', settings: {},
          content: { en: { label: 'Chat', href: "https://wa.me/201558695202?text=I'd%20like" } },
        }],
      }],
    }],
  };
  const html = () => renderToStaticMarkup(
    createElement(TreePreview, { tree: bandTree as never, lang: 'en', device: 'desktop' }),
  );
  it('draws the border token on the column wrapper beside its background and padding', () => {
    const tag = html().match(/<div[^>]*id="n_coledge"[^>]*>/)?.[0] ?? '';
    expect(tag).toContain('mz-background-card');
    expect(tag).toContain('mz-padding-m');
    expect(tag).toContain('mz-border-hairline');
  });
  it('keeps a raw apostrophe in a link instead of dropping the link', () => {
    // The link survives; React escapes the apostrophe inside the quoted attribute.
    expect(html()).toContain("href=\"https://wa.me/201558695202?text=I&#x27;d%20like\"");
  });
});

describe('the projection controls the storefront appends to a card', () => {
  const card = (childType: string, content: Record<string, unknown>) => ({
    id: 'n_pcroot00', type: 'section', settings: {}, content: {}, children: [
      { id: 'n_pcrow000', type: 'columns', settings: { desktop: { columns: 1 } }, content: {}, children: [
        { id: 'n_pccol000', type: 'column', settings: {}, content: {}, children: [
          { id: 'n_pccard00', type: 'column', settings: {}, content: {}, children: [
            { id: 'n_pcname00', type: 'heading', settings: {}, content: { en: { text: 'Chosen product' }, ar: { text: 'منتج' } } },
            { id: 'n_pcctrl00', type: childType, settings: {}, content },
          ] },
        ] },
      ] },
    ],
  }) as never;
  const render2 = (tree: unknown, lang: 'en'|'ar') => renderToStaticMarkup(
    createElement(TreePreview, { tree: tree as never, lang, device: 'desktop', theme: previewPayload(project, 'page-1').theme as never }),
  );
  it('draws the add-to-cart entry as an inert button, as render.py does', () => {
    const html = render2(card('add_to_cart', { en: { label: 'Add to cart', product: 'one' }, ar: { label: 'أضف إلى السلة', product: 'one' } }), 'ar');
    expect(html).toContain('mz-addcart mz-addcart-inert');
    expect(html).toContain('mz-button mz-button-primary mz-addcart-submit');
    expect(html).toContain('disabled');
    expect(html).toContain('أضف إلى السلة');
    expect(html).not.toContain('<form');
  });
  it('draws the save-for-later entry the same way, ghost by default', () => {
    const html = render2(card('wishlist_toggle', { en: { label: 'Save for later', product: 'one' }, ar: { label: 'احفظ للاحقاً', product: 'one' } }), 'ar');
    expect(html).toContain('mz-wish mz-wish-inert');
    expect(html).toContain('mz-button mz-button-ghost mz-wish-submit');
    expect(html).toContain('احفظ للاحقاً');
    expect(html).not.toContain('<form');
  });
});

// The canvas mirrors render.py's inert cart: the live cart leads on to the site's checkout page,
// so the sample shows where that link sits, in the page's language.
describe('the cart sample on the canvas', () => {
  const cartTree = {
    id: 'n_page', type: 'section', settings: {}, content: {}, children: [{
      id: 'n_cols', type: 'columns', settings: {}, content: {}, children: [{
        id: 'n_col', type: 'column', settings: {}, content: {}, children: [
          { id: 'n_cart', type: 'cart', settings: {}, content: { ar: { total_label: 'الإجمالي' }, en: { total_label: 'Total' } } }] }] }],
  };
  const html = (lang: string) => renderToStaticMarkup(createElement(TreePreview, { tree: cartTree as never, lang, device: 'desktop' }));
  it('shows the way on to checkout, inert', () => {
    expect(html('ar')).toContain('<span class="mz-button mz-button-primary mz-cart-checkout" aria-disabled="true">متابعة إتمام الطلب</span>');
    expect(html('en')).toContain('Proceed to checkout</span>');
    expect(html('en')).not.toContain('<a class="mz-button mz-button-primary mz-cart-checkout"');
  });
});
