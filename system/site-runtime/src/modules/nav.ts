/**
 * Moving between the site's pages without loading each one whole (ADR-021 D9, PLAN M1-17). A press on a link fetches the
 * next page's HTML and puts its content in place of this one's, with the theme's transition; the header, the bars and the
 * footer stay where they are and only what differs in them changes.
 *
 * - The browser's history works as on any site: back and forward bring a page back as the visitor left it, at the height
 *   they left it, with `data-nav` (`forward`, `back`, `tab`) saying which way it goes.
 * - A page is fetched as soon as a finger or the pointer settles on its link; a touch that scrolls fetches nothing.
 * - Whatever can't be put on is loaded as a link always was: another site, a file, another language, an older page, a
 *   new release, an answer that doesn't come.
 * - Other modules hear `page-leaving`, then `page` once the next one is there.
 *
 * Without this module links are links.
 */
import type { Win } from '../core';
import { fits, MAIN, outline, styles, wear } from '../nav/page';
import type { Runtime } from '../runtime';

const SETTLE_MS = 65;
const AHEAD_MS = 15_000; // a page fetched ahead is as good as new for this long
const SLOW_MS = 300; // then the page says it is on its way
const LONGEST_MS = 10_000;
const KEPT = 8; // pages kept as the visitor left them
const KEPT_MS = 5 * 60_000;
const PLACES = 'mz-places';
const OLD = 'mz-old';

/** `null`: the server says this address has to be loaded whole. */
type Answer = { url: URL; doc: Document } | null;
interface Left { doc: Document; main: HTMLElement; focus: Element | null; when: number }
interface Visit { url: URL; way: string; key: string; at: number; entry: 'push' | 'replace' | 'none'; still?: boolean }

const addressOf = (url: URL | Location) => url.pathname + url.search;

/** `/product/` for every product's page, in each language: pages of one kind are all built the same way. */
export function kindOf(path: string): string {
  const [, lang = '', rest = path] = /^(\/[a-z]{2})(\/.+)$/.exec(path) ?? [];
  return lang + rest.replace(/^(\/[^/]+\/).+$/, '$1');
}

export function init(runtime: Runtime): void {
  const { root } = runtime;
  const doc = root.ownerDocument;
  const win = doc.defaultView as Win | null;
  if (!win || typeof win.fetch !== 'function' || typeof win.DOMParser !== 'function' || !doc.getElementById(MAIN)) return;
  const { history, location } = win;

  // ---- Where the visitor is ---------------------------------------------------------------------

  const places = new Map<string, number>(Object.entries(stored<Record<string, number>>(PLACES, {})));
  const kept = new Map<string, Left>();
  let made = 0;
  const newKey = () => `${Date.now().toString(36)}${(made += 1).toString(36)}`;
  let shown: Document | null = null; // the page on screen as the server sent it; null for the one the browser loaded
  let address = addressOf(location);
  let { mzKey: key, mzAt: at } = { mzKey: '', mzAt: 0, ...(history.state as object | null) };
  if (!key) mark();

  function stored<T>(name: string, none: T): T {
    try {
      return (JSON.parse(win!.sessionStorage.getItem(name) ?? 'null') as T | null) ?? none;
    } catch {
      return none;
    }
  }
  function store(name: string, value: unknown): void {
    try {
      win!.sessionStorage.setItem(name, JSON.stringify(value));
    } catch { /* storage is off: a page loaded again starts at its top */ }
  }
  /** Gives the entry the visitor is on a name of its own. */
  function mark(): void {
    key = newKey();
    history.replaceState({ ...history.state, mzKey: key, mzAt: at }, '');
  }
  const remember = () => { places.set(key, win.scrollY); };
  const scrollTo = (y: number) => win.scrollTo({ top: y, behavior: 'instant' });

  // The browser restores the height of a page it loads itself; between two of ours only we know when it is there.
  history.scrollRestoration = 'manual';
  win.addEventListener('pagehide', () => {
    remember();
    history.scrollRestoration = 'auto';
    store(PLACES, Object.fromEntries([...places].slice(-50)));
  });
  win.addEventListener('pageshow', () => { history.scrollRestoration = 'manual'; });
  // Firefox forgets the height of a page read from the right.
  if (!location.hash && win.scrollY < 2 && (places.get(key) ?? 0) > 2) scrollTo(places.get(key)!);

  // ---- Fetching ---------------------------------------------------------------------------------

  const ahead = new Map<string, { when: number; answer: Promise<Answer> }>();
  const whole = new Set<string>(); // addresses to load whole
  const old = new Set<string>(stored<string[]>(OLD, [])); // kinds of page that aren't built from sections

  function get(url: URL): Promise<Answer> {
    const name = addressOf(url);
    const early = ahead.get(name);
    if (early && Date.now() - early.when < AHEAD_MS) return early.answer;
    const answer = (async (): Promise<Answer> => {
      const said = await win!.fetch(name);
      const final = new URL(said.url || url.href, location.href);
      const ours = said.status === 200 && final.origin === location.origin && (said.headers.get('content-type') ?? '').startsWith('text/html');
      const next = ours ? new win!.DOMParser().parseFromString(await said.text(), 'text/html') : null;
      if (next && fits(doc, next)) return { url: final, doc: next };
      if (next && !next.documentElement.hasAttribute('data-mz-runtime')) {
        old.add(kindOf(url.pathname));
        store(OLD, [...old]);
      }
      whole.add(name);
      return null;
    })();
    ahead.set(name, { when: Date.now(), answer });
    answer.catch(() => ahead.delete(name));
    return answer;
  }
  // What a page says of the basket is out of date once something is sent.
  doc.addEventListener('submit', () => ahead.clear(), true);
  runtime.on('cart', () => ahead.clear());

  // ---- Going ------------------------------------------------------------------------------------

  let turn = 0;

  function leaveFor(url: URL, entry: Visit['entry']): void {
    if (entry === 'none') location.reload(); // the address is already the other page's
    else if (entry === 'replace') location.replace(url.href);
    else location.assign(url.href);
  }

  async function go(visit: Visit): Promise<void> {
    const mine = (turn += 1);
    const back = visit.entry === 'none' ? kept.get(visit.key) : undefined;
    const fresh = back && Date.now() - back.when < KEPT_MS ? back : undefined;
    const slow = win!.setTimeout(() => {
      root.setAttribute('data-mz-wait', '');
      runtime.emit('page-leaving');
    }, SLOW_MS);
    let next: Answer = null;
    try {
      next = fresh ? { url: visit.url, doc: fresh.doc } : await Promise.race([get(visit.url),
        new Promise<null>((resolve) => { win!.setTimeout(resolve, LONGEST_MS, null); })]);
      if (next && !fresh) await styles(doc, next.doc);
    } catch { /* no connection: the browser says so itself */ } finally {
      win!.clearTimeout(slow);
      if (mine === turn) root.removeAttribute('data-mz-wait');
    }
    if (mine !== turn) return; // the visitor has gone elsewhere since
    if (!next) {
      leaveFor(visit.url, visit.entry);
      return;
    }
    put(visit, next, fresh);
  }

  /** The names a transition gives the moving parts, only while it runs; "none" where nothing should move. */
  function transition(visit: Visit): string {
    const style = win!.getComputedStyle(root).getPropertyValue('--mz-page').trim();
    if (visit.still || !style || style === 'none' || typeof doc.startViewTransition !== 'function' || doc.visibilityState === 'hidden'
      || win!.matchMedia('(prefers-reduced-motion: reduce)').matches || root.hasAttribute('data-overlay')) return 'none';
    return style;
  }

  function put(visit: Visit, next: NonNullable<Answer>, fresh?: Left): void {
    const old = doc.getElementById(MAIN) as HTMLElement;
    const main = fresh?.main ?? doc.importNode(next.doc.getElementById(MAIN) as HTMLElement, true);
    const heading = (el: HTMLElement) => el.querySelector('.mz-s--page-header h1') !== null;

    const swap = () => {
      if (visit.entry !== 'none') remember();
      kept.set(key, { doc: shown ?? outline(doc), main: old, focus: doc.activeElement, when: Date.now() });
      for (const name of [...kept.keys()].slice(0, -KEPT)) kept.delete(name);
      const { hash } = visit.url;
      const state = { mzKey: visit.key, mzAt: visit.at };
      if (visit.entry === 'push') history.pushState(state, '', addressOf(next.url) + hash);
      else if (visit.entry === 'replace') history.replaceState(state, '', addressOf(next.url) + hash);
      ({ key, at } = visit);
      address = addressOf(location);
      shown = next.doc;
      // A page come back to is as it was left, but the basket is as it is now.
      wear(doc, next.doc, main, fresh ? '[data-mz-count]' : '');
      root.setAttribute('data-mz-swapped', '');
      const target = hash ? doc.getElementById(decodeURIComponent(hash.slice(1))) : null;
      if (visit.entry === 'none') scrollTo(places.get(key) ?? 0);
      else if (target) target.scrollIntoView({ behavior: 'instant' });
      else scrollTo(0);
      const focus = fresh?.focus?.isConnected && fresh.focus !== doc.body ? fresh.focus as HTMLElement : target ?? main;
      focus.focus?.({ preventScroll: true });
      runtime.emit('page', { main, back: Boolean(fresh) });
      // Under an open overlay the page changes first; the overlay then leaves and shows it.
      runtime.emit('page-leaving');
      said.textContent = doc.title;
    };

    const how = transition(visit);
    root.setAttribute('data-nav', visit.way);
    if (how === 'none') {
      swap();
      root.removeAttribute('data-mz-swapped');
      return;
    }
    root.removeAttribute('data-mz-swapped');
    root.setAttribute('data-mz-swap', how);
    root.toggleAttribute('data-mz-heading', heading(old) && heading(main));
    const mine = turn;
    const run = doc.startViewTransition(swap);
    run.ready.catch(() => {}); // skipped by the browser: the page is there all the same
    void run.finished.catch(() => {}).then(() => {
      if (mine === turn) for (const name of ['data-mz-swap', 'data-mz-swapped', 'data-mz-heading']) root.removeAttribute(name);
    });
  }

  // ---- Links ------------------------------------------------------------------------------------

  /** The address a link leads to, if it is a page of this site to open here. */
  function pageOf(link: HTMLAnchorElement | null): URL | null {
    if (!link || !link.href || typeof link.href !== 'string' || link.hasAttribute('download') || (link.target && link.target !== '_self')) return null;
    const url = new URL(link.href);
    if (url.origin !== location.origin || whole.has(addressOf(url)) || old.has(kindOf(url.pathname))) return null;
    return url.hash && addressOf(url) === address ? null : url; // a jump within the page
  }
  const linkOf = (event: Event) => (event.target as Element | null)?.closest?.<HTMLAnchorElement>('a[href]') ?? null;

  function visit(link: HTMLAnchorElement, replace = false): boolean {
    const url = pageOf(link);
    if (!url) return false;
    const again = addressOf(url) === address;
    void go({ url, way: link.dataset.nav ?? 'forward', key: newKey(), at: again ? at : at + 1, entry: replace || again ? 'replace' : 'push' });
    return true;
  }
  runtime.visit = visit;

  // On the window, so the page's own modules have had the press first.
  win.addEventListener('click', (event) => {
    if (event.defaultPrevented || event.button !== 0) return;
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const link = linkOf(event);
    if (link && visit(link)) event.preventDefault();
    else if (link) remember(); // a jump within the page: its own entry comes next
  });

  let settling = 0;
  const early = (link: HTMLAnchorElement) => {
    const url = pageOf(link);
    if (!url || addressOf(url) === address || (win.navigator as { connection?: { saveData?: boolean } }).connection?.saveData) return;
    get(url).catch(() => {});
  };
  const settle = (event: PointerEvent) => {
    win.clearTimeout(settling);
    const link = linkOf(event);
    if (link) settling = win.setTimeout(early, SETTLE_MS, link);
  };
  doc.addEventListener('pointerover', settle, { passive: true });
  doc.addEventListener('pointercancel', () => win.clearTimeout(settling), { passive: true }); // the touch scrolls

  // ---- Back and forward -------------------------------------------------------------------------

  // Before the overlays' own listener: an entry of another page is no business of theirs.
  win.addEventListener('popstate', (event) => {
    const state = (history.state ?? {}) as { mzKey?: string; mzAt?: number; mzOverlays?: string[] };
    if (addressOf(location) === address) {
      if (!state.mzKey) {
        at += 1;
        mark();
      } else if (state.mzKey !== key) {
        remember();
        ({ mzKey: key, mzAt: at = at } = state);
        scrollTo(places.get(key) ?? 0);
      }
      return;
    }
    event.stopImmediatePropagation();
    const held = state.mzOverlays?.length ?? 0;
    if (held) { // a drawer that was open there: on to the page itself
      history.go(-held);
      return;
    }
    remember();
    const to = state.mzAt ?? at - 1;
    void go({ url: new URL(location.href), way: to > at ? 'forward' : 'back', key: state.mzKey ?? newKey(), at: to, entry: 'none',
      still: (event as PopStateEvent & { hasUAVisualTransition?: boolean }).hasUAVisualTransition === true });
  }, true);

  // The transition between two pages the browser loads: it says so when the other page has none, and nothing is wrong.
  for (const name of ['pageswap', 'pagereveal']) {
    win.addEventListener(name, (event) => {
      const run = (event as Event & { viewTransition?: ViewTransition | null }).viewTransition;
      for (const end of [run?.ready, run?.finished]) end?.catch(() => {});
    });
  }

  // The next page's name, for a screen reader: nothing else says that the page has changed.
  const said = doc.createElement('div');
  said.id = 'mz-said';
  said.className = 'mz-sr';
  said.setAttribute('role', 'status');
  doc.body.append(said);
}
