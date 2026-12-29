/**
 * Entrances (ADR-021 D9): what is still below the fold when the visitor starts scrolling comes in once, as it
 * comes into view. allwirya.live's rule and values.
 *
 * Nothing is hidden before that first scroll, so a page that is never scrolled (a print, a whole-page capture,
 * a reader) shows everything. What has played is left exactly as the server sent it.
 */
import type { Win } from '../core';

const ITEMS = '[data-mz-items]';
const TITLE = '.mz-title, .mz-hero-title, .mz-cta-title';
/** Between two items that come in together, and at most this many steps of it. */
const STEP = 80;
const STEPS = 6;
/** Between two lines of a headline. */
const LINE = 90;
const LONGEST = 1000;

/** `entrance:rise stagger:items` → { entrance: 'rise', stagger: 'items' } */
export function slots(section: Element): Record<string, string> {
  const out: Record<string, string> = {};
  for (const token of (section.getAttribute('data-mz-motion') ?? '').split(/\s+/)) {
    const [slot, preset] = token.split(':');
    if (slot && preset) out[slot] = preset;
  }
  return out;
}

/**
 * What comes in by itself: each block of the section's content, and with `stagger:items` each item of its lists
 * instead of the block that holds them. A list that scrolls sideways comes in whole, or what is still to the
 * side would stay hidden until it is swiped to.
 */
export function blocks(section: Element, items: boolean): HTMLElement[] {
  const out: HTMLElement[] = [];
  const take = (element: Element): void => {
    if (items && element.matches(ITEMS) && element.scrollWidth <= element.clientWidth + 1) out.push(...([...element.children] as HTMLElement[]));
    else if (items && !element.matches(ITEMS) && element.querySelector(ITEMS)) [...element.children].forEach(take);
    else out.push(element as HTMLElement);
  };
  for (const wrap of section.querySelectorAll('.mz-wrap')) {
    if (items && wrap.matches(ITEMS)) take(wrap);
    else [...wrap.children].forEach(take);
  }
  return out;
}

/** Each word of a headline in its own mask; returns what puts the headline back as it was. */
export function mask(title: HTMLElement): () => void {
  const doc = title.ownerDocument;
  const before = [...title.childNodes];
  const copy = title.cloneNode(true);
  const walker = doc.createTreeWalker(copy, 4 /* text */);
  const texts: Text[] = [];
  while (walker.nextNode()) texts.push(walker.currentNode as Text);
  for (const text of texts) {
    const masked = text.data.split(/(\s+)/).filter(Boolean).map((piece) => {
      if (!piece.trim()) return doc.createTextNode(piece);
      const word = doc.createElement('span');
      const inner = doc.createElement('span');
      word.className = 'mz-rw';
      inner.textContent = piece;
      word.append(inner);
      return word;
    });
    text.replaceWith(...masked);
  }
  title.replaceChildren(...copy.childNodes);
  return () => title.replaceChildren(...before);
}

/** Words that share a line share a delay; returns the last line's. */
function lines(title: HTMLElement): number {
  let line = -1;
  let last = Number.NEGATIVE_INFINITY;
  const words = [...title.querySelectorAll<HTMLElement>('.mz-rw')].map((word) => [word, word.offsetTop] as const);
  for (const [word, top] of words) {
    if (top > last + 4) {
      line += 1;
      last = top;
    }
    word.style.setProperty('--mz-delay', `${line * LINE}ms`);
  }
  return Math.max(0, line) * LINE;
}

type Waiting = { element: HTMLElement; preset: string; undo?: () => void; lasts: number };

/** Returns what makes another page, put in place of this one (`nav`), wait for its own first scroll. */
export function entrances(win: Win): () => void {
  const doc = win.document;

  const settle = ({ element, undo }: Waiting): void => {
    element.removeAttribute('data-mz-enter');
    element.removeAttribute('data-mz-armed');
    element.style.removeProperty('--mz-delay');
    if (!element.getAttribute('style')) element.removeAttribute('style');
    undo?.();
  };

  const play = (waiting: Waiting, delay: number): void => {
    const { element, lasts } = waiting;
    if (delay) element.style.setProperty('--mz-delay', `${delay}ms`);
    element.removeAttribute('data-mz-armed');
    win.setTimeout(() => settle(waiting), delay + lasts + 60);
  };

  const armed = new WeakSet<Element>(); // a page come back to has played what it had
  const arm = (): void => {
    const page = doc.querySelector('main') ?? doc.body;
    if (armed.has(page)) return;
    armed.add(page);
    if (win.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const fold = win.innerHeight * 1.05;
    const waiting = new Map<Element, Waiting>();
    const wait = (element: HTMLElement, preset: string): void => {
      waiting.set(element, { element, preset, lasts: LONGEST });
    };
    for (const section of doc.querySelectorAll('[data-mz-motion*="entrance:"]')) {
      const { entrance, stagger } = slots(section);
      if (!entrance || entrance === 'none') continue;
      for (const block of blocks(section, stagger === 'items')) {
        const title = entrance === 'line-reveal' ? block.querySelector<HTMLElement>(TITLE) : null;
        const element = title ?? block;
        // Below the fold, on the page (a part another screen size hides has no box), and not in use.
        if (element.getBoundingClientRect().top < fold || !element.getClientRects().length || element.contains(doc.activeElement)) continue;
        wait(element, title || entrance !== 'line-reveal' ? entrance : 'rise');
      }
    }
    if (!waiting.size) return;
    const headlines = [...waiting.values()].filter((w) => w.preset === 'line-reveal');
    for (const w of headlines) w.undo = mask(w.element);
    for (const w of headlines) w.lasts += lines(w.element);

    // A headline waits until it is a little further in, as on allwirya.live.
    for (const [margin, group] of [['-12%', headlines], ['-8%', [...waiting.values()].filter((w) => !headlines.includes(w))]] as const) {
      const seen = new win.IntersectionObserver((entries) => {
        const row = new Map<Element | null, number>();
        for (const { target, isIntersecting, boundingClientRect } of entries) {
          const found = waiting.get(target);
          if (!isIntersecting || !found) continue;
          seen.unobserve(target);
          if (boundingClientRect.bottom <= 0) {
            settle(found);
            continue;
          }
          const parent = target.parentElement?.matches(ITEMS) ? target.parentElement : null;
          const step = parent ? row.get(parent) ?? 0 : 0;
          row.set(parent, step + 1);
          play(found, Math.min(step, STEPS) * STEP);
        }
        // Upwards without end: a fast scroll takes a block from under the screen to over it between two frames.
      }, { rootMargin: `9999999px 0px ${margin} 0px` });
      for (const { element, preset } of group) {
        element.setAttribute('data-mz-enter', preset);
        element.setAttribute('data-mz-armed', '');
        seen.observe(element);
      }
    }
  };

  const once = () => win.addEventListener('scroll', arm, { passive: true, once: true });
  once();
  return () => {
    win.removeEventListener('scroll', arm);
    // The next frame: putting the page at its top is a scroll too, but not the visitor's.
    win.requestAnimationFrame(once);
  };
}
