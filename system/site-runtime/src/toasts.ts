/**
 * Short messages above the page's bottom bar (`mz:toast`, ADR-021 D9): at most three, the oldest
 * leaving first. Each stays 3.2 s, or 5 s when it offers an action, and waits while a pointer or the
 * focus is on it. The region is a live one, and shows above an open overlay too.
 */
import { settled } from './settled';

export interface Toast {
  /** The words; without them, the site's own for this kind (`toasts` section: `data-text-<kind>`). */
  text?: string;
  /** What happened (`added`, `error`…), also for the look: `data-kind` on the message. */
  kind?: string;
  /** A link beside the text; `open` names an overlay to open instead of following it. */
  action?: { label: string; href: string; open?: string };
}

const MOST = 3;
const STAY_MS = 3200;
const STAY_WITH_ACTION_MS = 5000;

export function toasts(win: Window, top: () => Element | null) {
  const doc = win.document;
  let region = doc.querySelector<HTMLElement>('[data-mz-toasts]');
  if (!region) {
    region = doc.createElement('div');
    region.setAttribute('data-mz-toasts', '');
    doc.body.append(region);
  }
  const host = region;
  host.classList.add('mz-toasts');
  host.setAttribute('role', 'status');
  if ('showPopover' in host) host.setAttribute('popover', 'manual');

  /**
   * Above everything that is open: the last popover shown is the top one, and inside the open
   * dialog the region is neither inert nor hidden from a screen reader.
   */
  function raise(): void {
    const home = top() ?? doc.body;
    if (host.parentElement !== home) home.append(host);
    if (!('showPopover' in host)) return;
    try {
      host.hidePopover();
      host.showPopover();
    } catch { /* not in the document any more: nothing to show */ }
  }

  function leave(el: HTMLElement): void {
    if (!el.hasAttribute('data-open')) return;
    el.removeAttribute('data-open');
    void settled(el, win).then(() => el.remove());
  }

  function show(toast: Toast): void {
    const words = toast?.text || (toast?.kind && host.getAttribute(`data-text-${toast.kind}`));
    if (!words) return;
    raise();
    const el = doc.createElement('div');
    el.className = 'mz-toast mz-surface-ink';
    if (toast.kind) el.dataset.kind = toast.kind;
    const text = doc.createElement('span');
    text.className = 'mz-toast-text';
    text.textContent = words;
    el.append(text);
    if (toast.action) {
      const link = doc.createElement('a');
      link.className = 'mz-toast-action';
      link.href = toast.action.href;
      link.textContent = toast.action.label;
      if (toast.action.open) link.setAttribute('data-mz-open', toast.action.open);
      link.addEventListener('click', () => leave(el));
      el.append(link);
    }
    host.append(el);
    void el.offsetWidth; // paints it out of place first, so it rises in
    el.setAttribute('data-open', '');
    [...host.querySelectorAll<HTMLElement>('.mz-toast[data-open]')].slice(0, -MOST).forEach(leave);

    let left = toast.action ? STAY_WITH_ACTION_MS : STAY_MS;
    let since = 0;
    let timer = 0;
    const run = () => {
      win.clearTimeout(timer);
      since = Date.now();
      timer = win.setTimeout(() => leave(el), left);
    };
    const wait = () => {
      win.clearTimeout(timer);
      left = Math.max(1000, left - (Date.now() - since));
    };
    el.addEventListener('pointerenter', wait);
    el.addEventListener('pointerleave', run);
    el.addEventListener('focusin', wait);
    el.addEventListener('focusout', run);
    run();
  }

  return { show, raise, holds: (el: Element) => el.contains(host) };
}
