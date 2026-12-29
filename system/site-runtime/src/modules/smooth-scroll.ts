/**
 * A mouse wheel or trackpad moves the page smoothly, at allwirya.live's pace (ADR-021 D9, PLAN M1-18), by a pinned Lenis.
 *
 * - The page names the module where the theme asks for it and the page isn't a form, and core loads it only for a mouse or
 *   trackpad without reduced motion. Touch, the keys and the scrollbar stay the browser's own.
 * - What scrolls inside the page keeps its own wheel: a drawer, a dialog, a text box, a list.
 * - Back to top and a jump within the page glide (`runtime.glide`).
 *
 * Without this module the browser scrolls.
 */
/*! Lenis 1.3.27, MIT License, Copyright (c) 2024 darkroom.engineering */
import Lenis from 'lenis';

import type { Win } from '../core';
import type { Runtime } from '../runtime';

const PACE = 0.11; // of what is left to go, in each frame
const JUMP_MS = 900;
const JUMP_FRAMES = 6; // Firefox jumps a little after the press
const ITS_OWN = 'textarea,select,dialog,[data-lenis-prevent]';

export function init(runtime: Runtime): void {
  const { root } = runtime;
  const win = root.ownerDocument.defaultView as Win;
  let lenis: Lenis | null = null;

  /** The page stays where it now is, whatever was moving it, and is measured again: the next page is another height. */
  const settle = () => {
    lenis?.stop();
    lenis?.start();
    lenis?.resize();
  };
  const glide = (top: number, ms: number) => {
    settle();
    lenis?.scrollTo(top, { duration: ms / 1000, easing: (t) => (t < 1 ? 1 - 2 ** (-10 * t) : 1) });
  };
  const start = () => {
    const named = (root.dataset.mzRuntime ?? '').split(' ').includes('smooth-scroll');
    if (!named) {
      lenis?.destroy();
      lenis = null;
      delete runtime.glide;
    } else if (lenis) {
      settle();
    } else {
      lenis = new Lenis({ autoRaf: true, lerp: PACE, allowNestedScroll: true, prevent: (node) => Boolean(node.closest?.(ITS_OWN)) });
      runtime.glide = glide;
    }
  };
  start();
  runtime.on('page', start);
  runtime.on('overlay-opened', settle);
  win.addEventListener('popstate', settle);
  win.addEventListener('keydown', () => { if (lenis?.isScrolling === 'smooth') settle(); });

  // A jump within the page: the browser goes there first (its history, focus and the header's height are right), and before
  // that is drawn the page is put back and glides. The keyboard's own jumps stay at once.
  win.addEventListener('click', (event) => {
    const link = (event.target as Element | null)?.closest?.<HTMLAnchorElement>('a[href*="#"]');
    if (!lenis || !link || event.defaultPrevented || event.button !== 0 || event.detail === 0) return;
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    if (link.href.split('#')[0] !== win.location.href.split('#')[0]) return;
    settle();
    const from = win.scrollY;
    let frames = 0;
    const watch = () => {
      const to = win.scrollY;
      if (!lenis || lenis.isScrolling === 'smooth') return;
      if (to === from) {
        if (++frames < JUMP_FRAMES) win.requestAnimationFrame(watch);
        return;
      }
      win.scrollTo({ top: from, behavior: 'instant' });
      glide(to, JUMP_MS);
    };
    win.requestAnimationFrame(watch);
  });
}
