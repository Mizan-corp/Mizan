// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { events } from '../src/core';
import { init, kindOf } from '../src/modules/nav';
import { morph } from '../src/nav/morph';
import { fits, wear } from '../src/nav/page';
import type { Runtime } from '../src/runtime';

interface Page { title?: string; main?: string; lang?: string; core?: string; theme?: string; own?: string; lit?: string; phone?: string; old?: boolean; runtime?: string }

/** A page as the server draws it. */
const html = ({ title = 'Page', main = '', lang = 'en', core = 'aaaa', theme = 'tech', own = '', lit = '', phone = 'yes', old = false, runtime = 'core nav' }: Page) =>
  `<!doctype html><html lang="${lang}" dir="ltr"${old ? '' : ` data-mz-runtime="${runtime}"`}><head><title>${title}</title>
  <meta name="robots" content="noindex"><link rel="canonical" href="https://shop.example/${title}"><style>@font-face{}</style>${own && `<style>${own}</style>`}
  <link rel="stylesheet" href="/_m/1/theme-${theme}.css"><script type="module" src="/_m/${core}/core.js"></script></head>
  <body class="mz-site mz-theme-${theme}"><header class="mz-g mz-g--header"><a href="/" class="mz-brand">Shop</a><a href="/cart"><span data-mz-count="cart" hidden>0</span></a></header>
  <main id="mz-main" tabindex="-1">${main}</main><footer class="mz-g mz-g--footer"><a href="/about">About</a></footer>
  ${phone && `<nav class="mz-g mz-g--phone"><a id="t-home" href="/" data-nav="tab"${lit === 'home' ? ' aria-current="page"' : ''}>Home</a><a id="t-about" href="/about" data-nav="tab"${lit === 'about' ? ' aria-current="page"' : ''}>About</a></nav>`}</body></html>`;

const parse = (page: Page) => new DOMParser().parseFromString(html(page), 'text/html');
const root = document.documentElement;
const $ = <T extends HTMLElement = HTMLElement>(selector: string) => document.querySelector<T>(selector)!;

function show(page: Page) {
  const next = parse(page);
  for (const name of root.getAttributeNames()) root.removeAttribute(name);
  for (const { name, value } of next.documentElement.attributes) root.setAttribute(name, value);
  document.head.innerHTML = next.head.innerHTML;
  document.body.className = next.body.className;
  document.body.innerHTML = next.body.innerHTML;
}

describe('kindOf', () => {
  it('is one name for the pages of one kind, in each language', () => {
    expect(['/product/a', '/product/b', '/en/product/a', '/shop', '/en/shop', '/en', '/'].map(kindOf))
      .toEqual(['/product/', '/product/', '/en/product/', '/shop', '/en/shop', '/en', '/']);
  });
});

describe('a part that stays', () => {
  const both = (now: string, next: string, keep = '') => {
    document.body.innerHTML = now;
    const was = [...document.body.querySelectorAll('*')];
    morph(document.body.firstElementChild!, new DOMParser().parseFromString(next, 'text/html').body.firstElementChild!, keep);
    return was;
  };

  it('keeps its elements and takes over only what differs', () => {
    const was = both('<nav><a href="/" aria-current="page">Home</a><a href="/shop">Shop</a></nav>', '<nav><a href="/">Home</a><a href="/shop" aria-current="page" class="lit">Store</a></nav>');
    expect(document.body.innerHTML).toBe('<nav><a href="/">Home</a><a href="/shop" aria-current="page" class="lit">Store</a></nav>');
    expect([...document.body.querySelectorAll('*')]).toEqual(was);
  });

  it('leaves alone what the runtime wrote on it, and the messages on screen', () => {
    both('<div><a role="button" aria-expanded="true" aria-controls="menu" href="#menu">Menu</a><dialog open="" data-open="">x</dialog><section data-mz-type="toasts"><p>Added</p></section></div>',
      '<div><a href="#menu">Menu</a><dialog>y</dialog><section data-mz-type="toasts"></section></div>');
    expect(document.body.innerHTML).toBe('<div><a role="button" aria-expanded="true" aria-controls="menu" href="#menu">Menu</a><dialog open="" data-open="">y</dialog><section data-mz-type="toasts"><p>Added</p></section></div>');
  });

  it('adds and drops elements, and keeps the ones it knows by their id', () => {
    both('<div><i id="a">a</i><i id="b">b</i></div>', '<div><b>new</b><i id="b">B</i></div>');
    const b = document.getElementById('b');
    expect(document.body.innerHTML).toBe('<div><b>new</b><i id="b">B</i></div>');
    morph(document.body.firstElementChild!, new DOMParser().parseFromString('<div><i id="b">B</i></div>', 'text/html').body.firstElementChild!);
    expect(document.getElementById('b')).toBe(b);
    expect(document.body.innerHTML).toBe('<div><i id="b">B</i></div>');
  });

  it('keeps what is newer on the page', () => {
    both('<a><span data-mz-count="cart">3</span></a>', '<a><span data-mz-count="cart" hidden="">0</span></a>', '[data-mz-count]');
    expect(document.body.innerHTML).toBe('<a><span data-mz-count="cart">3</span></a>');
  });
});

describe('the next page', () => {
  beforeEach(() => show({}));

  it('is put on only in the same language, theme and release, and only if it is built from sections', () => {
    expect(fits(document, parse({ title: 'Other', main: 'x' }))).toBe(true);
    for (const other of [{ lang: 'ar' }, { theme: 'sign' }, { core: 'bbbb' }, { own: ':root{}' }, { old: true }]) expect(fits(document, parse(other)), JSON.stringify(other)).toBe(false);
  });

  it('brings its content, title and facts, and the groups it has', () => {
    const header = $('header');
    const bars = $('.mz-g--phone');
    const said = document.createElement('div');
    document.body.append(said);
    const next = parse({ title: 'About', phone: '', runtime: 'core forms nav' });
    const main = document.importNode(next.querySelector('main')!, true);
    wear(document, next, main);
    expect([document.title, $('main'), $('header'), root.getAttribute('data-mz-runtime')]).toEqual(['About', main, header, 'core forms nav']);
    expect([...document.querySelectorAll('link[rel="canonical"]')].map((link) => link.getAttribute('href'))).toEqual(['https://shop.example/About']);
    expect([bars.isConnected, said.isConnected]).toEqual([false, true]);
    const back = parse({ title: 'Home', lit: 'home' });
    wear(document, back, document.importNode(back.querySelector('main')!, true));
    expect([...document.body.children].map((el) => el.classList[1] ?? el.id)).toEqual(['mz-g--header', 'mz-main', 'mz-g--footer', 'mz-g--phone', '']);
  });
});

describe('nav', () => {
  let pages: Record<string, Page | number | Promise<never>>;
  let runtime: Runtime;
  let undo: Array<() => void>;
  let said: string[];
  let media: string[];
  const fetched = vi.fn();
  const left = { assign: vi.fn(), replace: vi.fn(), reload: vi.fn() };
  const settle = async () => { for (let i = 0; i < 12; i += 1) await Promise.resolve(); };
  let height = 0;

  function listeners(target: EventTarget) {
    const add = target.addEventListener;
    vi.spyOn(target, 'addEventListener').mockImplementation(function (this: EventTarget, ...args: Parameters<typeof add>) {
      undo.push(() => target.removeEventListener(args[0], args[1], args[2]));
      return add.apply(target, args);
    } as typeof add);
  }

  function press(selector: string, more: MouseEventInit = {}) {
    const event = new MouseEvent('click', { bubbles: true, cancelable: true, button: 0, ...more });
    const stop = (e: Event) => { said.push(e.defaultPrevented ? 'ours' : 'the browser’s'); e.preventDefault(); };
    window.addEventListener('click', stop, { once: true });
    $(selector).dispatchEvent(event);
    return said.pop();
  }

  /** The browser's own back or forward: the address and state are the other entry's when it says so. */
  async function arrive(path: string, state: unknown) {
    history.replaceState(state, '', path);
    window.dispatchEvent(new PopStateEvent('popstate', { state }));
    await settle();
  }

  function start(page: Page = { title: 'Home', lit: 'home', main: '<h1>Home</h1><a id="about" href="/about">About</a><a id="wide" href="/wide">Wide</a>' }) {
    show(page);
    // The pages the browser itself loads.
    const place = new Proxy({} as Location, { get: (_, name) => (name in left ? left[name as 'assign'] : Reflect.get(window.location, name) as unknown) });
    const view = new Proxy(window, { get: (of, name) => {
      if (name === 'location') return place;
      const value = Reflect.get(of, name) as unknown;
      return typeof value === 'function' && !('prototype' in value && value.prototype) ? value.bind(of) as unknown : value;
    } });
    Object.defineProperty(document, 'defaultView', { configurable: true, value: view });
    const bus = events(document);
    runtime = { root, ...bus, haptic: () => {} };
    bus.on('page', () => said.push('page'));
    bus.on('page-leaving', () => said.push('page-leaving'));
    init(runtime);
  }

  beforeEach(() => {
    vi.useFakeTimers();
    undo = [];
    said = [];
    media = [];
    height = 0;
    sessionStorage.clear();
    history.replaceState(null, '', '/');
    listeners(document);
    listeners(window);
    vi.spyOn(history, 'go').mockImplementation(() => {});
    Object.values(left).forEach((way) => way.mockReset());
    pages = { '/about': { title: 'About', lit: 'about', main: '<h1>About us</h1><p id="team">Team</p>' }, '/wide': { title: 'Wide', main: '<h1>Wide</h1>' } };
    fetched.mockReset().mockImplementation(async (path: string) => {
      const page = pages[path.split('#')[0]!];
      if (typeof page === 'number') return new Response('no', { status: page });
      if (!page) throw new TypeError('offline');
      return new Response(html(await page), { headers: { 'Content-Type': 'text/html; charset=utf-8' } });
    });
    vi.stubGlobal('fetch', fetched);
    vi.stubGlobal('matchMedia', (query: string) => ({ matches: media.includes(query) }));
    vi.stubGlobal('scrollTo', ({ top }: { top: number }) => { height = top; });
    Object.defineProperty(window, 'scrollY', { configurable: true, get: () => height });
  });

  afterEach(() => {
    undo.forEach((remove) => remove());
    Reflect.deleteProperty(document, 'defaultView');
    Reflect.deleteProperty(document, 'startViewTransition');
    vi.useRealTimers();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('opens a link in place: the page, its address, its top, its name', async () => {
    start();
    const header = $('header');
    height = 700;
    expect(press('#about')).toBe('ours');
    await settle();
    expect([location.pathname, document.title, $('h1').textContent, height]).toEqual(['/about', 'About', 'About us', 0]);
    expect([$('header'), document.activeElement, $('#mz-said').textContent]).toEqual([header, $('main'), 'About']);
    expect([$('#t-home').hasAttribute('aria-current'), $('#t-about').getAttribute('aria-current')]).toEqual([false, 'page']);
    expect([root.dataset.nav, said]).toEqual(['forward', ['page', 'page-leaving']]);
    press('#t-home');
    expect(fetched.mock.calls).toEqual([['/about'], ['/']]);
  });

  it('goes back to the page as it was left, at its height and in its focus, without asking for it again', async () => {
    start();
    const home = $('main');
    const entry = history.state as object;
    height = 700;
    $('#about').focus();
    press('#about');
    await settle();
    $('[data-mz-count]').textContent = '2';
    await arrive('/', entry);
    expect([$('main'), height, document.activeElement, document.title, root.dataset.nav]).toEqual([home, 700, $('#about'), 'Home', 'back']);
    expect([$('#t-home').getAttribute('aria-current'), $('[data-mz-count]').textContent]).toEqual(['page', '2']);
    expect(fetched).toHaveBeenCalledTimes(1);
    // A page left long ago is asked for again.
    vi.advanceTimersByTime(6 * 60_000);
    pages['/about'] = { title: 'About', main: '<h1>New words</h1>' };
    await arrive('/about', { mzKey: 'gone', mzAt: 1 });
    expect([$('h1').textContent, root.dataset.nav, fetched.mock.calls.length]).toEqual(['New words', 'forward', 2]);
  });

  it('leaves to the browser what isn’t a page to open here', async () => {
    start({ main: `<a id="out" href="https://elsewhere.example/">x</a><a id="new" href="/about" target="_blank">x</a><a id="file" href="/about" download>x</a>
      <a id="call" href="tel:+201">x</a><a id="place" href="#t-home">x</a><a id="in" href="/about">x</a>` });
    expect(['#out', '#new', '#file', '#call', '#place'].map((link) => press(link))).toEqual(Array(5).fill('the browser’s'));
    expect(['ctrlKey', 'metaKey', 'shiftKey', 'altKey'].map((held) => press('#in', { [held]: true }))).toEqual(Array(4).fill('the browser’s'));
    expect(press('#in', { button: 1 })).toBe('the browser’s');
    await settle();
    expect([location.pathname, fetched.mock.calls.length]).toEqual(['/', 0]);
  });

  it('has the browser load a page of the old kind, and asks only once for that kind', async () => {
    pages['/product/a'] = { old: true };
    start({ main: '<a id="a" href="/product/a">x</a><a id="b" href="/product/b">x</a>' });
    expect(press('#a')).toBe('ours');
    await settle();
    expect(left.assign.mock.calls).toEqual([['http://localhost:3000/product/a']]);
    expect([press('#a'), press('#b')]).toEqual(['the browser’s', 'the browser’s']);
    start({ main: '<a id="b" href="/product/b">x</a>' }); // the next page of the visit
    expect([press('#b'), fetched.mock.calls.length]).toEqual(['the browser’s', 1]);
  });

  it('has the browser load what it can’t fetch, and what another release drew', async () => {
    pages['/gone'] = 404;
    pages['/new'] = { core: 'bbbb' };
    start({ main: '<a id="gone" href="/gone">x</a><a id="new" href="/new">x</a><a id="off" href="/off">x</a><a id="slow" href="/slow">x</a>' });
    for (const link of ['gone', 'new', 'off']) {
      press(`#${link}`);
      await settle();
    }
    pages['/slow'] = new Promise(() => {});
    press('#slow');
    await vi.advanceTimersByTimeAsync(400);
    expect([root.hasAttribute('data-mz-wait'), left.assign.mock.calls.length]).toEqual([true, 3]);
    await vi.advanceTimersByTimeAsync(10_000);
    expect([root.hasAttribute('data-mz-wait'), left.assign.mock.calls.at(-1)]).toEqual([false, ['http://localhost:3000/slow']]);
    expect(location.pathname).toBe('/');
    await arrive('/gone', null); // there already: only its content is missing
    expect(left.reload).toHaveBeenCalledTimes(1);
  });

  it('follows the last press', async () => {
    start();
    press('#about');
    press('#wide');
    await settle();
    expect([location.pathname, $('h1').textContent, said.filter((name) => name === 'page').length]).toEqual(['/wide', 'Wide', 1]);
  });

  it('fetches ahead once the pointer settles, not for a touch that scrolls or what was sent since', async () => {
    start();
    const point = (type: string) => $('#about').dispatchEvent(new Event(type, { bubbles: true }));
    point('pointerover');
    vi.advanceTimersByTime(40);
    point('pointercancel');
    vi.advanceTimersByTime(100);
    expect(fetched).not.toHaveBeenCalled();
    point('pointerover');
    vi.advanceTimersByTime(80);
    expect(fetched).toHaveBeenCalledTimes(1);
    document.dispatchEvent(new Event('submit'));
    press('#about');
    await settle();
    expect(fetched).toHaveBeenCalledTimes(2);
    expect(location.pathname).toBe('/about');
  });

  it('leaves the overlays’ own steps to them, and passes over those of another page', async () => {
    start();
    const entry = history.state as object;
    const heard = vi.fn();
    window.addEventListener('popstate', heard);
    await arrive('/', { ...entry, mzOverlays: ['menu'] });
    expect([heard.mock.calls.length, said, history.go]).toEqual([1, [], expect.anything()]);
    expect(history.go).not.toHaveBeenCalled();
    await arrive('/about', { mzKey: 'k', mzAt: 1, mzOverlays: ['menu'] });
    expect([heard.mock.calls.length, vi.mocked(history.go).mock.calls]).toEqual([1, [[-1]]]);
  });

  it('takes the place of an overlay’s step when the link is inside one', async () => {
    start();
    const pushed = vi.spyOn(history, 'pushState');
    expect(runtime.visit!($<HTMLAnchorElement>('#about'), true)).toBe(true);
    await settle();
    expect([location.pathname, pushed.mock.calls.length]).toEqual(['/about', 0]);
    expect((history.state as { mzAt: number }).mzAt).toBe(1); // one step in: the page's own back link goes back
  });

  it('plays the theme’s transition, and none with reduced motion, without one, or under an open overlay', async () => {
    const played: string[] = [];
    let end = () => {};
    Object.defineProperty(document, 'startViewTransition', { configurable: true, value: (swap: () => void) => {
      const now = () => root.getAttributeNames().filter((name) => /^data-(nav|mz-(swap|swapped|heading))$/.test(name)).map((name) => name + root.getAttribute(name)).sort().join(' ');
      played.push(now());
      swap();
      played.push(now());
      return { ready: Promise.resolve(), finished: new Promise<void>((resolve) => { end = resolve; }) };
    } });
    start({ main: '<section class="mz-s--page-header"><h1>Home</h1></section><a id="about" href="/about">x</a>' });
    pages['/about'] = { main: '<section class="mz-s--page-header"><h1>About</h1></section>' };
    root.style.setProperty('--mz-page', 'app');
    press('#t-about');
    await settle();
    expect(played).toEqual(['data-mz-heading data-mz-swapapp data-navtab', 'data-mz-heading data-mz-swapapp data-mz-swapped data-navtab']);
    end();
    await settle();
    expect(root.getAttributeNames().filter((name) => name.startsWith('data-mz-s') || name === 'data-mz-heading')).toEqual([]);

    for (const still of ['reduced', 'none', 'overlay']) {
      root.style.setProperty('--mz-page', still === 'none' ? 'none' : 'app');
      media = still === 'reduced' ? ['(prefers-reduced-motion: reduce)'] : [];
      root.toggleAttribute('data-overlay', still === 'overlay');
      const to = location.pathname === '/wide' ? '#t-about' : '#wide';
      if (to === '#wide') $('main').innerHTML = '<a id="wide" href="/wide">x</a>';
      press(to);
      await settle();
      expect([still, played.length, location.pathname]).toEqual([still, 2, to === '#wide' ? '/wide' : '/about']);
    }
    root.style.removeProperty('--mz-page');
  });
});
