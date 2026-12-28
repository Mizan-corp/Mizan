/**
 * What follows a mouse or trackpad (allwirya.live's values): a light on a card, a slight tilt, a pull on a
 * button. One listener; the stylesheet draws them from the variables this writes.
 */
import type { Win } from '../core';

const ON: Record<string, string> = {
  spotlight: '[data-mz-motion~="pointer:spotlight"] [data-mz-items] > *',
  tilt: '[data-mz-motion~="pointer:tilt"] :is([data-mz-items] > *, .mz-panel)',
  magnetic: '[data-mz-motion~="pointer:magnetic"] :is(.mz-link--primary, .mz-link--whatsapp)',
};
const VARIABLES = ['--mz-rx', '--mz-ry', '--mz-tx', '--mz-ty'];

export function pointer(win: Win): void {
  const doc = win.document;
  if (!doc.querySelector('[data-mz-motion*="pointer:"]:not([data-mz-motion~="pointer:none"])')) return;
  if (!win.matchMedia('(hover: hover) and (pointer: fine)').matches || win.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  let last: PointerEvent | null = null;
  let queued = false;
  const moved = new Set<HTMLElement>();
  const rest = (element: HTMLElement): void => {
    VARIABLES.forEach((name) => element.style.removeProperty(name));
    moved.delete(element);
  };
  const apply = (): void => {
    queued = false;
    if (!last) return;
    const { clientX, clientY } = last;
    const under = last.target as Element | null;
    const [spot, tilt, magnet] = ['spotlight', 'tilt', 'magnetic'].map((name) => under?.closest?.<HTMLElement>(ON[name]!) ?? null);
    for (const element of [...moved]) if (element !== tilt && element !== magnet) rest(element);
    const at = (element: HTMLElement): [number, number, DOMRect] => {
      const box = element.getBoundingClientRect();
      return [clientX - box.left, clientY - box.top, box];
    };
    if (spot) {
      const [x, y] = at(spot);
      spot.style.setProperty('--mz-x', `${x}px`);
      spot.style.setProperty('--mz-y', `${y}px`);
    }
    if (tilt) {
      const [x, y, box] = at(tilt);
      tilt.style.setProperty('--mz-rx', `${((0.5 - y / box.height) * 4).toFixed(2)}deg`);
      tilt.style.setProperty('--mz-ry', `${((x / box.width - 0.5) * 5).toFixed(2)}deg`);
      moved.add(tilt);
    }
    if (magnet) {
      const [x, y, box] = at(magnet);
      magnet.style.setProperty('--mz-tx', `${((x - box.width / 2) * 0.18).toFixed(1)}px`);
      magnet.style.setProperty('--mz-ty', `${((y - box.height / 2) * 0.3).toFixed(1)}px`);
      moved.add(magnet);
    }
  };
  doc.addEventListener('pointermove', (event) => {
    last = event;
    if (!queued) queued = !!win.requestAnimationFrame(apply);
  }, { passive: true });
  doc.documentElement.addEventListener('pointerleave', () => {
    last = null;
    [...moved].forEach(rest);
  });
}
