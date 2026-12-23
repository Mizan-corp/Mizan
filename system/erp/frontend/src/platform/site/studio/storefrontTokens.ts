// Storefront theme tokens derived from the owner's colours (ADR-020 D2). Mirrors
// system/core/backend/app/platform/site/tokens.py step for step, including Python's
// round-half-to-even, so the canvas and the public page get the same hex values.
// storefrontParity.test.tsx checks both against tests/fixtures/storefront_chrome/parity.json.
export const DEFAULTS: Record<string, string> = {
  background: '#FAF6F0', foreground: '#262321', card: '#FFFFFF', primary: '#651E2C',
  'primary-foreground': '#FAF6F0', dark: '#20303C', 'dark-foreground': '#F3EEE4',
};
const WHITE = '#FFFFFF', NEAR_BLACK = '#111111', BLACK = '#000000';
const TEXT = 4.5, UI = 3.0;
const HEX = /^#[0-9a-fA-F]{6}$/;

/** Python's round(): halves go to the even neighbour. */
function pyRound(x: number): number {
  const f = Math.floor(x), d = x - f;
  if (Math.abs(d - 0.5) < 1e-9) return f % 2 === 0 ? f : f + 1;
  return Math.round(x);
}
const rgb = (h: string) => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16));
const toHex = (v: number[]) => '#' + v.map(x => Math.max(0, Math.min(255, pyRound(x))).toString(16).toUpperCase().padStart(2, '0')).join('');
export function luminance(h: string): number {
  const [r, g, b] = rgb(h).map(c => { const s = c / 255; return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4; });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
export function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}
export function mix(a: string, b: string, weightB: number): string {
  const ra = rgb(a), rb = rgb(b);
  return toHex(ra.map((x, i) => x + (rb[i] - x) * weightB));
}
function onColour(bg: string): string {
  return contrast(WHITE, bg) >= contrast(NEAR_BLACK, bg) ? WHITE : NEAR_BLACK;
}
function onText(bg: string): string {
  const choice = onColour(bg);
  if (contrast(choice, bg) >= TEXT) return choice;
  return contrast(WHITE, bg) >= contrast(BLACK, bg) ? WHITE : BLACK;
}
function towardContrast(colour: string, against: string[], ratio: number): string {
  const target = luminance(against[0]) > 0.18 ? BLACK : WHITE;
  for (let step = 0; step < 21; step++) {
    const candidate = mix(colour, target, step * 0.05);
    if (against.every(s => contrast(candidate, s) >= ratio)) return candidate;
  }
  return target;
}
function quietest(strong: string, surface: string, others: string[], ratio: number, start: number): string {
  let weight = start;
  while (weight > 0) {
    const candidate = mix(strong, surface, weight);
    if ([surface, ...others].every(s => contrast(candidate, s) >= ratio)) return candidate;
    weight = Math.round((weight - 0.02) * 100) / 100;
  }
  return strong;
}
export function palette(colors?: Record<string, unknown>): Record<string, string> {
  const out = { ...DEFAULTS };
  for (const [k, v] of Object.entries(colors ?? {})) if (k in DEFAULTS && typeof v === 'string' && HEX.test(v)) out[k] = v.toUpperCase();
  return out;
}
export function deriveTokens(colors?: Record<string, unknown>, radius?: unknown): Record<string, string> {
  const p = palette(colors);
  const { primary, card, background, dark, foreground: fg } = p;
  const darkFg = p['dark-foreground'];
  const onPrimary = onText(primary);
  const hover = mix(primary, luminance(onPrimary) > 0.5 ? BLACK : WHITE, 0.12);
  const t: Record<string, string> = {
    '--sf-primary': primary,
    '--sf-on-primary': onPrimary,
    '--sf-primary-hover': hover,
    '--sf-link': towardContrast(primary, [card, background], TEXT),
    '--sf-primary-soft': mix(card, primary, 0.12),
    '--sf-primary-on-dark': towardContrast(primary, [dark], TEXT),
    '--sf-dark': dark,
    '--sf-on-dark': contrast(darkFg, dark) >= TEXT ? darkFg : onText(dark),
    '--sf-dark-raised': mix(dark, luminance(dark) < 0.18 ? WHITE : BLACK, 0.07),
    '--sf-background': background,
    '--sf-card': card,
    '--sf-foreground': contrast(fg, card) >= TEXT && contrast(fg, background) >= TEXT ? fg : onText(card),
  };
  t['--sf-on-dark-muted'] = quietest(t['--sf-on-dark'], dark, [], TEXT, 0.4);
  t['--sf-muted'] = quietest(t['--sf-foreground'], card, [background], TEXT, 0.6);
  t['--sf-line'] = mix(card, t['--sf-foreground'], 0.14);
  t['--sf-line-strong'] = quietest(t['--sf-foreground'], card, [], UI, 0.8);
  const r = typeof radius === 'number' && Number.isInteger(radius) && radius >= 0 && radius <= 64 ? radius : 12;
  t['--sf-radius'] = `${r}px`;
  t['--sf-radius-s'] = `${pyRound(r * 0.7)}px`;
  return t;
}
