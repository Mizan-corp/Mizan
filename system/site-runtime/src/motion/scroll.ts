/**
 * Photos tied to the scroll (`photo-settle`, `parallax-soft`) in browsers without scroll-driven animations: the
 * stylesheet's own numbers from `--mz-p`, 0 → 1. The others run them in CSS alone.
 */
import type { Win } from '../core';

const PHOTOS = ':is([data-mz-motion~="scroll:photo-settle"], [data-mz-motion~="scroll:parallax-soft"]) [data-mz-photo] img';
/** `photo-settle` is done this far through the screen. */
const SETTLED = 0.45;

/** How far a box has passed through the screen: 0 as its top comes in, 1 as its bottom leaves. */
export function passed(top: number, height: number, screen: number): number {
  return Math.min(1, Math.max(0, (screen - top) / (height + screen)));
}

/** Returns what starts it on the photos of the page as it is now. */
export function scrollPhotos(win: Win): () => void {
  if (win.CSS?.supports?.('animation-timeline', 'view()') || win.matchMedia('(prefers-reduced-motion: reduce)').matches) return () => {};
  const near = new Set<HTMLElement>();
  let queued = false;
  const update = (): void => {
    queued = false;
    for (const photo of near) {
      const box = (photo.closest('[data-mz-photo]') ?? photo).getBoundingClientRect();
      const p = passed(box.top, box.height, win.innerHeight);
      const settles = photo.closest('[data-mz-motion]')!.matches('[data-mz-motion~="scroll:photo-settle"]');
      photo.style.setProperty('--mz-p', (settles ? Math.min(1, p / SETTLED) : p).toFixed(4));
    }
  };
  const later = (): void => {
    if (!queued) queued = !!win.requestAnimationFrame(update);
  };
  const seen = new win.IntersectionObserver((entries) => {
    for (const { target, isIntersecting } of entries) near[isIntersecting ? 'add' : 'delete'](target as HTMLElement);
    later();
  }, { rootMargin: '10% 0px' });
  win.addEventListener('scroll', later, { passive: true });
  win.addEventListener('resize', later);
  const start = () => win.document.querySelectorAll(PHOTOS).forEach((photo) => seen.observe(photo));
  start();
  return start;
}
