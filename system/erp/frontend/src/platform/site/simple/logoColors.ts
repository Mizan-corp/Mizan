// «من ألوان شعارك»: the site colours sampled from the logo in the browser (ADR-017 D2.2).
// The strongest colour of the logo becomes the buttons' colour; a very dark shade of it the
// dark backgrounds; a pale tint of it the cards.
import type { Colors } from './simpleApi';

const hex = (r: number, g: number, b: number) => '#' + [r, g, b].map(v => Math.max(0, Math.min(255, Math.round(v))).toString(16).padStart(2, '0')).join('').toUpperCase();

function hsl(r: number, g: number, b: number): [number, number, number] {
  const R = r / 255, G = g / 255, B = b / 255;
  const max = Math.max(R, G, B), min = Math.min(R, G, B), l = (max + min) / 2;
  if (max === min) return [0, 0, l];
  const d = max - min, s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
  const h = max === R ? (G - B) / d + (G < B ? 6 : 0) : max === G ? (B - R) / d + 2 : (R - G) / d + 4;
  return [h * 60, s, l];
}

const mix = (c: [number, number, number], to: number, amount: number) => c.map(v => v + (to - v) * amount) as [number, number, number];

/** RGBA pixels → the site colours, or null when the logo has no real colour (black, white, grey). */
export function colorsFromPixels(data: ArrayLike<number>): Colors | null {
  const buckets = new Map<number, { n: number; r: number; g: number; b: number; s: number }>();
  for (let i = 0; i + 3 < data.length; i += 4) {
    const r = data[i], g = data[i + 1], b = data[i + 2], a = data[i + 3];
    if (a < 200) continue;
    const [h, s, l] = hsl(r, g, b);
    if (s < 0.28 || l < 0.12 || l > 0.9) continue;
    const key = (Math.round(h / 20) % 18) * 3 + (l < 0.3 ? 0 : l < 0.6 ? 1 : 2);
    const e = buckets.get(key) ?? { n: 0, r: 0, g: 0, b: 0, s: 0 };
    e.n += 1; e.r += r; e.g += g; e.b += b; e.s += s;
    buckets.set(key, e);
  }
  let best: { n: number; r: number; g: number; b: number; s: number } | null = null;
  for (const e of buckets.values()) if (!best || e.n * (e.s / e.n) > best.n * (best.s / best.n)) best = e;
  if (!best || best.n < 3) return null;
  let p: [number, number, number] = [best.r / best.n, best.g / best.n, best.b / best.n];
  // A very light brand colour cannot carry white button text: darken it until it can.
  for (let i = 0; i < 6 && hsl(...p)[2] > 0.55; i++) p = mix(p, 0, 0.15);
  const dark = mix(p, 0, 0.8), card = mix(p, 255, 0.92);
  return { primary: hex(...p), dark: hex(...dark), background: '#FFFFFF', card: hex(...card), foreground: hex(...mix(p, 0, 0.85)) };
}

/** Draw the picture small and read its colours. Same-origin uploads and local files only;
    a picture the browser will not let us read gives null and the owner picks a palette. */
export async function colorsFromImage(src: string): Promise<Colors | null> {
  if (typeof document === 'undefined') return null;
  const img = new Image();
  img.decoding = 'async';
  const loaded = new Promise<boolean>(resolve => { img.onload = () => resolve(true); img.onerror = () => resolve(false); });
  img.src = src;
  if (!await loaded) return null;
  const size = 64, canvas = document.createElement('canvas');
  canvas.width = size; canvas.height = size;
  const ctx = canvas.getContext('2d');
  if (!ctx) return null;
  try {
    ctx.drawImage(img, 0, 0, size, size);
    return colorsFromPixels(ctx.getImageData(0, 0, size, size).data);
  } catch { return null; /* tainted canvas */ }
}
