/** A page of this site as the server sent it, and how the open document takes it on. */
import { morph } from './morph';

export const MAIN = 'mz-main';
/** What a page says of itself to search engines and shares. */
const FACTS = 'meta[name]:not([name="viewport"]),meta[property],link[rel="canonical"],link[rel="alternate"],script[type="application/ld+json"]';
const STYLES_MS = 4000;

const of = (doc: Document, selector: string, what: (el: Element) => string | null) => [...doc.querySelectorAll(selector)].map(what).join('\n');

/**
 * What must be the same for a page to be put on without loading it: the language, the theme with the owner's own colours,
 * and the release that drew it. An older page (without the runtime) and a file fail here too.
 */
function dress(doc: Document): string {
  const { lang, dir } = doc.documentElement;
  return [lang, dir, doc.body.className, of(doc, 'script[type="module"][src]', (el) => el.getAttribute('src')),
    of(doc, 'head style', (el) => el.textContent), of(doc, 'link[rel="stylesheet"][href*="/theme-"]', (el) => el.getAttribute('href'))].join('\n');
}

export function fits(doc: Document, next: Document): boolean {
  return Boolean(next.getElementById(MAIN) && next.documentElement.hasAttribute('data-mz-runtime')) && dress(doc) === dress(next);
}

/** The next page's stylesheets, loaded before it shows. The old ones stay: each speaks only of its own sections. */
export async function styles(doc: Document, next: Document): Promise<void> {
  const have = new Set([...doc.querySelectorAll('link[rel="stylesheet"]')].map((link) => link.getAttribute('href')));
  const missing = [...next.querySelectorAll('link[rel="stylesheet"]')].map((link) => link.getAttribute('href')).filter((href) => href && !have.has(href));
  if (!missing.length) return;
  const loads = missing.map((href) => new Promise<void>((resolve) => {
    const link = doc.createElement('link');
    link.rel = 'stylesheet';
    link.onload = link.onerror = () => resolve();
    link.href = href!;
    doc.head.append(link);
  }));
  await Promise.race([Promise.all(loads), new Promise((resolve) => { setTimeout(resolve, STYLES_MS); })]);
}

/** The page as it is open now, to come back to: everything but its content, which is kept as it stands. */
export function outline(doc: Document): Document {
  const copy = doc.implementation.createHTMLDocument('');
  const root = copy.importNode(doc.documentElement, false);
  const body = copy.importNode(doc.body, false);
  for (const child of doc.body.children) body.append(copy.importNode(child, child.id !== MAIN));
  root.append(copy.importNode(doc.head, true), body);
  copy.replaceChild(root, copy.documentElement);
  return copy;
}

/** Puts `next` on with `main` as its content. `keep`: see `morph`. */
export function wear(doc: Document, next: Document, main: HTMLElement, keep = ''): void {
  const { body, head } = doc;
  const key = (el: Element) => el.id || el.className;
  const mine = new Map([...body.children].map((el) => [key(el), el]));
  let last: Element | null = null;
  for (const other of [...next.body.children]) {
    let here = mine.get(key(other));
    mine.delete(key(other));
    if (other.id === MAIN) {
      if (here && here !== main) here.replaceWith(main);
      here = main;
    } else if (here) {
      morph(here, other, keep);
    } else {
      here = doc.importNode(other, true);
    }
    const place: Element | null = last ? last.nextElementSibling : body.firstElementChild;
    if (!here.isConnected || (place !== here && here.compareDocumentPosition(last ?? here) & 4 /* `last` comes after it */)) body.insertBefore(here, place);
    last = here;
  }
  for (const el of mine.values()) if (el.classList.contains('mz-g')) el.remove(); // a group the next page doesn't have

  for (const fact of head.querySelectorAll(FACTS)) fact.remove();
  head.append(...[...next.head.querySelectorAll(FACTS)].map((fact) => doc.importNode(fact, true)));
  doc.title = next.title;
  doc.documentElement.setAttribute('data-mz-runtime', next.documentElement.getAttribute('data-mz-runtime') ?? '');
}
