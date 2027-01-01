// React renderer for the S2 page tree: mirrors system/core/backend/app/platform/site/render.py
// block-for-block (same mz-* classes, same settings cascade, same visibility and content
// rules) so the studio's live preview shows exactly what the durable tree holds. If a
// block cannot be represented, both renderers must grow together - never diverge.
import { createContext, useContext, type CSSProperties, type ReactNode } from 'react';
import type { PageNode } from './pagetree';
import { IconGlyph, ICON_MARKUP } from './nativeIcons';
import { newTabProps, trustedWebLink } from './outsideLinks';
import { ServerBlock } from './shopPreview';
import { EmptyStateNode, emptyStateCopy, PageBandNode, StorefrontPage, StorefrontSite, storefrontOf, storefrontStyle, usesStorefrontBlocks, type StorefrontSettings } from './storefrontChrome';

export type Device = 'desktop' | 'tablet' | 'mobile';

const SPACER_PX: Record<string, number> = { none: 0, xs: 8, s: 16, m: 32, l: 64, xl: 128 };

// Registry enum tokens that become mz-<key>-<value> classes (must mirror PAGE_BLOCKS).
// Border tokens (mirrors PAGE_BORDER in the shared manifest): a column draws its edge on the
// wrapper beside its background and padding, so a white band and a light band can be
// separated by one hairline. A card draws the same tokens on its own surface instead.
const BORDER_TOKENS = ['none', 'hairline', 'strong', 'brand'];
const ENUM_SETTINGS: Record<string, string[]> = {
  padding: ['none', 'xs', 's', 'm', 'l', 'xl'],
  gap: ['none', 'xs', 's', 'm', 'l', 'xl'],
  height: ['none', 'xs', 's', 'm', 'l', 'xl'],
  background: ['background', 'card', 'primary', 'dark', 'dark_raised'],
  border: BORDER_TOKENS,
  size: ['auto', 's', 'm', 'l'],
  wrap: ['normal', 'balance'],
  tone: ['none', 'primary', 'dark', 'card', 'muted', 'on_dark'],
  max_width: ['narrow', 'normal', 'wide', 'full'],
  width: ['auto', 'full', 'half', 'third', 'two_thirds', 'three_fifths', 'fit'],
  align: ['start', 'center', 'end'],
  shadow: ['s', 'm', 'l'],
  gradient: ['soft', 'brand', 'dark'],
  hover: ['lift', 'glow'],
  min_height: ['s', 'm', 'l'],
  animation: ['none','fade','rise','slide','zoom'],
  animation_speed:['quick','normal','slow'],
  animation_delay:['none','short','long'],
};

// Card border tokens (mirrors PAGE_BORDER in the shared manifest). The card draws them on its
// own surface element, so they must not land on the wrapper (see enumClasses).

function settingsOf(node: PageNode, device: Device): Record<string, string | number | boolean | number[]> {
  const per = node.settings || {};
  return { ...(per.desktop || {}), ...(device === 'desktop' ? {} : (per[device] || {})) };
}

function contentOf(node: PageNode, lang: string): Record<string, unknown> {
  return (node.content?.[lang] || {}) as Record<string, unknown>;
}

// Language-neutral references that may fall back across languages: an image's
// src and a button's href. Fallback applies only when the active language never
// set the key; an explicit empty value is respected, so a deliberately blank
// link or image stays blank. Text fields never fall back. Mirrors render.py's
// _content_ref; keep the semantics identical.
function contentRef(node: PageNode, lang: string, key: 'src' | 'href'): unknown {
  const langs = (node.content || {}) as Record<string, Record<string, unknown>>;
  const active = langs[lang] || {};
  if (key in active) return active[key];
  for (const other of ['en', 'ar']) {
    if (other === lang) continue;
    const otherContent = langs[other] || {};
    if (key in otherContent) return otherContent[key];
  }
  return undefined;
}

const SAFE_TAGS = new Set(['p', 'br', 'strong', 'b', 'em', 'i', 'u', 's', 'a', 'ul', 'ol', 'li', 'blockquote', 'code', 'pre', 'span']);
const DROP_WITH_CONTENT = new Set(['script', 'style', 'iframe', 'object', 'embed', 'template', 'svg', 'math']);

export function safeUrl(value: unknown, kind: 'href' | 'url' | 'embed'): string | null {
  if (typeof value !== 'string' || !value || value.length > 2000) return null;
  // Mirrors page_url in the shared manifest: no controls, backslashes or attribute-breaking
  // characters. An apostrophe is legal in a URL (a sub-delimiter) and every href is emitted
  // inside a double-quoted attribute, so a link may carry one; a background/embed URL may not.
  if (/[\x00-\x20\x7f\\<>"]/.test(value)) return null;
  if (kind !== 'href' && value.includes("'")) return null;
  if (value.startsWith('/')) return kind !== 'embed' && !value.startsWith('//') ? value : null;
  if (value.startsWith('#')) return kind === 'href' ? value : null;
  try {
    const u = new URL(value);
    if (kind === 'href' && (u.protocol === 'mailto:' || u.protocol === 'tel:')) return u.username ? null : value;
    if (u.protocol !== 'http:' && u.protocol !== 'https:') return null;
    if (u.username || u.password) return null;
    return value;
  } catch { return null; }
}

/** Allowlist-sanitize rich text to the same shape render.py's sanitize_html produces. */
export function sanitizeHtml(markup: unknown): string {
  if (typeof markup !== 'string') return '';
  const doc = new DOMParser().parseFromString(markup, 'text/html');
  const esc = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  const walk = (el: Node): string => {
    if (el.nodeType === Node.TEXT_NODE) return esc(el.textContent || '');
    if (el.nodeType !== Node.ELEMENT_NODE) return '';
    const tag = (el as Element).tagName.toLowerCase();
    if (DROP_WITH_CONTENT.has(tag)) return '';
    const kids = [...el.childNodes].map(walk).join('');
    if (!SAFE_TAGS.has(tag)) return kids;
    if (tag === 'a') {
      const href = safeUrl((el as Element).getAttribute('href'), 'href');
      const title = (el as Element).getAttribute('title');
      // A trusted outside link (WhatsApp, Google Maps, Facebook, Instagram) opens in a new tab, as on the site.
      const attrs = (href ? ` href="${esc(href)}"` : '') + (title ? ` title="${esc(title)}"` : '')
        + (href && trustedWebLink(href) ? ' rel="noopener noreferrer" target="_blank"' : '');
      return `<a${attrs}>${kids}</a>`;
    }
    return `<${tag}>${kids}</${tag}>`;
  };
  return [...doc.body.childNodes].map(walk).join('');
}

function enumClasses(s: Record<string, string | number | boolean | number[]>, nodeType = ''): string[] {
  const out: string[] = [];
  // A card draws its background, padding, corner radius and edge on the element inside the
  // wrapper (see its case in NodeView), so those tokens must not also land on the wrapper.
  const surfaceOwned = nodeType === 'card';
  for (const [key, tokens] of Object.entries(ENUM_SETTINGS)) {
    if (surfaceOwned && (key === 'background' || key === 'padding' || key === 'border')) continue;
    const v = s[key];
    if (typeof v === 'string' && tokens.includes(v)) out.push(`mz-${key.replace('_', '-')}-${v}`);
  }
  if (s.rounded === true && !surfaceOwned) out.push('mz-rounded');
  if (s.bleed === true) out.push('mz-bleed');
  if (s.background_fit === 'end_band' && typeof s.background_image === 'string' && s.background_image) out.push('mz-bg-band');
  return out;
}

// Mirrors render.py's _background_image_style: validated URL layer plus an optional
// theme-dark scrim, never arbitrary CSS from the tree.
function backgroundImageStyle(node: PageNode, s: Record<string, string | number | boolean | number[]>, _lang = 'ar'): CSSProperties | undefined {
  if (node.type !== 'section' && node.type !== 'column') return undefined;
  const url = safeUrl(s.background_image, 'url');
  if (!url || /[();]/.test(url)) return undefined;
  const layers: string[] = [];
  if (s.background_dim === 'soft' || s.background_dim === 'strong') {
    const pct = s.background_dim === 'soft' ? '45%' : '72%';
    const scrim = `color-mix(in srgb, var(--dark, #20303C) ${pct}, transparent)`;
    layers.push(`linear-gradient(${scrim}, ${scrim})`);
  }
  layers.push(`url("${url}")`);
  if (s.background_fit === 'end_band') {
    // The band renders as a ::before side panel (studio.css .mz-bg-band):
    // exact 40% width, cover-cropped, direction-aware edge, hidden on mobile.
    return { ['--mz-bg' as never]: `url("${url}")` };
  }
  return { backgroundImage: layers.join(', ') };
}

function NodeView({ node, lang, device }: { node: PageNode; lang: string; device: Device }) {
  const promoted = useContext(PromoteH1).id === node.id;
  const s = settingsOf(node, device);
  if (s.visible === false) return null;
  const c = contentOf(node, lang);
  const ordered = s.reverse === true && node.type === 'columns' ? [...(node.children || [])].reverse() : (node.children || []);
  const kids = ordered.map(k => <NodeView key={k.id} node={k} lang={lang} device={device} />);
  let inner: React.ReactNode = null;
  switch (node.type) {
    case 'section': {
      // Echo the padding token on the section itself (mirrors render.py): the
      // wrapper's class cannot override the section's own default padding.
      const pad = typeof s.padding === 'string' && ['none','xs','s','m','l','xl'].includes(s.padding) ? ` mz-padding-${s.padding}` : '';
      // Gap token echoed like padding (mirrors render.py): spacing between the section's rows.
      const gap = typeof s.gap === 'string' && ['none','xs','s','m','l','xl'].includes(s.gap) ? ` mz-gap-${s.gap}` : '';
      inner = <section className={`mz-section${pad}${gap}`}>{kids}</section>; break;
    }
    case 'columns': {
      const declared = s.columns;
      const count = typeof declared === 'number' ? declared : (node.children?.length || 1);
      // Free divider-drag ratio (mirrors render.py): numeric fr weights only.
      const tracksD = ((node.settings?.desktop ?? {}) as Record<string, unknown>).tracks;
      const tracks = Array.isArray(tracksD) ? tracksD : null;
      const okTracks = tracks && tracks.length === (node.children?.length ?? 0) && tracks.length >= 2
        && tracks.every(v => typeof v === 'number' && Number.isFinite(v) && v >= 0.2 && v <= 8);
      const rawTracksM = ((node.settings?.mobile ?? {}) as Record<string, unknown>).tracks;
      const okTracksM = Array.isArray(rawTracksM) && rawTracksM.length === kids.length && rawTracksM.every(v => typeof v === 'number' && Number.isFinite(v) && v >= 0.2 && v <= 8);
      const trackStyle = okTracks ? { ['--mz-tracks' as string]: (tracks as number[]).map(v => `${v}fr`).join(' '), ...(okTracksM ? { ['--mz-tracks-m' as string]: (rawTracksM as number[]).map(v => `${v}fr`).join(' ') } : {}) } as React.CSSProperties
        : okTracksM ? { ['--mz-tracks-m' as string]: (rawTracksM as number[]).map(v => `${v}fr`).join(' ') } as React.CSSProperties : undefined;
      inner = <div className={`mz-columns mz-columns-${count}${s.stack ? ' mz-stack' : ''}${okTracks ? ' mz-cols-custom' : ''}${!okTracks && okTracksM ? ' mz-cols-custom-m' : ''}`} style={trackStyle}>{kids}</div>; break;
    }
    case 'column': inner = <div className="mz-column">{kids}</div>; break;
    case 'card': {
      // Mirrors render.py: the surface (border, background, radius, padding) lives on the
      // element inside the wrapper, so a card that is one link has its whole surface
      // clickable. The preview never navigates; a click selects the card instead.
      const cardClasses = ['mz-card'];
      const background = s.background;
      if (typeof background === 'string' && ENUM_SETTINGS.background.includes(background)) cardClasses.push(`mz-background-${background}`);
      if (s.rounded === true) cardClasses.push('mz-rounded');
      const pad = s.padding;
      if (typeof pad === 'string' && ENUM_SETTINGS.padding.includes(pad)) cardClasses.push(`mz-padding-${pad}`);
      const border = s.border;
      if (typeof border === 'string' && BORDER_TOKENS.includes(border)) cardClasses.push(`mz-border-${border}`);
      const href = safeUrl(contentRef(node, lang, 'href'), 'href');
      const className = cardClasses.join(' ');
      inner = href
        ? <a className={className} href={href} {...newTabProps(href)} onClick={e => e.preventDefault()}>{kids}</a>
        : <div className={className}>{kids}</div>;
      break;
    }
    case 'canvas': inner = <div className="mz-canvas">{kids}</div>; break;
    case 'heading': {
      const level = typeof s.level === 'number' && s.level >= 1 && s.level <= 6 ? s.level : 2;
      const Tag = `h${level}` as 'h1';
      const iconName = typeof s.icon === 'string' && (ICON_MARKUP as Record<string, string>)[s.icon] ? s.icon : '';
      const headingBody = <>{iconName && <span className="mz-heading-icon" aria-hidden="true"><IconGlyph name={iconName} /></span>}<span dangerouslySetInnerHTML={{ __html: accentHtml(String(c.text ?? '')) }} /></>;
      // A product card's name is the way to that product's own page: the preview draws the
      // same anchor the storefront writes, and a click selects the block instead of leaving.
      const headingHref = safeUrl(contentRef(node, lang, 'href'), 'href');
      if (promoted) {
        // render.py render_document, route_kind "p": the product's name is the page's main heading.
        inner = <h1 className="mz-heading mz-heading-product">{headingHref ? <a className="mz-link-plain" href={headingHref} {...newTabProps(headingHref)} onClick={e => e.preventDefault()}>{headingBody}</a> : headingBody}</h1>; break;
      }
      inner = <Tag className="mz-heading">{headingHref ? <a className="mz-link-plain" href={headingHref} {...newTabProps(headingHref)} onClick={e => e.preventDefault()}>{headingBody}</a> : headingBody}</Tag>; break;
    }
    case 'text': {
      const variant = s.variant === 'eyebrow' || s.variant === 'note' || s.variant === 'check_list'
        || s.variant === 'bullet_list' || s.variant === 'number_list' ? ` mz-text-${s.variant}` : '';
      const listTag = s.variant === 'bullet_list' ? 'ul' : s.variant === 'number_list' ? 'ol' : '';
      const textHtml = visitorCopy(c.html);
      inner = <div className={`mz-text${variant}`} dangerouslySetInnerHTML={{ __html: listTag ? textListHtml(String(textHtml ?? ''), listTag) : sanitizeHtml(textHtml) }} />; break;
    }
    case 'image': {
      const src = safeUrl(contentRef(node, lang, 'src'), 'url');
      if (!src) {
        // Registered decorative art, kept in sync with render.py's image branch.
        const art = s.art === 'sculpture' || s.art === 'sculpture_alt' ? String(s.art).replace('_', '-') : '';
        if (!art) return null;
        inner = <div className={`mz-art mz-art-${art}`} role="img" aria-label={String(c.alt ?? '')}><div className="mz-art-orb" /><div className="mz-art-plinth" /></div>; break;
      }
      const picture = <img className="mz-image" src={src} alt={String(c.alt ?? '')} loading="lazy" />;
      const pictureHref = safeUrl(contentRef(node, lang, 'href'), 'href');
      const linkedPicture = pictureHref ? <a className="mz-link-plain" href={pictureHref} {...newTabProps(pictureHref)} onClick={e => e.preventDefault()}>{picture}</a> : picture;
      // Same box as render.py: a square tile the picture is contained inside, so a row of
      // cards lines up whatever shape each product photo is.
      inner = s.frame === 'square' ? <div className="mz-frame mz-frame-square">{linkedPicture}</div> : linkedPicture; break;
    }
    case 'gallery': {
      const mode = s.mode === 'slider' ? 'slider' : 'grid';
      const imgs = (Array.isArray(c.images) ? c.images : [])
        .filter((e): e is Record<string, unknown> => !!e && typeof e === 'object')
        .map((e, i) => { const src = safeUrl(e.src, 'url'); return src ? <img key={i} src={src} alt={String(e.alt ?? '')} loading="lazy" /> : null; });
      inner = <div className="mz-gallery" data-mode={mode}>{imgs}</div>; break;
    }
    case 'video_embed': {
      const url = safeUrl(c.url, 'embed');
      if (!url || !/^https:\/\/(www\.youtube(-nocookie)?\.com\/embed\/|player\.vimeo\.com\/video\/|www\.google\.com\/maps\/embed)/.test(url)) return null;
      inner = <div className="mz-embed" data-aspect={String(s.aspect ?? '16:9')}><iframe src={url} loading="lazy" allowFullScreen referrerPolicy="strict-origin-when-cross-origin" /></div>; break;
    }
    case 'button': {
      if (!c.label) return null; // labels never fall back; an untranslated button stays hidden, matching render.py
      const href = safeUrl(contentRef(node, lang, 'href'), 'href');
      if (!href) return null;
      const style = ['primary', 'secondary', 'ghost', 'soft'].includes(String(s.style)) ? String(s.style) : 'primary';
      inner = <a className={`mz-button mz-button-${style}`} href={href} {...newTabProps(href)} onClick={e => e.preventDefault()}>{String(c.label ?? '')}</a>; break;
    }
    case 'icon_list': {
      const items = (Array.isArray(c.items) ? c.items : [])
        .filter((e): e is Record<string, unknown> => !!e && typeof e === 'object' && typeof e.icon === 'string')
        .map((e, i) => <li key={i}><IconGlyph name={String(e.icon)} /><span>{String(e.text ?? '')}</span></li>);
      inner = <ul className="mz-icon-list">{items}</ul>; break;
    }
    case 'icon': {
      const name = typeof s.icon === 'string' ? s.icon : '';
      if (!ICON_MARKUP[name]) return null;
      inner = <span className="mz-icon-badge" aria-hidden="true"><IconGlyph name={name} /></span>; break;
    }
    case 'form': {
      // Studio always renders the inert variant (mirrors render.py without a
      // form_action_base): fields are visible but the block can never post.
      const title = typeof c.title === 'string' ? c.title : '';
      const controls: [string, string, string, boolean][] = [];
      if (s.field_name === true) controls.push(['name', String(c.name_label ?? 'Name'), 'text', false]);
      if (s.field_email !== false) controls.push(['email', String(c.email_label ?? 'Email'), 'email', true]);
      if (s.field_phone === true) controls.push(['phone', String(c.phone_label ?? 'Phone'), 'text', s.field_email === false]);
      const inline = s.layout === 'inline';
      controls.push(['message', String(c.message_label ?? 'Message'), inline ? 'text' : 'textarea', true]);
      inner = (
        <div className={`mz-form mz-form-inert${s.align === 'center' ? ' mz-form-center' : ''}${inline ? ' mz-form-inline' : ''}`}>
          {title && <p className="mz-form-title">{title}</p>}
          {controls.map(([name, label, kind, required]) => (
            <div className="mz-form-field" key={name}>
              <label className="mz-form-label">{label}</label>
              {kind === 'textarea'
                ? <textarea className="mz-form-input" rows={4} maxLength={2000} required={required} readOnly />
                : <input className="mz-form-input" type={kind} maxLength={name === 'email' ? 254 : name === 'name' ? 120 : name === 'message' ? 2000 : 40} required={required} readOnly />}
            </div>
          ))}
          <button className="mz-button mz-button-primary mz-form-submit" type="button" disabled>{String(c.submit_label ?? 'Send')}</button>
        </div>
      ); break;
    }
    case 'cart': {
      // Studio always renders the inert sample (mirrors render.py without
      // cart data): sample lines that can never post.
      const cartTitle = typeof c.title === 'string' ? c.title : '';
      const cartSample: [string, string, number, string][] = [[sampleCopy(lang, 'product'), '0.00', 1, '0.00'], [sampleCopy(lang, 'product2'), '0.00', 2, '0.00']];
      inner = (
        <div className="mz-cart mz-cart-inert">
          {cartTitle && <p className="mz-cart-title">{cartTitle}</p>}
          {cartSample.map(([name, unit, qty, total]) => (
            <div className="mz-cart-line" key={name}>
              <span className="mz-cart-name">{name}</span>
              <span className="mz-cart-unit">{unit}</span>
              <span className="mz-cart-qtysample">{qty}</span>
              <span className="mz-cart-total">{total}</span>
            </div>
          ))}
          <div className="mz-cart-totalrow"><span>{String(c.total_label || (lang.split('-')[0] === 'ar' ? 'الإجمالي' : 'Total'))}</span><span className="mz-cart-grand">0.00</span></div>
          {/* Mirrors render.py: the live cart links on to the site's checkout page. */}
          <span className="mz-button mz-button-primary mz-cart-checkout" aria-disabled="true">{lang.split('-')[0] === 'ar' ? 'كمّل الطلب' : 'Proceed to checkout'}</span>
        </div>
      ); break;
    }
    case 'checkout': {
      // Studio always renders the inert sample (mirrors render.py without
      // checkout data): sample fields that can never post.
      const chkTitle = typeof c.title === 'string' ? c.title : '';
      const chkFields: [string, string][] = [
        [String(c.name_label ?? 'Name'), 'text'],
        [String(c.phone_label ?? 'Phone'), 'tel'],
        [String(c.address_label ?? 'Address'), 'textarea'],
        [String(c.notes_label ?? 'Notes'), 'textarea'],
      ];
      inner = (
        <div className="mz-form mz-form-inert mz-checkout">
          {chkTitle && <p className="mz-form-title">{chkTitle}</p>}
          {chkFields.map(([label, kind]) => (
            <div className="mz-form-field" key={label}>
              <span className="mz-form-label">{label}</span>
              {kind === 'textarea'
                ? <textarea className="mz-form-input" rows={3} readOnly />
                : <input className="mz-form-input" type={kind} readOnly />}
            </div>
          ))}
          <button className="mz-button mz-button-primary mz-form-submit" type="button" disabled>
            {String(c.submit_label ?? 'Place order')}
          </button>
        </div>
      ); break;
    }
    case 'maintenance_track': {
      // Studio always renders the inert sample (mirrors render.py without
      // track data): sample fields that can never post.
      const trkTitle = typeof c.title === 'string' ? c.title : '';
      const trkFields: [string, string][] = [
        [String(c.code_label ?? 'Tracking code'), 'text'],
        [String(c.phone_label ?? 'Phone'), 'tel'],
      ];
      inner = (
        <div className="mz-form mz-form-inert mz-track">
          {trkTitle && <p className="mz-form-title">{trkTitle}</p>}
          {trkFields.map(([label, kind]) => (
            <div className="mz-form-field" key={label}>
              <span className="mz-form-label">{label}</span>
              <input className="mz-form-input" type={kind} readOnly />
            </div>
          ))}
          <button className="mz-button mz-button-primary mz-form-submit" type="button" disabled>
            {String(c.submit_label ?? 'Track my device')}
          </button>
        </div>
      ); break;
    }
    case 'account': {
      // Studio always renders the inert signed-out sample (mirrors render.py
      // without account data): one phone field and a send button that can
      // never post. Signed-in and code-entry states exist only on the
      // published runtime.
      const acctTitle = typeof c.title === 'string' ? c.title : '';
      inner = (
        <div className="mz-form mz-form-inert mz-account">
          {acctTitle && <p className="mz-form-title">{acctTitle}</p>}
          <div className="mz-form-field">
            <span className="mz-form-label">{String(c.phone_label ?? 'Phone number')}</span>
            <input className="mz-form-input" type="tel" readOnly disabled />
          </div>
          <button className="mz-button mz-button-primary mz-form-submit" type="button" disabled>
            {String(c.send_label ?? 'Send me a code')}
          </button>
        </div>
      ); break;
    }
    case 'account_addresses': {
      // Studio always renders the inert sample (mirrors render.py without
      // address data): a sample row and fields that can never post.
      const addrTitle = typeof c.title === 'string' ? c.title : '';
      inner = (
        <div className="mz-form mz-form-inert mz-addresses">
          {addrTitle && <p className="mz-form-title">{addrTitle}</p>}
          <div className="mz-address-row">
            <span className="mz-address-badge">{String(c.default_badge ?? 'Default')}</span>
            <p className="mz-address-line">{sampleCopy(lang, 'recipient')}</p>
          </div>
          <div className="mz-address-row">
            <div className="mz-form-field">
              <span className="mz-form-label">{String(c.name_label ?? 'Recipient name')}</span>
              <input className="mz-form-input" type="text" readOnly disabled />
            </div>
            <div className="mz-form-field">
              <span className="mz-form-label">{String(c.address_label ?? 'Address')}</span>
              <textarea className="mz-form-input" rows={3} readOnly disabled />
            </div>
            <button className="mz-button mz-button-primary mz-form-submit" type="button" disabled>
              {String(c.save_label ?? 'Save address')}
            </button>
          </div>
        </div>
      ); break;
    }
    case 'account_orders': {
      // Studio always renders the inert sample (mirrors render.py without order
      // data): two sample rows, nothing that can post.
      const ordTitle = typeof c.title === 'string' ? c.title : '';
      const ordRows: [string, string, string][] = [
        ['ORD-2026-1042', String(c.status_pending ?? 'Pending'), '0.00'],
        ['ORD-2026-1038', String(c.status_completed ?? 'Completed'), '0.00'],
      ];
      inner = (
        <div className="mz-form mz-form-inert mz-orders">
          {ordTitle && <p className="mz-form-title">{ordTitle}</p>}
          {ordRows.map(([number, status, total]) => (
            <div className="mz-order-row" key={number}>
              <span className="mz-order-number">{number}</span>
              <span className="mz-order-status">{status}</span>
              <span className="mz-order-total">{total}</span>
            </div>
          ))}
        </div>
      ); break;
    }
    case 'account_wishlist': {
      // Studio always renders the inert sample (mirrors render.py without
      // wishlist data): one sample row, nothing that can post.
      const wlTitle = typeof c.title === 'string' ? c.title : '';
      inner = (
        <div className="mz-form mz-form-inert mz-wishlist">
          {wlTitle && <p className="mz-form-title">{wlTitle}</p>}
          <div className="mz-wish-row">
            <span className="mz-wish-name">{sampleCopy(lang, 'product')}</span>
            <button className="mz-button mz-button-ghost" type="button" disabled>
              {String(c.remove_label ?? 'Remove')}
            </button>
          </div>
        </div>
      ); break;
    }
    case 'services_catalog': {
      // Studio always renders the inert sample (mirrors render.py without
      // services data): two sample rows, nothing that can post or price.
      const svTitle = typeof c.title === 'string' ? c.title : '';
      // Same default as the published page (render.py _DEFAULT_LABELS): the author's label,
      // else the page language's.
      const svLabel = typeof c.starting_price_label === 'string' && c.starting_price_label
        ? c.starting_price_label : (lang === 'ar' ? 'يبدأ من' : 'Starting from');
      inner = (
        <div className="mz-services mz-services-inert">
          {svTitle && <p className="mz-form-title">{svTitle}</p>}
          {[[sampleCopy(lang, 'service'), sampleCopy(lang, 'service_desc'), sampleCopy(lang, 'price')],
            [sampleCopy(lang, 'service2'), sampleCopy(lang, 'service2_desc'), sampleCopy(lang, 'price2')]].map(([name, desc, price]) => (
            <div className="mz-service" key={name}>
              <p className="mz-service-name">{name}</p>
              <p className="mz-service-desc">{desc}</p>
              <p className="mz-service-price">{`${svLabel}: ${price}`}</p>
            </div>
          ))}
        </div>
      ); break;
    }
    case 'service_request': {
      // Studio always renders the disabled sample (mirrors render.py without
      // services data): the fields and a disabled button, nothing that can post.
      const srTitle = typeof c.title === 'string' ? c.title : '';
      const srIntro = typeof c.intro === 'string' ? c.intro : '';
      const srLabel = (key: string, fallback: string) => String(c[key] ?? fallback);
      inner = (
        <div className="mz-form mz-form-inert mz-service-request">
          {srTitle && <p className="mz-form-title">{srTitle}</p>}
          {srIntro && <p className="mz-form-note">{srIntro}</p>}
          {[['name_label', 'Your name'], ['phone_label', 'Phone number'], ['service_label', 'Service'],
            ['note_label', 'What do you need?']].map(([key, fallback]) => (
            <div className="mz-form-field" key={key}>
              <span className="mz-form-label">{srLabel(key, fallback)}</span>
              <div className="mz-form-input" aria-hidden="true" />
            </div>
          ))}
          <button className="mz-button mz-button-primary mz-form-submit" type="button" disabled>
            {srLabel('submit_label', 'Send request')}
          </button>
        </div>
      ); break;
    }
    // The card projection appends these two controls to every rendered product card, so the
    // canvas has to draw them or the owner judges a card that is not the card he will get.
    // Markup mirrors render.py exactly, and both are inert here: the canvas is an editor,
    // never a shop, so neither can post.
    case 'add_to_cart': {
      const style = typeof s.style === 'string' && ['primary','secondary','ghost','soft'].includes(s.style) ? s.style : 'primary';
      const align = s.align === 'center' ? ' mz-align-center' : s.align === 'end' ? ' mz-align-end' : '';
      const label = typeof c.label === 'string' && c.label.trim() ? c.label : (lang === 'ar' ? 'أضف للسلة' : 'Add to cart');
      inner = <div className={`mz-addcart mz-addcart-inert${align}`}><button className={`mz-button mz-button-${style} mz-addcart-submit`} type="button" disabled>{label}</button></div>;
      break;
    }
    case 'wishlist_toggle': {
      const style = typeof s.style === 'string' && ['primary','secondary','ghost','soft'].includes(s.style) ? s.style : 'ghost';
      const label = typeof c.label === 'string' && c.label.trim() ? c.label : (lang === 'ar' ? 'احفظ للاحقاً' : 'Save for later');
      inner = <div className="mz-wish mz-wish-inert"><button className={`mz-button mz-button-${style} mz-wish-submit`} type="button" disabled>{label}</button></div>;
      break;
    }
    case 'spacer': {
      const px = SPACER_PX[String(s.height)] ?? 0;
      inner = <div className="mz-spacer" aria-hidden="true" style={{ height: px }} />; break;
    }
    case 'divider': {
      const style = ['solid', 'dashed', 'dotted'].includes(String(s.style)) ? String(s.style) : 'solid';
      inner = <hr className={`mz-divider mz-divider-${style}`} />; break;
    }
    case 'html': inner = <div className="mz-html" dangerouslySetInnerHTML={{ __html: sanitizeHtml(c.html) }} />; break;
    // ADR-020 blocks: the markup lives with the storefront chrome (storefrontChrome.tsx), which
    // reads the page title, home link and header search from the page context TreePreview sets.
    case 'page_band': inner = <PageBandNode s={s} c={c} lang={lang} />; break;
    // ADR-020 P2-D7: drawn by the server (render.py), shown inert.
    case 'product_listing': case 'product_detail': case 'product_rail': case 'category_tiles': case 'shop_hero':
      inner = <ServerBlock node={node} lang={lang} device={device} />; break;
    case 'empty_state': { const copy = emptyStateCopy(node, lang); if (!copy) return null; inner = <EmptyStateNode s={s} c={copy.c} lang={lang} inLang={copy.inLang} />; break; }
    default: return null; // unknown block: render nothing, like render.py
  }
  const bgStyle = backgroundImageStyle(node, s, lang);
  const rawDesktop = (node.settings?.desktop ?? {}) as Record<string, unknown>;
  const rawMobile = (node.settings?.mobile ?? {}) as Record<string, unknown>;
  const pickMinH = (v: unknown) => typeof v === 'number' && Number.isInteger(v) && v >= 40 && v <= 1200 ? v : null;
  const pickWidth = (v: unknown) => typeof v === 'number' && Number.isInteger(v) && v >= 10 && v <= 100 ? v : null;
  // Free sizing vars come from the raw segments, not the merged active-device
  // settings, so the .mobile rules fall back exactly like the visitor media rules.
  const minH = pickMinH(rawDesktop.min_height_px);
  const minHM = pickMinH(rawMobile.min_height_px);
  const widthPct = pickWidth(rawDesktop.width_pct);
  const widthPctM = pickWidth(rawMobile.width_pct);
  const cls = `mz-node ${enumClasses(s, node.type).join(' ')}${bgStyle ? ' mz-bg-image' : ''}${(minH || minHM) ? ' mz-minh-custom' : ''}${(widthPct || widthPctM) ? ' mz-width-custom' : ''}`;
  const nodeStyle = { ...(bgStyle ?? {}), ...(minH ? { ['--mz-minh' as string]: `${minH}px` } : {}), ...(minHM ? { ['--mz-minh-m' as string]: `${minHM}px` } : {}), ...(widthPct ? { ['--mz-width' as string]: `${widthPct}%` } : {}), ...(widthPctM ? { ['--mz-width-m' as string]: `${widthPctM}%` } : {}) } as React.CSSProperties;
  return <div id={node.id} className={cls} style={Object.keys(nodeStyle).length ? nodeStyle : undefined}>{inner}</div>;
}

export type ChromeLabels = { ar?: string; en?: string };
export type HeaderIconName = 'whatsapp'|'cart'|'heart'|'user'|'phone'|'globe'|'search';

export interface ThemeChrome {
  layout?: 'inline'|'centered'|'band';
  surface?: 'default'|'dark';
  sticky?: boolean;
  brand?: string;
  /** The brand per language; a language without one shows `brand` (render.py does the same). */
  brand_labels?: ChromeLabels;
  logo?: string;
  logo_alt?: string;
  show_brand_with_logo?: boolean;
  links?: { label: string; href: string; labels?: ChromeLabels }[];
  actions?: { label: string; href: string; labels?: ChromeLabels }[];
  search_enabled?: boolean;
  search_target?: string;
  search_placeholder?: string;
  search_style?: 'filled'|'outline';
  bar_style?: 'pills'|'plain';
  density?: 'comfortable'|'compact';
  row_align?: 'start'|'center'|'end'|'between'|'around'|'evenly';
  row_gap?: 'tight'|'wide';
  gap_px?: number;
  tablet?: { density?: 'comfortable'|'compact'; hide_search?: boolean; hide_bar?: boolean };
  mobile?: { density?: 'comfortable'|'compact'; hide_search?: boolean; hide_bar?: boolean };
  element_order?: ('brand'|'search'|'icons')[];
  icons?: { icon: HeaderIconName; label: string; labels?: { ar?: string; en?: string }; badge?: boolean; href: string }[];
  bar_links?: { label: string; href: string; labels?: ChromeLabels }[];
  bar_cta_label?: string;
  bar_cta_labels?: ChromeLabels;
  search_placeholder_labels?: ChromeLabels;
  bar_cta_href?: string;
}

// Icon markup mirrors render.py's _HEADER_ICONS element-for-element (circles as
// circle elements, identical path data) so the editor preview and the visitor
// render the same glyphs.
export const HEADER_ICON_MARKUP: Record<HeaderIconName, ReactNode> = {
  whatsapp: <path d="M7.9 20A9 9 0 1 0 4 16.1L2 22Z"/>,
  cart: <><circle cx="8" cy="21" r="1"/><circle cx="19" cy="21" r="1"/><path d="M2.05 2.05h2l2.66 12.42a2 2 0 0 0 2 1.58h9.78a2 2 0 0 0 1.95-1.57l1.65-7.43H5.12"/></>,
  heart: <path d="M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7Z"/>,
  user: <><path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></>,
  phone: <path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72 12.84 12.84 0 0 0 .7 2.81 2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45 12.84 12.84 0 0 0 2.81.7A2 2 0 0 1 22 16.92z"/>,
  globe: <><circle cx="12" cy="12" r="10"/><path d="M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20"/><path d="M2 12h20"/></>,
  search: <><circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/></>,
};
export const HEADER_ICON_PATHS: Record<HeaderIconName, string> = {
  whatsapp: 'whatsapp', cart: 'cart', heart: 'heart', user: 'user', phone: 'phone', globe: 'globe', search: 'search',
};

export function HeaderIcon({ name }: { name: string }) {
  const markup = HEADER_ICON_MARKUP[(name as HeaderIconName)] ?? HEADER_ICON_MARKUP.globe;
  return <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{markup}</svg>;
}

export type SocialIconName = 'whatsapp' | 'facebook' | 'instagram' | 'x' | 'youtube' | 'linkedin';

// Mirrors render.py's _SOCIAL_ICONS element-for-element so the editor preview
// and the visitor render the same glyphs.
export const SOCIAL_ICON_MARKUP: Record<SocialIconName, ReactNode> = {
  whatsapp: <path d="M7.9 20A9 9 0 1 0 4 16.1L2 22Z"/>,
  facebook: <path d="M18 2h-3a5 5 0 0 0-5 5v3H7v4h3v8h4v-8h3l1-4h-4V7a1 1 0 0 1 1-1h3z"/>,
  instagram: <><rect x="2" y="2" width="20" height="20" rx="5" ry="5"/><path d="M16 11.37A4 4 0 1 1 12.63 8 4 4 0 0 1 16 11.37z"/><line x1="17.5" y1="6.5" x2="17.51" y2="6.5"/></>,
  x: <path d="M23 3a10.9 10.9 0 0 1-3.14 1.53 4.48 4.48 0 0 0-7.86 3v1A10.66 10.66 0 0 1 3 4s-4 9 5 13a11.64 11.64 0 0 1-7 2c9 5 20 0 20-11.5a4.5 4.5 0 0 0-.08-.83A7.72 7.72 0 0 0 23 3z"/>,
  youtube: <><path d="M22.54 6.42a2.78 2.78 0 0 0-1.94-2C18.88 4 12 4 12 4s-6.88 0-8.6.46a2.78 2.78 0 0 0-1.94 2A29 29 0 0 0 1 11.75a29 29 0 0 0 .46 5.33A2.78 2.78 0 0 0 3.4 19c1.72.46 8.6.46 8.6.46s6.88 0 8.6-.46a2.78 2.78 0 0 0 1.94-2 29 29 0 0 0 .46-5.25 29 29 0 0 0-.46-5.33z"/><polygon points="9.75 15.02 15.5 11.75 9.75 8.48 9.75 15.02"/></>,
  linkedin: <><path d="M16 8a6 6 0 0 1 6 6v7h-4v-7a2 2 0 0 0-2-2 2 2 0 0 0-2 2v7h-4V8h4z"/><rect x="2" y="9" width="4" height="12"/><circle cx="4" cy="4" r="2"/></>,
};
export const SOCIAL_ICON_PATHS: Record<SocialIconName, string> = {
  whatsapp: 'whatsapp', facebook: 'facebook', instagram: 'instagram', x: 'x', youtube: 'youtube', linkedin: 'linkedin',
};

export function SocialIcon({ name }: { name: string }) {
  const markup = SOCIAL_ICON_MARKUP[(name as SocialIconName)] ?? null;
  return <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{markup}</svg>;
}

export interface ThemeSpec {
  colors?: { light?: Record<string, string> };
  typography?: { family?: string; display?: string };
  shape?: { radius?: number };
  header?: ThemeChrome;
  footer?: { layout?:'split'|'stacked'; surface?:'default'|'dark'; lines?: (string|ChromeLabels)[]; links?: { label: string; href: string; labels?: ChromeLabels }[]; groups?: { title: string; title_labels?: ChromeLabels; links: { label: string; href: string; labels?: ChromeLabels }[] }[]; socials?: { icon: string; label: string; href: string }[] };
  /** ADR-020: the storefront chrome opt-in (render.py storefront_of). */
  storefront?: StorefrontSettings;
}

// What Mizan called the page a device is followed on, before it had one name (spoken.py).
const TRACK_NAMES: Record<string, string> = { 'تتبع الصيانة': 'تتبع جهازك', 'Track a repair': 'Track your device', 'Track your repair': 'Track your device' };

// Mirrors render.py's _chrome_label: the active language wins, then the other language,
// then the plain label every saved theme already carries, then the row is dropped.
export function chromeLabel(value: unknown, lang: string, limit = 40, plain = ''): string {
  const pick = (v: unknown) => (typeof v === 'string' && v.trim() ? (TRACK_NAMES[v.trim()] ?? v.trim()).slice(0, limit) : '');
  const map = value && typeof value === 'object' && !Array.isArray(value) ? (value as Record<string, unknown>) : null;
  const active = map ? pick(map[lang]) : pick(value);
  if (active) return active;
  const fallback = pick(plain);
  if (fallback) return fallback;
  return map ? pick(map[lang === 'ar' ? 'en' : 'ar']) : '';
}

// render.py _PHONE: a + or leading-0 number of at least seven digits, kept left to right in an
// Arabic line (otherwise «+201067790350» reads «201067790350+»).
const PHONE = /(?<![\w+\-./])(?:\+\(?\d|\(?0)[\d\s()\-]{5,}\d(?!\w)(?![.,]\d)/g;
export function isolatePhones(text: string): ReactNode[] {
  const out: ReactNode[] = [];
  let last = 0;
  for (const m of text.matchAll(PHONE)) {
    if ((m[0].match(/\d/g) ?? []).length < 7) continue;
    out.push(text.slice(last, m.index), <bdi key={m.index} dir="ltr">{m[0]}</bdi>);
    last = m.index! + m[0].length;
  }
  out.push(text.slice(last));
  return out.filter(x => x !== '');
}

export function linkLabel(entry: { label?: unknown; labels?: ChromeLabels } | undefined, lang: string, limit = 40): string {
  return chromeLabel(entry?.labels, lang, limit, typeof entry?.label === 'string' ? entry.label : '');
}

function cleanLinks(entries: ThemeChrome['links'], limit = 8, lang = 'ar') {
  return (entries || []).slice(0, limit)
    .map(e => ({ href: safeUrl(e?.href, 'href'), label: linkLabel(e, lang) }))
    .filter((e): e is { href: string; label: string } => !!e.href && !!e.label);
}

const FONT_STACKS: Record<string, string> = {
  'sans-serif': 'system-ui,sans-serif',
  serif: "Georgia,'Times New Roman',serif",
  monospace: 'ui-monospace,Menlo,monospace',
  'plex-arabic': "'IBM Plex Sans Arabic','IBM Plex Sans','Noto Sans Arabic',sans-serif",
  'exo': "'Exo','IBM Plex Sans Arabic','IBM Plex Sans',sans-serif",
};
const DISPLAY_STACKS: Record<string, string> = {
  'plex-arabic': FONT_STACKS['plex-arabic'],
  'exo': FONT_STACKS['exo'],
  cairo: "'Cairo','IBM Plex Sans Arabic',sans-serif",
};

const INLINE_TAG = /<\s*(\/?)\s*(mark|strong|b|em|i)\s*>|<\s*br\s*\/?\s*>/gi;
// mirrors python html.escape(quote=True): quotes and apostrophes escape too, so the
// preview matches the published page character for character
const escText = (v: string) => v.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
  .replace(/"/g, '&quot;').replace(/'/g, '&#x27;');
// Bounded inline markup in a heading: accent, bold, italic and a line break (mirrors
// render.py `_accented`). Tags with attributes, and every other tag, escape; the output is
// always balanced - an unmatched closing tag is escaped as text and anything left open is closed.
export function accentHtml(text: string): string {
  if (!text.includes('<')) return escText(text);
  let out = '', pos = 0;
  const open: string[] = [];
  for (const m of text.matchAll(INLINE_TAG)) {
    out += escText(text.slice(pos, m.index));
    pos = (m.index ?? 0) + m[0].length;
    if (!m[2]) { out += '<br>'; continue; }
    const name = m[2].toLowerCase();
    if (m[1] !== '/') { open.push(name); out += `<${name}>`; }
    else if (open.includes(name)) {
      while (open.length && open[open.length - 1] !== name) out += `</${open.pop()}>`;
      open.pop();
      out += `</${name}>`;
    } else out += escText(m[0]);
  }
  out += escText(text.slice(pos));
  while (open.length) out += `</${open.pop()}>`;
  return out;
}

export function themeStyle(theme?: ThemeSpec): CSSProperties {
  const allowed = new Set(['background', 'foreground', 'card', 'primary', 'primary-foreground', 'dark', 'dark-foreground']);
  const style: Record<string, string> = {};
  for (const [k, v] of Object.entries(theme?.colors?.light || {})) {
    if (allowed.has(k) && /^#[0-9a-fA-F]{6}$/.test(v)) style[`--${k}`] = v;
  }
  const radius = theme?.shape?.radius;
  if (typeof radius === 'number' && Number.isInteger(radius) && radius >= 0 && radius <= 64) style['--radius'] = `${radius}px`;
  const stack = FONT_STACKS[theme?.typography?.family || ''];
  if (stack) style.fontFamily = stack;
  const displayStack = DISPLAY_STACKS[theme?.typography?.display || ''];
  if (displayStack) style['--mz-font-display'] = displayStack;
  return style as CSSProperties;
}

export function ThemeHeader({ header, device, lang = 'ar' }: { header?: ThemeChrome; device?: Device; lang?: string }) {
  if (!header) return null;
  const devOver = device && device !== 'desktop' ? header[device] : undefined;
  const links = cleanLinks(header.links, 8, lang);
  const actions = cleanLinks(header.actions, 4, lang);
  const brand = chromeLabel(header.brand_labels, lang, 80, header.brand ? String(header.brand) : '');
  const logo = header.logo ? safeUrl(header.logo, 'url') : null;
  // Same fallback the server uses: site settings name it, the site name stands in otherwise.
  const logoAlt = (typeof header.logo_alt === 'string' && header.logo_alt.trim()) || (typeof brand === 'string' ? brand : '') || '';
  const searchTarget = !devOver?.hide_search && header.search_enabled && header.search_target ? safeUrl(header.search_target, 'href') : null;
  const searchPlaceholder = chromeLabel(header.search_placeholder_labels, lang, 80, String(header.search_placeholder ?? ''));
  const icons = (header.icons ?? []).slice(0, 6)
    .map(e => ({ icon: String(e?.icon ?? ''), href: safeUrl(e?.href, 'href'), label: chromeLabel(e?.labels, lang, 40, String(e?.label ?? '')), badge: e?.badge === true }))
    .filter((e): e is { icon: string; href: string; label: string; badge: boolean } => !!e.href && !!e.label && e.icon in HEADER_ICON_PATHS);
  const barLinks = devOver?.hide_bar ? [] : cleanLinks(header.bar_links, 12, lang);
  const ctaLabel = chromeLabel(header.bar_cta_labels, lang, 40, String(header.bar_cta_label ?? ''));
  const ctaHref = header.bar_cta_href ? safeUrl(header.bar_cta_href, 'href') : null;
  // The band shape carries the site navigation in the second row next to the CTA, so the
  // preview has to move the same links the server moves.
  const bandLayout = header.layout === 'band';
  const bandBarItems = bandLayout ? [...links, ...actions, ...barLinks] : barLinks;
  const rich = !!(searchTarget || icons.length || bandBarItems.length || (ctaLabel && ctaHref));
  const orderMap: Record<string, number> = {};
  if (header.element_order?.length) {
    header.element_order.forEach((tok, i) => { orderMap[tok] = i + 1; });
    for (const tok of ['brand', 'search', 'icons']) if (!(tok in orderMap)) orderMap[tok] = Object.keys(orderMap).length + 1;
  }
  const brandStyle = header.element_order?.length ? ({ '--ord-brand': orderMap.brand } as CSSProperties) : undefined;
  const searchStyle = header.element_order?.length ? ({ '--ord-search': orderMap.search } as CSSProperties) : undefined;
  const iconsStyle = header.element_order?.length ? ({ '--ord-icons': orderMap.icons } as CSSProperties) : undefined;
  if (!logo && !brand && !links.length && !actions.length && !rich) return null;
  if (!rich) {
    return (
      <header className={`mz-site-header${header?.layout==='centered'?' mz-header-centered':''}${header?.surface==='dark'?' mz-site-header-dark':''}${header?.sticky?' mz-sticky':''}`}>
        {logo && <img className="mz-site-logo" src={logo} alt={logoAlt} />}
        {brand && (!logo || header.show_brand_with_logo === true) && <span className="mz-site-brand">{brand}</span>}
        {!!links.length && <nav>{links.map((l, i) => <a key={i} href={l.href} onClick={e => e.preventDefault()}>{l.label}</a>)}</nav>}
        {!!actions.length && <div className="mz-site-actions">{actions.map((l, i) => <a key={i} href={l.href} onClick={e => e.preventDefault()}>{l.label}</a>)}</div>}
        {!!links.length && <details className="mz-header-menu">
          <summary aria-label="Menu">
            <svg className="mz-menu-open" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" aria-hidden="true"><path d="M4 6h16M4 12h16M4 18h16"/></svg>
            <svg className="mz-menu-close" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>
          </summary>
          <nav>
            {links.map((l, i) => <a key={'n'+i} href={l.href} onClick={e => e.preventDefault()}>{l.label}</a>)}
            {actions.map((l, i) => <a key={'a'+i} href={l.href} onClick={e => e.preventDefault()}>{l.label}</a>)}
          </nav>
        </details>}
      </header>
    );
  }
  return (
    <header className={`mz-site-header mz-header-rich${bandLayout?' mz-header-band':''}${header?.sticky?' mz-sticky':''}${header?.surface==='dark'?' mz-site-header-dark':''}${header?.search_style==='outline'?' mz-search-outline':''}${header?.bar_style==='plain'?' mz-bar-plain':''}${(devOver?.density ?? header?.density)==='compact'?' mz-density-compact':''}${header?.row_align?` mz-row-${header.row_align}`:''}${header?.row_gap?` mz-gap-${header.row_gap}`:''}${typeof header?.gap_px==='number'?' mz-gap-custom':''}${header?.element_order?.length?' mz-reorder':''}`} style={typeof header?.gap_px==='number'?({'--row-gap':header.gap_px+'px'} as CSSProperties):undefined}>
      <div className="mz-header-main">
        {logo && <img className="mz-site-logo" style={brandStyle} src={logo} alt={logoAlt} />}
        {brand && (!logo || header.show_brand_with_logo === true) && <span className="mz-site-brand" style={brandStyle}>{brand}</span>}
        {searchTarget && <form className="mz-header-search" style={searchStyle} role="search" action={searchTarget ?? undefined} method="get" onSubmit={e => e.preventDefault()}>
          <input type="search" name="q" placeholder={searchPlaceholder} aria-label={searchPlaceholder} />
          <button type="submit" aria-label={searchPlaceholder || 'Search'}><HeaderIcon name="search" /></button>
        </form>}
        {!!links.length && !bandLayout && <nav>{links.map((l, i) => <a key={i} href={l.href} onClick={e => e.preventDefault()}>{l.label}</a>)}</nav>}
        {!!actions.length && !bandLayout && <div className="mz-site-actions">{actions.map((l, i) => <a key={i} href={l.href} onClick={e => e.preventDefault()}>{l.label}</a>)}</div>}
        {!!icons.length && <div className="mz-header-icons" style={iconsStyle}>{icons.map((ic, i) => <a key={i} className="mz-header-icon" href={ic.href} aria-label={ic.label} title={ic.label} onClick={e => e.preventDefault()}><HeaderIcon name={ic.icon} />{ic.badge && <span className="mz-header-icon-count">2</span>}</a>)}</div>}
        {(!!links.length || !!actions.length || !!barLinks.length || (ctaLabel && ctaHref)) && <details className="mz-header-menu">
          <summary aria-label="Menu">
            <svg className="mz-menu-open" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" aria-hidden="true"><path d="M4 6h16M4 12h16M4 18h16"/></svg>
            <svg className="mz-menu-close" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>
          </summary>
          <nav>
            {links.map((l, i) => <a key={'n'+i} href={l.href} onClick={e => e.preventDefault()}>{l.label}</a>)}
            {actions.map((l, i) => <a key={'a'+i} href={l.href} onClick={e => e.preventDefault()}>{l.label}</a>)}
            {barLinks.map((l, i) => <a key={'b'+i} href={l.href} onClick={e => e.preventDefault()}>{l.label}</a>)}
            {ctaLabel && ctaHref && <a className="mz-header-cta" href={ctaHref} onClick={e => e.preventDefault()}>{ctaLabel}</a>}
          </nav>
        </details>}
      </div>
      {(!!bandBarItems.length || (ctaLabel && ctaHref)) && <div className="mz-header-bar">
        {!!bandBarItems.length && <nav>{bandBarItems.map((l, i) => <a key={i} href={l.href} onClick={e => e.preventDefault()}>{l.label}</a>)}</nav>}
        {ctaLabel && ctaHref && <a className="mz-header-cta" href={ctaHref} onClick={e => e.preventDefault()}>{ctaLabel}</a>}
      </div>}
    </header>
  );
}

export function ThemeFooter({ footer, lang = 'ar' }: { footer?: ThemeSpec['footer']; lang?: string }) {
  if (!footer) return null;
  const lines = (footer.lines || []).slice(0, 4).map(x => chromeLabel(x, lang, 120)).filter(Boolean);
  const links = cleanLinks(footer.links, 8, lang);
  const groups = (footer.groups ?? []).slice(0, 4)
    .map(g => ({ title: chromeLabel(g?.title_labels, lang, 40, String(g?.title ?? '')), links: cleanLinks(g?.links, 6, lang) }))
    .filter(g => g.title && g.links.length);
  const socials = (footer.socials ?? []).slice(0, 6)
    .map(e => ({ icon: String(e?.icon ?? ''), href: safeUrl(e?.href, 'href'), label: String(e?.label ?? '').trim().slice(0, 40) }))
    .filter((e): e is { icon: string; href: string; label: string } => !!e.href && !!e.label && e.icon in SOCIAL_ICON_PATHS);
  if (!lines.length && !links.length && !groups.length && !socials.length) return null;
  return (
    <footer className={`mz-site-footer${footer?.layout==='stacked'?' mz-footer-stacked':''}${footer?.surface==='dark'?' mz-site-footer-dark':''}`}>
      {lines.map((x, i) => <span key={i}>{isolatePhones(x)}</span>)}
      {links.map((l, i) => <a key={`l${i}`} href={l.href} onClick={e => e.preventDefault()}>{l.label}</a>)}
      {!!groups.length && <div className="mz-footer-groups">{groups.map((g, i) => (
        <div className="mz-footer-group" key={`g${i}`}>
          <span className="mz-footer-group-title">{g.title}</span>
          {g.links.map((l, j) => <a key={`gl${j}`} href={l.href} onClick={e => e.preventDefault()}>{l.label}</a>)}
        </div>
      ))}</div>}
      {!!socials.length && <div className="mz-footer-socials">{socials.map((s, i) => (
        <a key={`s${i}`} className="mz-footer-social" href={s.href} aria-label={s.label} title={s.label} onClick={e => e.preventDefault()}><SocialIcon name={s.icon} /></a>
      ))}</div>}
    </footer>
  );
}

// render.py _OWNER_COPY: the contact_form preset's old owner-facing line reads as the visitor line.
const OWNER_COPY: Record<string, 'ar' | 'en'> = {
  '<p>Visitors send a message through this form; you read every message in the Website tab.</p>': 'en',
    '<p>Visitors send a message through the form below; you read every message in the Website tab.</p>': 'en',
  '<p>يرسل الزوار رسائلهم من هذا النموذج، وتقرأ كل رسالة في تاب الموقع.</p>': 'ar',
};
export const VISITOR_CONTACT_LINE = {
  en: '<p>Send us your question or what you need, and we will get back to you soon.</p>',
  ar: '<p>ابعتلنا سؤالك أو اللي محتاجه، وهنرد عليك في أقرب وقت.</p>',
};
export function visitorCopy(html: unknown): unknown {
  return typeof html === 'string' && html.trim() in OWNER_COPY ? VISITOR_CONTACT_LINE[OWNER_COPY[html.trim()]] : html;
}

const PromoteH1 = createContext<{ id: string | null }>({ id: null });
/** render.py _first_heading_if_no_h1: the first visible heading when nothing is a level-1 heading. */
export function firstHeadingIfNoH1(tree: PageNode): string | null {
  let first: string | null = null;
  const walk = (n: PageNode): boolean => {
    if (!n || typeof n !== 'object') return false;
    const d = ((n.settings as { desktop?: Record<string, unknown> } | undefined)?.desktop ?? {}) as Record<string, unknown>;
    if (d.visible === false) return false;
    if (n.type === 'page_band') return true;
    if (n.type === 'heading') {
      if (d.level === 1) return true;
      if (first === null && typeof n.id === 'string') first = n.id;
    }
    return (n.children ?? []).some(walk);
  };
  return walk(tree) ? null : first;
}

export default function TreePreview({ tree, lang, device, theme, page }: { tree: PageNode; lang: string; device: Device; theme?: ThemeSpec;
  /** The page the tree belongs to, for the storefront chrome and the title band (ADR-020).
      `productRoute`: the page draws the product its address names (render.py route_kind "p"). */
  page?: { title?: string; path?: string | null; isHome?: boolean; languages?: string[]; categories?: { label: string; href: string }[] | null; productRoute?: boolean } }) {
  const promote = page?.productRoute ? firstHeadingIfNoH1(tree) : null;
  const body = <PromoteH1.Provider value={{ id: promote }}><NodeView node={tree} lang={lang} device={device} /></PromoteH1.Provider>;
  if (storefrontOf(theme)) return <StorefrontSite lang={lang} theme={theme!} page={page} baseStyle={themeStyle(theme)} body={body} />;
  return (
    <div className="mz-site" dir={lang.split('-')[0] === 'ar' ? 'rtl' : 'ltr'} style={{ ...themeStyle(theme), ...(usesStorefrontBlocks(tree) ? storefrontStyle(theme) : {}) }}>
      <ThemeHeader header={theme?.header} device={device} lang={lang} />
      <StorefrontPage lang={lang} theme={theme} page={page}>{body}</StorefrontPage>
      <ThemeFooter footer={theme?.footer} lang={lang} />
    </div>
  );
}

// A list variant turns the block's own lines into real list markup, mirroring render.py's
// _text_list_html: an existing list is kept, otherwise each top-level paragraph is one item.
// Inert sample copy in the page's language (mirrors render.py's _SAMPLE_COPY).
const SAMPLE_COPY = {
  ar: { recipient: 'اسم المستلم · العنوان', product: 'منتج للتجربة', product2: 'منتج تاني للتجربة', service: 'خدمة للتجربة', service2: 'خدمة تانية',
        service_desc: 'سطر عن الخدمة دي.', service2_desc: 'اللي بتشمله، بكلامك.', price: '100 ج.م', price2: '250 ج.م' },
  en: { recipient: 'Sample recipient · Sample address', product: 'Sample product', product2: 'Another sample', service: 'Sample service', service2: 'Another service',
        service_desc: 'One line about this service.', service2_desc: 'What it covers, in your own words.', price: '100 EGP', price2: '250 EGP' },
};
export function sampleCopy(lang: string, key: keyof typeof SAMPLE_COPY['en']): string {
  return SAMPLE_COPY[lang.split('-')[0] === 'ar' ? 'ar' : 'en'][key];
}

export function textListHtml(html: string, tag: 'ul' | 'ol'): string {
  const clean = sanitizeHtml(html);
  if (/<(ul|ol)[\s>]/i.test(clean)) return clean;
  const items = (clean.match(/<p[^>]*>([\s\S]*?)<\/p>/gi) || [])
    .map(p => p.replace(/^<p[^>]*>/i, '').replace(/<\/p>$/i, '').trim())
    .filter(Boolean);
  const list = items.length ? items : (clean.trim() ? [clean.trim()] : []);
  if (!list.length) return '';
  return `<${tag}>${list.map(i => `<li>${i}</li>`).join('')}</${tag}>`;
}
