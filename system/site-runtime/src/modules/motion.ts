/**
 * What moves in a page's sections (ADR-021 D9): entrances, photos tied to the scroll, and what follows the
 * pointer. The server says what each section plays (`data-mz-motion`), `sections/_motion.css` how it looks.
 * With reduced motion, or without this module, everything is simply there.
 */
import type { Win } from '../core';
import { entrances } from '../motion/enter';
import { pointer } from '../motion/pointer';
import { scrollPhotos } from '../motion/scroll';
import type { Runtime } from '../runtime';

export function init(runtime: Runtime): void {
  const win = runtime.root.ownerDocument.defaultView as Win;
  const nextPage = [entrances(win), scrollPhotos(win)];
  pointer(win);
  runtime.on('page', () => nextPage.forEach((start) => start()));
}
