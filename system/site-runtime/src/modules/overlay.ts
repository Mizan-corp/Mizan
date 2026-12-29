/**
 * Everything that opens over the page (ADR-021 D9, PLAN M1-16): one manager for the presets
 * `side-drawer`, `bottom-sheet`, `full-screen`, `menu-stagger`, `lightbox`, `dropdown` and the toasts.
 *
 * An overlay is `<dialog data-mz-overlay="<preset>" id>`, drawn closed by the server
 * (`sections/_partials/overlay.html`). `[data-mz-open="<id>"]` opens it and `[data-mz-close]` inside
 * closes it, as do Escape and a tap beside it. Opened as a modal dialog, it leaves the page behind it
 * inert and keeps the focus. On phones each open overlay is a history entry, so the back button closes
 * the top one. `data-open` is the open state the styles animate, both ways.
 *
 * A `dropdown` is not modal: it is a `hidden` element beside its opener.
 *
 * Other modules speak to it through events: `open-overlay` and `close-overlay` with `{ id }`, and
 * `toast`; it answers with `overlay-opened` and `overlay-closed`.
 */
import type { Runtime } from '../runtime';
import { settled } from '../settled';
import { toasts, type Toast } from '../toasts';

interface Layer {
  el: HTMLDialogElement;
  opener: HTMLElement | null;
  /** It has a history entry of its own. */
  entry: boolean;
}

const PHONE = '(max-width: 767.98px)';
const TOUCH = '(pointer: coarse)';
const MOST_STEPS = 10; // a longer list's last items all come in together

export function init(runtime: Runtime): void {
  const { root } = runtime;
  const doc = root.ownerDocument;
  const view = doc.defaultView as (Window & typeof globalThis) | null;
  // Without <dialog> the openers stay links and the overlay shows as the page's `:target`.
  if (!view || typeof view.HTMLDialogElement?.prototype.showModal !== 'function') return;
  const win = view;

  const layers: Layer[] = [];
  let menu: { el: HTMLElement; opener: HTMLElement | null } | null = null;
  let pressedOn: EventTarget | null = null;
  const matches = (query: string) => typeof win.matchMedia === 'function' && win.matchMedia(query).matches;
  // Where CSS can keep a closed dialog on screen until it has left, close() comes first.
  const leavesInCss = Boolean(win.CSS?.supports?.('overlay', 'auto') && win.CSS.supports('transition-behavior', 'allow-discrete'));
  const top = () => layers[layers.length - 1]?.el ?? null;
  const messages = toasts(win, top);

  /** The overlays the current history entry holds open. */
  const held = (): string[] => {
    const ids = win.history.state?.mzOverlays;
    return Array.isArray(ids) ? ids : [];
  };
  const find = (id: unknown) => {
    const el = typeof id === 'string' && id ? doc.getElementById(id) : null;
    return el?.hasAttribute('data-mz-overlay') ? el : null;
  };
  const expanded = (opener: HTMLElement | null, open: boolean) => opener?.setAttribute('aria-expanded', String(open));

  // ---- Modal overlays -------------------------------------------------------------------------

  function open(el: HTMLDialogElement, opener: HTMLElement | null, entry = false): void {
    if (layers.some((layer) => layer.el === el)) return;
    shutMenu();
    const { mzOverlay, mzPhone } = el.dataset;
    el.dataset.mzAs = (matches(PHONE) && mzPhone) || mzOverlay;
    el.querySelectorAll<HTMLElement>('[data-mz-item]').forEach((item, i) => {
      item.style.setProperty('--mz-i', String(Math.min(i, MOST_STEPS)));
    });
    if (!el.open) el.showModal();
    void el.offsetWidth; // paints the closed state first, so the way in is animated
    el.setAttribute('data-open', '');
    expanded(opener, true);
    layers.push({ el, opener, entry });
    lock();
    if (!entry && (matches(PHONE) || matches(TOUCH))) {
      layers[layers.length - 1].entry = true;
      win.history.pushState({ ...win.history.state, mzOverlays: layers.filter((layer) => layer.entry).map((layer) => layer.el.id) }, '');
    }
    runtime.emit('overlay-opened', { id: el.id });
  }

  /** The page locked while something is open, its edge beside a full-screen overlay in that one's colour. */
  function lock(): void {
    const el = top();
    root.toggleAttribute('data-overlay', el !== null);
    if (el && el.offsetWidth >= root.offsetWidth && el.offsetHeight >= win.innerHeight) {
      root.style.setProperty('--mz-edge', win.getComputedStyle(el).backgroundColor);
    } else {
      root.style.removeProperty('--mz-edge');
    }
  }

  /** Closes the top `count` overlays. `entries`: their history entries go too. */
  function close(count = 1, { entries = true, refocus = true } = {}): void {
    const gone = layers.splice(Math.max(0, layers.length - count)).reverse();
    if (!gone.length) return;
    lock();
    for (const { el, opener } of gone) {
      el.removeAttribute('data-open');
      expanded(opener, false);
      const finish = () => {
        if (el.hasAttribute('data-open')) return; // opened again meanwhile
        if (el.open) el.close();
        if (refocus && opener?.isConnected) opener.focus({ preventScroll: true });
      };
      if (messages.holds(el)) messages.raise();
      if (leavesInCss) finish();
      else void settled(el, win).then(finish);
      runtime.emit('overlay-closed', { id: el.id });
    }
    const steps = gone.filter((layer) => layer.entry).length;
    if (entries && steps) win.history.go(-steps);
  }

  const closeFrom = (el: Element | null) => {
    const at = layers.findIndex((layer) => layer.el === el);
    if (at >= 0) close(layers.length - at);
  };

  /** What is open follows the history: back closes the top overlay, forward opens it again. */
  win.addEventListener('popstate', () => {
    const ids = held();
    while (layers.filter((layer) => layer.entry).length > ids.length) close(1, { entries: false });
    for (const id of ids.slice(layers.filter((layer) => layer.entry).length)) {
      const el = find(id);
      if (el instanceof win.HTMLDialogElement) open(el, null, true);
    }
  });

  /** A page that is shown again (a reload, back from another page) starts with nothing open. */
  function fresh(): void {
    const steps = held().length;
    close(layers.length, { entries: false });
    if (steps) win.history.go(-steps);
  }

  // The browser's own ways of closing a dialog: Escape and Android's back gesture ask first
  // (`cancel`); a form with method="dialog" just closes it.
  doc.addEventListener('cancel', (event) => {
    if (!layers.some((layer) => layer.el === event.target)) return;
    event.preventDefault();
    closeFrom(event.target as Element);
  }, true);
  doc.addEventListener('close', (event) => {
    const el = event.target as HTMLDialogElement;
    if (!el.open) closeFrom(el); // the event comes late: it may have been opened again
  }, true);

  /** A tap that began and ended beside the overlay, on the dimmed page. */
  function beside(event: MouseEvent, el: HTMLElement): boolean {
    if (event.target !== el || pressedOn !== el) return false;
    const box = el.getBoundingClientRect();
    return event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom;
  }

  /** A link inside an open overlay takes the place of the overlay's history entries. */
  function follow(link: HTMLAnchorElement, event: Event): void {
    if ((link.target && link.target !== '_self') || link.hasAttribute('download') || !/^https?:$/.test(link.protocol)) return;
    const entry = layers.some((layer) => layer.entry);
    if (runtime.visit?.(link, entry)) {
      event.preventDefault();
      return;
    }
    const samePage = link.hash !== '' && link.href.split('#')[0] === win.location.href.split('#')[0];
    if (samePage) close(layers.length, { entries: false, refocus: false });
    if (!entry) return;
    event.preventDefault();
    // Safari keeps an entry's state across a jump within the page, which would open them again.
    const { mzOverlays: _, ...state } = win.history.state ?? {};
    win.history.replaceState(state, '');
    win.location.replace(link.href);
  }

  // ---- Dropdowns ------------------------------------------------------------------------------

  function openMenu(el: HTMLElement, opener: HTMLElement | null): void {
    shutMenu();
    el.hidden = false;
    void el.offsetWidth;
    el.setAttribute('data-open', '');
    expanded(opener, true);
    menu = { el, opener };
    runtime.emit('overlay-opened', { id: el.id });
  }

  function shutMenu(refocus = false): void {
    if (!menu) return;
    const { el, opener } = menu;
    menu = null;
    el.removeAttribute('data-open');
    expanded(opener, false);
    if (refocus) opener?.focus({ preventScroll: true });
    void settled(el, win).then(() => {
      if (!el.hasAttribute('data-open')) el.hidden = true;
    });
    runtime.emit('overlay-closed', { id: el.id });
  }

  const outsideMenu = (target: EventTarget | null) =>
    menu !== null && !menu.el.contains(target as Node) && !menu.opener?.contains(target as Node);

  // ---- The page's clicks and keys -------------------------------------------------------------

  function show(el: HTMLElement, opener: HTMLElement | null): void {
    if (el instanceof win.HTMLDialogElement) open(el, opener);
    else if (menu?.el === el) shutMenu();
    else openMenu(el, opener);
  }

  doc.addEventListener('pointerdown', (event) => {
    pressedOn = event.target;
    if (outsideMenu(event.target)) shutMenu();
  });
  doc.addEventListener('focusin', (event) => {
    if (outsideMenu(event.target)) shutMenu();
  });
  doc.addEventListener('click', (event) => {
    if (event.defaultPrevented || event.button !== 0) return;
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const target = event.target as Element | null;
    const opener = target?.closest?.<HTMLElement>('[data-mz-open]');
    if (opener) {
      const el = find(opener.dataset.mzOpen);
      if (!el) return; // nothing to open on this page: the link goes where it points
      event.preventDefault();
      show(el, opener);
    } else if (target?.closest?.('[data-mz-close]')) {
      event.preventDefault();
      if (menu?.el.contains(target)) shutMenu(true);
      else closeFrom(target.closest('dialog'));
    } else if (layers.length) {
      const link = target?.closest?.<HTMLAnchorElement>('a[href]');
      if (link && top()!.contains(link)) follow(link, event);
      else if (beside(event, top()!)) close();
    }
  });
  doc.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && menu) {
      event.preventDefault();
      shutMenu(true);
      return;
    }
    const button = (event.target as Element | null)?.closest?.<HTMLElement>('[data-mz-open],[data-mz-close]');
    if (!button) return;
    if (event.key === ' ' && button.getAttribute('role') === 'button' && button instanceof win.HTMLAnchorElement) {
      event.preventDefault();
      button.click();
    } else if (event.key === 'ArrowDown') {
      const el = find(button.dataset.mzOpen);
      if (!el || el instanceof win.HTMLDialogElement) return;
      event.preventDefault();
      if (menu?.el !== el) openMenu(el, button);
      el.querySelector<HTMLElement>('a[href],button')?.focus();
    }
  });
  // An overlay the new width hides (a phone's menu, once the phone is turned) would leave the page
  // locked behind nothing.
  win.addEventListener('resize', () => {
    const el = top();
    if (el && el.getClientRects().length === 0) close();
  });
  win.addEventListener('pageshow', (event) => {
    if (event.persisted) fresh();
  });

  runtime.on('open-overlay', (detail) => {
    const el = find((detail as { id?: string } | undefined)?.id);
    if (el) show(el, doc.activeElement instanceof win.HTMLElement && doc.activeElement !== doc.body ? doc.activeElement : null);
  });
  runtime.on('close-overlay', (detail) => {
    const el = find((detail as { id?: string } | undefined)?.id);
    if (menu && menu.el === el) shutMenu();
    else closeFrom(el);
  });
  runtime.on('toast', (detail) => messages.show(detail as Toast));

  // ---- The page as it is now ------------------------------------------------------------------

  const dress = () => {
    for (const opener of doc.querySelectorAll<HTMLElement>('[data-mz-open]')) {
      const el = find(opener.dataset.mzOpen);
      if (!el) continue;
      expanded(opener, el.hasAttribute('data-open'));
      opener.setAttribute('aria-controls', el.id);
      if (el instanceof win.HTMLDialogElement) opener.setAttribute('aria-haspopup', 'dialog');
    }
    for (const link of doc.querySelectorAll('a[data-mz-open][href^="#"],a[data-mz-close][href^="#"]')) {
      link.setAttribute('role', 'button');
    }
  };
  dress();
  runtime.on('page', dress);
  // The next page takes the place of the overlay's own history entries (`nav`).
  runtime.on('page-leaving', () => {
    shutMenu();
    close(layers.length, { entries: false, refocus: false });
  });
  root.setAttribute('data-mz-overlays', ''); // from here the module opens them, not `:target`
  fresh();
  // Opened by its link before this module had loaded.
  const early = find(win.location.hash.slice(1));
  if (early instanceof win.HTMLDialogElement) {
    win.history.replaceState(win.history.state, '', win.location.pathname + win.location.search);
    open(early, doc.querySelector<HTMLElement>(`[data-mz-open="${early.id}"]`));
  }
}
