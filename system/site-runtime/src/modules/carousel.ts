/**
 * The arrows of a list that scrolls sideways (`[data-mz-carousel]` around a `[data-mz-track]` list and its
 * `[data-mz-go]` buttons, `_partials/strip.html`). Swiping, the wheel and the keyboard work without it. An arrow
 * moves most of a screenful the way the page reads and is off at its end; where everything fits both are.
 */
import type { Runtime } from '../runtime';

const EDGE_PX = 4;

export function init(runtime: Runtime): void {
  const doc = runtime.root.ownerDocument;
  const win = doc.defaultView as (Window & typeof globalThis) | null;
  if (!win) return;
  const known = new WeakSet<Element>();
  const start = (strip: HTMLElement) => {
    if (known.has(strip)) return;
    known.add(strip);
    const track = strip.querySelector<HTMLElement>('[data-mz-track]');
    const arrows = [...strip.querySelectorAll<HTMLButtonElement>('[data-mz-go]')];
    if (!track || !arrows.length) return;
    const update = () => {
      const most = track.scrollWidth - track.clientWidth;
      const at = Math.abs(track.scrollLeft); // a page read from the right scrolls into negative numbers
      for (const arrow of arrows) arrow.disabled = arrow.dataset.mzGo === '-1' ? at <= EDGE_PX : most - at <= EDGE_PX;
    };
    for (const arrow of arrows) {
      arrow.addEventListener('click', () => {
        const way = Number(arrow.dataset.mzGo) * (win.getComputedStyle(track).direction === 'rtl' ? -1 : 1);
        const still = win.matchMedia('(prefers-reduced-motion: reduce)').matches;
        track.scrollBy({ left: way * track.clientWidth * 0.8, behavior: still ? 'auto' : 'smooth' });
      });
    }
    track.addEventListener('scroll', update, { passive: true });
    if (typeof win.ResizeObserver === 'function') {
      const sizes = new win.ResizeObserver(update);
      for (const box of [track, ...track.children]) sizes.observe(box); // its cards, too: they grow as the page loads
    }
    update();
  };
  const all = () => doc.querySelectorAll<HTMLElement>('[data-mz-carousel]').forEach(start);
  all();
  runtime.on('page', all);
}
