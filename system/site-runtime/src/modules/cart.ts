/**
 * Adding to the cart without leaving the page: a card's form (`form[data-mz-add]`, `_partials/product_card.html`) is sent in
 * place. The button ticks for a moment, the header's count follows, and a message leads to the cart. What the server
 * refuses is said in its own words, held by the element around the cards (`data-mz-cart`).
 *
 * Without this module the form posts and the page comes back with its count.
 */
import { closedWords } from '../closed';
import type { Runtime } from '../runtime';

const FORM = 'form[data-mz-add]';
const TICK_MS = 1600;

interface Words { href?: string; label?: string; [refusal: string]: string | undefined }

function words(form: HTMLFormElement): Words {
  try {
    return JSON.parse(form.closest<HTMLElement>('[data-mz-cart]')?.dataset.mzCart ?? '{}') as Words;
  } catch {
    return {};
  }
}

export function init(runtime: Runtime): void {
  const doc = runtime.root.ownerDocument;
  const win = doc.defaultView;

  function count(items: number): void {
    doc.querySelectorAll<HTMLElement>('[data-mz-count="cart"]').forEach((badge) => {
      badge.textContent = String(items);
      badge.hidden = items < 1;
    });
  }

  async function add(form: HTMLFormElement): Promise<void> {
    const button = form.querySelector<HTMLButtonElement>('button');
    const say = words(form);
    const body = new URLSearchParams();
    new FormData(form).forEach((value, name) => { if (typeof value === 'string') body.append(name, value); });
    button?.setAttribute('aria-busy', 'true');
    try {
      const answer = await fetch(form.action, { method: 'POST', body, headers: { Accept: 'application/json' } });
      const { count: items, error } = answer.ok || answer.status === 409
        ? (await answer.json()) as { count?: number; error?: string } : { error: '' };
      if (!answer.ok || typeof items !== 'number') {
        runtime.emit('toast', { kind: 'error', text: (await closedWords(answer, doc)) ?? say[error ?? ''] });
        return;
      }
      count(items);
      runtime.haptic();
      runtime.emit('cart', { count: items });
      runtime.emit('toast', { kind: 'added', action: say.href && say.label ? { href: say.href, label: say.label } : undefined });
      button?.setAttribute('data-added', '');
      win?.setTimeout(() => button?.removeAttribute('data-added'), TICK_MS);
    } catch {
      runtime.emit('toast', { kind: 'error' });
    } finally {
      button?.removeAttribute('aria-busy');
    }
  }

  doc.addEventListener('submit', (event) => {
    const form = (event.target as Element | null)?.closest?.<HTMLFormElement>(FORM);
    if (!form) return;
    event.preventDefault();
    if (!form.querySelector('[aria-busy]')) void add(form);
  });
}
