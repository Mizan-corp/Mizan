/**
 * The page inside the site editor's preview (app/platform/site/preview.py). It says to the editor what was pressed, shows
 * which section the editor is on, and puts on a new draft without loading the whole page. It answers one origin only: the
 * editor's, written by the server on <html data-mz-editor>. Nothing pressed here leads anywhere or is sent.
 *
 * To the editor: `{ mz: 'preview', at: 'ready' | 'updated' }` and `{ mz: 'preview', at: 'pick', section }` (null: none).
 * From it: `{ mz: 'editor', do: 'show', section }` and `{ mz: 'editor', do: 'refresh' }`.
 */
import type { Runtime } from '../runtime';

const SECTION = 'section[data-mz-type]';

/** What the server sent for each part of the page, by its place: later, only what it sends differently is put on. */
function partsOf(doc: Document): Element[] {
  const main = doc.querySelector('main');
  return [...doc.body.children].flatMap((el) => (el === main ? [...main.children] : [el])).filter((el) => el.tagName !== 'SCRIPT');
}

const head = (doc: Document): string =>
  [doc.documentElement.dataset.mzRuntime, doc.body.className, ...[...doc.head.querySelectorAll('link[rel=stylesheet],style')].map((el) => el.outerHTML)].join('\n');

/** Whether this page already wears the look `next` came with. */
const wears = (doc: Document, next: Document): boolean => {
  const on = new Set([...doc.head.querySelectorAll('link[rel=stylesheet],style')].map((el) => el.outerHTML));
  return doc.documentElement.dataset.mzRuntime === next.documentElement.dataset.mzRuntime
    && [...next.body.classList].every((name) => doc.body.classList.contains(name))
    && [...next.head.querySelectorAll('link[rel=stylesheet],style')].every((el) => on.has(el.outerHTML));
};

export function init(runtime: Runtime): void {
  const { root } = runtime;
  const doc = root.ownerDocument;
  const win = doc.defaultView as (Window & typeof globalThis) | null;
  const editor = root.dataset.mzEditor;
  if (!win || !editor || win.parent === win) return;
  const say = (message: object) => win.parent.postMessage({ mz: 'preview', ...message }, editor);

  const style = doc.createElement('style');
  style.textContent = `${SECTION}{cursor:pointer}${SECTION}:hover{outline:2px dashed #2563eb;outline-offset:-2px}[data-mz-picked][data-mz-picked]{outline:3px solid #2563eb;outline-offset:-3px}`;
  doc.head.append(style);

  // What is on the page, as the server sent it: the page itself changes as it runs.
  let sent: Document | null = null;
  // Whether `sent` is what is on the page: a draft saved while the page was opening is in the first reading and not on it.
  let known = false;
  const read = async (): Promise<Document> => {
    const answer = await win.fetch(win.location.href, { cache: 'no-store' });
    if (!answer.ok) throw new Error(String(answer.status));
    return new win.DOMParser().parseFromString(await answer.text(), 'text/html');
  };
  const first = read().then((page) => { [sent, known] = [page, page.documentElement.dataset.mzDraft === root.dataset.mzDraft]; }, () => {});

  const reload = () => {
    win.sessionStorage.setItem('mz-preview-at', String(win.scrollY));
    win.location.reload();
  };
  const kept = win.sessionStorage.getItem('mz-preview-at');
  if (kept) {
    win.sessionStorage.removeItem('mz-preview-at');
    win.scrollTo(0, Number(kept));
  }

  let shown: string | null = null;
  const mark = (scroll: boolean) => {
    doc.querySelectorAll('[data-mz-picked]').forEach((el) => el.removeAttribute('data-mz-picked'));
    const section = shown ? doc.getElementById(shown) : null;
    if (!section) return;
    section.setAttribute('data-mz-picked', '');
    const box = section.getBoundingClientRect();
    if (scroll && (box.bottom < 80 || box.top > win.innerHeight - 80)) section.scrollIntoView({ block: 'center' });
  };

  let turn = 0;
  const refresh = async () => {
    const mine = ++turn;
    await first;
    const next = await read();
    if (mine !== turn) return; // a newer draft is on its way
    const [now, on] = [partsOf(next), partsOf(doc)];
    const was = known && sent ? partsOf(sent) : on;
    if (known && sent ? head(sent) !== head(next) || was.length !== on.length : !wears(doc, next)) return reload();
    const main = doc.querySelector('main');
    const sameParts = was.length === now.length && was.every((el, i) => el.id === now[i]?.id);
    if (!known && !sameParts) return reload();
    if (sameParts) {
      now.forEach((el, i) => {
        if (el.outerHTML !== was[i]?.outerHTML) on[i]?.replaceWith(doc.importNode(el, true));
      });
    } else if (main) {
      main.replaceChildren(...[...(next.querySelector('main')?.children ?? [])].map((el) => doc.importNode(el, true)));
    }
    [sent, known] = [next, true];
    runtime.emit('page', { main, back: true });
    mark(false);
    say({ at: 'updated' });
  };

  doc.addEventListener('click', (event) => {
    event.preventDefault();
    event.stopPropagation();
    const section = (event.target as Element | null)?.closest?.(SECTION);
    shown = section?.id ?? null;
    mark(false);
    say({ at: 'pick', section: shown });
  }, true);
  doc.addEventListener('submit', (event) => { event.preventDefault(); event.stopPropagation(); }, true);

  win.addEventListener('message', (event) => {
    if (event.origin !== editor || event.source !== win.parent || event.data?.mz !== 'editor') return;
    if (event.data.do === 'show') {
      shown = typeof event.data.section === 'string' ? event.data.section : null;
      mark(true);
    } else if (event.data.do === 'refresh') {
      refresh().catch(() => say({ at: 'failed' }));
    }
  });
  say({ at: 'ready' });
}
