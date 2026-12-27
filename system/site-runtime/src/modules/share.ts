/**
 * The product page's share button (`[data-mz-share]`, the <summary> of a menu of share links):
 * the phone's own share sheet, or else the address copied with a short notice. Where neither
 * exists, or copying fails, the menu opens as it does without script. A button without a notice of
 * its own (the phone's top bar) says it in a toast.
 */
import type { Runtime } from '../runtime';

const NOTICE_MS = 2500;

export function init(runtime: Runtime): void {
  const doc = runtime.root.ownerDocument;
  const win = doc.defaultView as (Window & typeof globalThis) | null;
  if (!win) return;
  doc.addEventListener('click', (event) => {
    const button = (event.target as Element | null)?.closest?.('[data-mz-share]');
    if (!button) return;
    const url = button.getAttribute('data-mz-share') ?? '';
    const menu = button.parentElement;
    const notice = button.querySelector('.mz-share-done');
    const nav = win.navigator;
    if (typeof nav.share === 'function') {
      event.preventDefault();
      nav.share({ title: doc.title, url }).catch(() => {});
    } else if (nav.clipboard && win.isSecureContext) {
      event.preventDefault();
      nav.clipboard.writeText(url).then(() => {
        const copied = button.getAttribute('data-mz-copied') ?? '';
        if (!notice) {
          runtime.emit('toast', { text: copied, kind: 'copied' });
          return;
        }
        notice.textContent = copied;
        win.setTimeout(() => { notice.textContent = ''; }, NOTICE_MS);
      }, () => {
        if (menu instanceof win.HTMLDetailsElement) menu.open = true;
      });
    }
  });
}
