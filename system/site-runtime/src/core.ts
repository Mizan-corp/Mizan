/**
 * The runtime's core (ADR-021 D10): boot, the module loader, events, haptics and the page-state
 * attributes on <html>. Every page that runs the runtime loads it; it loads the rest.
 *
 * Progressive enhancement: the page works without any of this. Links are links and forms post;
 * a module only upgrades what is already there.
 */
import type { Runtime, RuntimeModule } from './runtime';

const NAME = /^[a-z][a-z0-9-]*$/;

/** A page's window, with the constructors it carries (ResizeObserver, CustomEvent). */
export type Win = Window & typeof globalThis;

/**
 * The modules a page asks for: every name in a `data-mz-runtime` attribute that this build holds.
 * The page lists its sections' modules on <html>; an element may also name its own (the product
 * page's share button). Core itself is already running.
 */
export function wanted(doc: Document, built: readonly string[]): string[] {
  const names = new Set<string>();
  for (const element of doc.querySelectorAll('[data-mz-runtime]')) {
    for (const name of (element.getAttribute('data-mz-runtime') ?? '').split(/\s+/)) {
      if (name !== 'core' && NAME.test(name) && built.includes(name)) names.add(name);
    }
  }
  return [...names].sort();
}

/** `mz:<name>` events on the document: how modules tell each other, and the page, what happened. */
export function events(doc: Document): Pick<Runtime, 'emit' | 'on'> {
  return {
    emit(name, detail) {
      doc.dispatchEvent(new CustomEvent(`mz:${name}`, { detail }));
    },
    on(name, listener) {
      const handler = (event: Event) => listener((event as CustomEvent).detail);
      doc.addEventListener(`mz:${name}`, handler);
      return () => doc.removeEventListener(`mz:${name}`, handler);
    },
  };
}

/** An 8 ms vibration, only where the pointer is a finger and the browser can vibrate. */
export function haptics(win: Win): (ms?: number) => void {
  const coarse = typeof win.matchMedia === 'function' ? win.matchMedia('(pointer: coarse)') : null;
  return (ms = 8) => {
    if (coarse?.matches && typeof win.navigator.vibrate === 'function') win.navigator.vibrate(ms);
  };
}

/**
 * The page-state attributes CSS reads on <html> (allwirya.live's rules): `data-scrolled` past
 * 8 px, `data-long` on a page taller than 2.5 screens, `data-far` past 1.5 screens on a page taller
 * than 3. Kept current on scroll, resize and when the page grows; returns the update itself.
 */
export function pageState(win: Win): () => void {
  const root = win.document.documentElement;
  let queued = false;
  const update = () => {
    queued = false;
    const y = win.scrollY;
    const screen = win.innerHeight;
    const page = root.scrollHeight;
    root.toggleAttribute('data-scrolled', y > 8);
    root.toggleAttribute('data-long', page > 2.5 * screen);
    root.toggleAttribute('data-far', page > 3 * screen && y > 1.5 * screen);
  };
  const queue = () => {
    if (queued) return;
    queued = true;
    if (typeof win.requestAnimationFrame === 'function') win.requestAnimationFrame(update);
    else win.setTimeout(update, 16);
  };
  win.addEventListener('scroll', queue, { passive: true });
  win.addEventListener('resize', queue, { passive: true });
  if (typeof win.ResizeObserver === 'function') new win.ResizeObserver(queue).observe(root);
  update();
  return update;
}

/**
 * `data-down` on <html> while the visitor is on the way down the page, past its first 64 px: the
 * phone's top bar leaves then, and is back as soon as they turn (allwirya.live's rule). A move of
 * 8 px or less is not a turn.
 */
export function scrollDirection(win: Win): () => void {
  const root = win.document.documentElement;
  let last = win.scrollY;
  let queued = false;
  const update = () => {
    queued = false;
    const y = win.scrollY;
    const moved = y - last;
    if (y < 64 || moved < -8) root.removeAttribute('data-down');
    else if (moved > 8) root.setAttribute('data-down', '');
    if (y < 64 || Math.abs(moved) > 8) last = y;
  };
  win.addEventListener('scroll', () => {
    if (queued) return;
    queued = true;
    if (typeof win.requestAnimationFrame === 'function') win.requestAnimationFrame(update);
    else win.setTimeout(update, 16);
  }, { passive: true });
  return update;
}

/**
 * `[data-mz-back]`, a link to the page above this one: the browser's own back when the visitor came
 * here from a page of this site, so they land where they were; otherwise the link.
 */
export function backLinks(win: Win): void {
  const doc = win.document;
  doc.addEventListener('click', (event) => {
    if (event.defaultPrevented || event.button !== 0) return;
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    if (!(event.target as Element | null)?.closest?.('[data-mz-back]')) return;
    if (win.history.length < 2 || !doc.referrer || new URL(doc.referrer).origin !== win.location.origin) return;
    event.preventDefault();
    win.history.back();
  });
}

const TOP_MS = 1100;

/**
 * `[data-mz-top]`: up to the top of the page in 1.1 s, slowing down as it arrives, and the page's
 * content focused for a keyboard. At once with reduced motion or in a theme without any; the visitor's
 * own wheel, touch or key stops it.
 */
export function backToTop(win: Win): void {
  const doc = win.document;
  doc.addEventListener('click', (event) => {
    if (event.defaultPrevented || event.button !== 0) return;
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    if (!(event.target as Element | null)?.closest?.('[data-mz-top]')) return;
    event.preventDefault();
    doc.getElementById('mz-main')?.focus({ preventScroll: true });
    const still = win.matchMedia?.('(prefers-reduced-motion: reduce)').matches
      || win.getComputedStyle(doc.documentElement).getPropertyValue('--mz-motion').trim() === '0';
    if (still || typeof win.requestAnimationFrame !== 'function') {
      win.scrollTo(0, 0);
      return;
    }
    const from = win.scrollY;
    const start = win.performance.now();
    let stopped = false;
    const stop = () => { stopped = true; };
    const own = ['wheel', 'touchstart', 'keydown'] as const;
    own.forEach((name) => win.addEventListener(name, stop, { passive: true, once: true }));
    const step = (now: number) => {
      const t = Math.min(1, Math.max(0, now - start) / TOP_MS);
      if (!stopped) win.scrollTo(0, Math.round(from * 2 ** (-10 * t) * (t < 1 ? 1 : 0)));
      if (!stopped && t < 1) win.requestAnimationFrame(step);
      else own.forEach((name) => win.removeEventListener(name, stop));
    };
    win.requestAnimationFrame(step);
  });
}

/**
 * Which way a navigation goes, on <html> as `data-nav`, for the page transitions (PLAN M1-17): a
 * link's own `data-nav` (`tab`, `back`), else `forward` for a plain click on a link within the
 * site; `back` on the browser's back button.
 */
export function navIntent(win: Win): void {
  const root = win.document.documentElement;
  win.document.addEventListener('click', (event) => {
    if (event.defaultPrevented || event.button !== 0) return;
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const link = (event.target as Element | null)?.closest?.('a[href]') as HTMLAnchorElement | null;
    if (!link || link.hasAttribute('download')) return;
    if (link.target && link.target !== '_self') return;
    if (link.origin !== win.location.origin) return;
    root.setAttribute('data-nav', link.dataset.nav || 'forward');
  });
  win.addEventListener('popstate', () => root.setAttribute('data-nav', 'back'));
}

type Importer = (url: string) => Promise<unknown>;

/**
 * Imports each named module from beside core (`base` is core's own address) and starts it. One
 * module that fails to load or start is reported and leaves the others running.
 */
export async function load(names: readonly string[], base: string, runtime: Runtime,
                           importer: Importer = (url) => import(url)): Promise<void> {
  await Promise.all(names.map(async (name) => {
    try {
      const module = (await importer(new URL(`./${name}.js`, base).href)) as Partial<RuntimeModule>;
      await module.init?.(runtime);
    } catch (error) {
      console.error(`mz: the ${name} module did not start`, error);
    }
  }));
}

/**
 * Starts the runtime once per page: marks <html> with `data-mz-js`, keeps the page-state
 * attributes and the back links, vibrates on taps of `[data-mz-haptic]`, loads the modules the page names, then
 * emits `mz:ready`. Returns null when the page already runs it.
 */
export function boot(win: Win, base: string, built: readonly string[],
                     importer?: Importer): Runtime | null {
  const root = win.document.documentElement;
  if (root.hasAttribute('data-mz-js')) return null;
  root.setAttribute('data-mz-js', '');
  const runtime: Runtime = { root, ...events(win.document), haptic: haptics(win) };
  pageState(win);
  scrollDirection(win);
  navIntent(win);
  backLinks(win);
  backToTop(win);
  win.document.addEventListener('click', (event) => {
    if ((event.target as Element | null)?.closest?.('[data-mz-haptic]')) runtime.haptic();
  });
  void load(wanted(win.document, built), base, runtime, importer).then(() => runtime.emit('ready'));
  return runtime;
}
