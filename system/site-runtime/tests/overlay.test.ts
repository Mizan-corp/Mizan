// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { events } from '../src/core';
import type { Runtime } from '../src/runtime';

const PAGE = `
  <a id="open-menu" href="#menu" data-mz-open="menu">Menu</a>
  <a id="open-cart" href="/cart" data-mz-open="cart">Cart</a>
  <a id="open-gone" href="/gone" data-mz-open="gone">Gone</a>
  <div><a id="open-more" href="/more" data-mz-open="more">More</a>
    <div id="more" data-mz-overlay="dropdown" hidden><a id="more-1" href="/1">One</a></div></div>
  <button id="outside" type="button">Outside</button>
  <dialog id="menu" data-mz-overlay="side-drawer" data-mz-phone="bottom-sheet">
    <a id="close-menu" href="#main" data-mz-close>Close</a>
    <a id="about" href="/about" data-mz-item>About</a>
    <a id="place" href="#main" data-mz-item>Main</a>
    <a id="call" href="tel:+201000000000">Call</a>
    <a id="cart-in-menu" href="/cart" data-mz-open="cart">Cart</a>
  </dialog>
  <dialog id="cart" data-mz-overlay="side-drawer"><a id="close-cart" href="#main" data-mz-close>Close</a></dialog>`;

const root = document.documentElement;
const $ = <T extends HTMLElement = HTMLElement>(id: string) => document.getElementById(id) as T;
const isOpen = (id: string) => $(id).hasAttribute('data-open');

let runtime: Runtime;
let phone = false;
let steps: number[] = [];
const replaced = vi.fn();
let undo: Array<() => void> = [];

// Each test starts its own module on the same page, so the listeners of the last one go first.
function listeners(target: EventTarget) {
  const add = target.addEventListener;
  vi.spyOn(target, 'addEventListener').mockImplementation(function (this: EventTarget, ...args: Parameters<typeof add>) {
    undo.push(() => target.removeEventListener(args[0], args[1], args[2]));
    return add.apply(target, args);
  } as typeof add);
}

function click(target: Element, init: MouseEventInit = {}) {
  target.dispatchEvent(new Event('pointerdown', { bubbles: true }));
  const event = new MouseEvent('click', { bubbles: true, cancelable: true, button: 0, ...init });
  target.dispatchEvent(event);
  return event;
}

function key(target: Element, name: string) {
  const event = new KeyboardEvent('keydown', { key: name, bubbles: true, cancelable: true });
  target.dispatchEvent(event);
  return event;
}

/** The entry a back or forward press lands on. */
function arrive(ids: string[]) {
  history.replaceState(ids.length ? { mzOverlays: ids } : null, '');
  window.dispatchEvent(new PopStateEvent('popstate', { state: history.state }));
}

async function start(html = PAGE) {
  document.body.innerHTML = html;
  const module = await import('../src/modules/overlay');
  module.init(runtime);
}

beforeEach(() => {
  undo = [];
  steps = [];
  phone = false;
  for (const name of root.getAttributeNames()) root.removeAttribute(name);
  history.replaceState(null, '', '/');
  listeners(document);
  listeners(window);
  vi.spyOn(history, 'go').mockImplementation((delta) => { steps.push(delta ?? 0); });
  Object.defineProperty(window, 'matchMedia', { configurable: true, value: () => ({ matches: phone }) });
  Object.defineProperty(window, 'CSS', { configurable: true, value: { supports: () => true } });
  // jsdom has the element without its modal methods.
  Object.assign(HTMLDialogElement.prototype, {
    showModal(this: HTMLDialogElement) { this.setAttribute('open', ''); },
    close(this: HTMLDialogElement) { this.removeAttribute('open'); this.dispatchEvent(new Event('close')); },
  });
  vi.spyOn(HTMLElement.prototype, 'getClientRects').mockReturnValue([{}] as unknown as DOMRectList);
  runtime = { root, ...events(document), haptic: () => {} };
  replaced.mockReset();
});

afterEach(() => {
  undo.forEach((remove) => remove());
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe('a modal overlay', () => {
  it('opens from its opener, locks the page, and closes back to it', async () => {
    await start();
    expect($('open-menu').getAttribute('aria-expanded')).toBe('false');
    expect($('open-menu').getAttribute('aria-controls')).toBe('menu');
    expect($('open-menu').getAttribute('role')).toBe('button');
    expect($('open-cart').hasAttribute('role')).toBe(false); // it is still a link to the cart page

    expect(click($('open-menu')).defaultPrevented).toBe(true);
    expect($<HTMLDialogElement>('menu').open && isOpen('menu')).toBe(true);
    expect($('open-menu').getAttribute('aria-expanded')).toBe('true');
    expect(root.hasAttribute('data-overlay')).toBe(true);
    expect($('about').style.getPropertyValue('--mz-i')).toBe('0');
    expect($('place').style.getPropertyValue('--mz-i')).toBe('1');

    click($('close-menu'));
    expect($<HTMLDialogElement>('menu').open || isOpen('menu')).toBe(false);
    expect(root.hasAttribute('data-overlay')).toBe(false);
    expect(document.activeElement).toBe($('open-menu'));
  });

  it('closes on Escape, on a tap beside it, and not on a drag that ends beside it', async () => {
    await start();
    const menu = $<HTMLDialogElement>('menu');
    vi.spyOn(menu, 'getBoundingClientRect').mockReturnValue({ left: 0, right: 300, top: 0, bottom: 800 } as DOMRect);
    click($('open-menu'));
    const cancel = new Event('cancel', { cancelable: true });
    menu.dispatchEvent(cancel);
    expect([cancel.defaultPrevented, isOpen('menu')]).toEqual([true, false]);

    click($('open-menu'));
    $('about').dispatchEvent(new Event('pointerdown', { bubbles: true }));
    menu.dispatchEvent(new MouseEvent('click', { bubbles: true, clientX: 500, clientY: 100 }));
    expect(isOpen('menu')).toBe(true);
    click(menu, { clientX: 100, clientY: 100 });
    expect(isOpen('menu')).toBe(true);
    click(menu, { clientX: 500, clientY: 100 });
    expect(isOpen('menu')).toBe(false);
  });

  it('stacks: each closing returns to the one below', async () => {
    await start();
    click($('open-menu'));
    click($('cart-in-menu'));
    expect([isOpen('menu'), isOpen('cart')]).toEqual([true, true]);
    click($('close-cart'));
    expect([isOpen('menu'), isOpen('cart')]).toEqual([true, false]);
    expect(root.hasAttribute('data-overlay')).toBe(true);
    expect(document.activeElement).toBe($('cart-in-menu'));
  });

  it('leaves alone a link with nothing to open, and a click for a new tab', async () => {
    await start();
    document.addEventListener('click', (event) => event.preventDefault()); // jsdom can't navigate
    click($('open-gone'));
    click($('open-cart'), { ctrlKey: true });
    expect([isOpen('menu'), isOpen('cart')]).toEqual([false, false]);
  });

  it('waits for the way out where CSS cannot keep it on screen', async () => {
    Object.defineProperty(window, 'CSS', { configurable: true, value: { supports: () => false } });
    await start();
    const menu = $<HTMLDialogElement>('menu');
    let end = () => {};
    Object.assign(menu, { getAnimations: () => [{ finished: new Promise<void>((resolve) => { end = resolve; }) }] });
    click($('open-menu'));
    click($('close-menu'));
    expect([menu.open, isOpen('menu')]).toEqual([true, false]);
    end();
    await vi.waitFor(() => expect(menu.open).toBe(false));
    expect(document.activeElement).toBe($('open-menu'));
  });

  it('opened again while it leaves, it stays', async () => {
    Object.defineProperty(window, 'CSS', { configurable: true, value: { supports: () => false } });
    await start();
    click($('open-menu'));
    click($('close-menu'));
    click($('open-menu'));
    await new Promise((resolve) => { setTimeout(resolve, 20); });
    expect($<HTMLDialogElement>('menu').open && isOpen('menu')).toBe(true);
  });

  it('closes when the new width hides it, so the page is never locked behind nothing', async () => {
    await start();
    click($('open-menu'));
    vi.spyOn($('menu'), 'getClientRects').mockReturnValue([] as unknown as DOMRectList);
    window.dispatchEvent(new Event('resize'));
    expect(root.hasAttribute('data-overlay')).toBe(false);
  });

  it('answers to the other modules, and tells them', async () => {
    await start();
    const heard: unknown[] = [];
    runtime.on('overlay-opened', (detail) => heard.push(['opened', detail]));
    runtime.on('overlay-closed', (detail) => heard.push(['closed', detail]));
    runtime.emit('open-overlay', { id: 'cart' });
    runtime.emit('open-overlay', { id: 'outside' }); // not an overlay
    runtime.emit('close-overlay', { id: 'cart' });
    expect(heard).toEqual([['opened', { id: 'cart' }], ['closed', { id: 'cart' }]]);
  });
});

describe('on a phone', () => {
  beforeEach(() => { phone = true; });

  it('takes its phone preset, and a history entry the back button closes', async () => {
    await start();
    click($('open-menu'));
    expect($('menu').dataset.mzAs).toBe('bottom-sheet');
    expect(history.state).toEqual({ mzOverlays: ['menu'] });
    click($('cart-in-menu'));
    expect(history.state).toEqual({ mzOverlays: ['menu', 'cart'] });
    arrive(['menu']);
    expect([isOpen('menu'), isOpen('cart')]).toEqual([true, false]);
    arrive([]);
    expect(isOpen('menu')).toBe(false);
    expect(steps).toEqual([]);
    arrive(['menu']); // forward
    expect(isOpen('menu')).toBe(true);
  });

  it('closed any other way, it takes its entry with it', async () => {
    await start();
    click($('open-menu'));
    click($('close-menu'));
    expect(steps).toEqual([-1]);
    arrive([]);
    expect(isOpen('menu')).toBe(false);
  });

  it('keeps no entry on a computer', async () => {
    phone = false;
    await start();
    click($('open-menu'));
    expect([$('menu').dataset.mzAs, history.state]).toEqual(['side-drawer', null]);
    click($('close-menu'));
    expect(steps).toEqual([]);
  });

  it('a page shown again starts with nothing open and no dead step', async () => {
    history.replaceState({ mzOverlays: ['menu'] }, '');
    await start();
    expect([isOpen('menu'), steps]).toEqual([false, [-1]]);
    history.replaceState(null, '');
    click($('open-menu'));
    window.dispatchEvent(Object.assign(new Event('pageshow'), { persisted: true }));
    expect([isOpen('menu'), steps]).toEqual([false, [-1, -1]]);
  });

  it('a phone call from the menu leaves it open; a link to this page closes it', async () => {
    await start();
    click($('open-menu'));
    const replaceState = vi.spyOn(history, 'replaceState');
    expect(click($('call')).defaultPrevented).toBe(false);
    expect(isOpen('menu')).toBe(true);
    expect(click($('place')).defaultPrevented).toBe(true);
    expect([isOpen('menu'), location.hash, steps]).toEqual([false, '#main', []]);
    expect(replaceState).toHaveBeenCalledWith({}, '');
    window.dispatchEvent(new PopStateEvent('popstate', { state: history.state })); // as Safari sends it
    expect(isOpen('menu')).toBe(false);
  });
});

describe('opened by its link before the module loaded', () => {
  it('opens for real, and the address drops the hash', async () => {
    history.replaceState(null, '', '/#menu');
    await start();
    expect([isOpen('menu'), location.hash]).toEqual([true, '']);
  });
});

describe('a dropdown', () => {
  it('opens beside its opener without locking the page, and closes with it', async () => {
    await start();
    click($('open-more'));
    expect([$('more').hidden, isOpen('more'), root.hasAttribute('data-overlay')]).toEqual([false, true, false]);
    click($('open-more'));
    await vi.waitFor(() => expect($('more').hidden).toBe(true));
    expect($('open-more').getAttribute('aria-expanded')).toBe('false');
  });

  it('works by keyboard: down to its first link, Escape back to its opener', async () => {
    await start();
    $('open-more').focus();
    key($('open-more'), 'ArrowDown');
    expect(document.activeElement).toBe($('more-1'));
    key($('more-1'), 'Escape');
    expect([isOpen('more'), document.activeElement]).toEqual([false, $('open-more')]);
  });

  it('closes when the pointer or the focus goes elsewhere, or a modal opens', async () => {
    await start();
    click($('open-more'));
    $('outside').dispatchEvent(new Event('pointerdown', { bubbles: true }));
    expect(isOpen('more')).toBe(false);
    click($('open-more'));
    $('outside').focus();
    expect(isOpen('more')).toBe(false);
    click($('open-more'));
    runtime.emit('open-overlay', { id: 'menu' });
    expect([isOpen('more'), isOpen('menu')]).toEqual([false, true]);
  });
});

describe('toasts', () => {
  const shown = () => [...document.querySelectorAll('.mz-toast[data-open] .mz-toast-text')].map((el) => el.textContent);

  it('are read out, show their text as text, and leave after 3.2 s', async () => {
    vi.useFakeTimers();
    await start();
    expect(document.querySelector('.mz-toasts')?.getAttribute('role')).toBe('status');
    runtime.emit('toast', { text: '<b>Saved</b>', kind: 'saved' });
    expect(shown()).toEqual(['<b>Saved</b>']);
    vi.advanceTimersByTime(3199);
    expect(shown()).toHaveLength(1);
    vi.advanceTimersByTime(1);
    expect(shown()).toEqual([]);
    await vi.runAllTimersAsync();
    expect(document.querySelector('.mz-toast')).toBeNull();
  });

  it('say the site\'s own words for what happened when they are given none', async () => {
    await start(`${PAGE}<div data-mz-toasts data-text-added="في السلة"></div>`);
    runtime.emit('toast', { kind: 'added' });
    runtime.emit('toast', { kind: 'unknown' });
    expect(shown()).toEqual(['في السلة']);
    expect(document.querySelectorAll('.mz-toasts')).toHaveLength(1);
  });

  it('are at most three, the oldest leaving first', async () => {
    await start();
    for (const text of ['1', '2', '3', '4']) runtime.emit('toast', { text });
    expect(shown()).toEqual(['2', '3', '4']);
  });

  it('with an action stay 5 s, wait under the pointer, and can open an overlay', async () => {
    vi.useFakeTimers();
    await start();
    runtime.emit('toast', { text: 'Added', action: { label: 'View cart', href: '/cart', open: 'cart' } });
    const toast = document.querySelector('.mz-toast')!;
    vi.advanceTimersByTime(4000);
    toast.dispatchEvent(new Event('pointerenter'));
    vi.advanceTimersByTime(60_000);
    expect(shown()).toEqual(['Added']);
    toast.dispatchEvent(new Event('pointerleave'));
    click(toast.querySelector('a')!);
    expect([isOpen('cart'), shown()]).toEqual([true, []]);
  });

  it('show inside the open dialog, and go back to the page when it closes', async () => {
    await start();
    click($('open-menu'));
    runtime.emit('toast', { text: 'Added' });
    expect($('menu').querySelector('.mz-toasts')).not.toBeNull();
    click($('close-menu'));
    expect(document.querySelector('.mz-toasts')?.parentElement).toBe(document.body);
    expect(shown()).toEqual(['Added']);
  });
});

describe('a browser without <dialog>', () => {
  it('keeps the openers as links', async () => {
    Object.assign(HTMLDialogElement.prototype, { showModal: undefined });
    await start();
    expect(root.hasAttribute('data-mz-overlays')).toBe(false);
    expect($('open-menu').hasAttribute('role')).toBe(false);
  });
});

describe('when the next page takes this one\'s place', () => {
  it('hands its links to `nav`, and leaves without a step back once the page is there', async () => {
    phone = true;
    await start();
    const visit = vi.fn(() => true);
    runtime.visit = visit;
    click($('open-menu'));
    expect(click($('about')).defaultPrevented).toBe(true);
    expect(visit).toHaveBeenCalledWith($('about'), true); // in place of the drawer's own entry
    expect(isOpen('menu')).toBe(true); // it hides the change until then
    runtime.emit('page-leaving');
    expect([isOpen('menu'), root.hasAttribute('data-overlay'), steps]).toEqual([false, false, []]);
  });

  it('makes ready the openers it brings', async () => {
    await start();
    click($('open-menu'));
    $('outside').outerHTML = '<a id="new-menu" href="#menu" data-mz-open="menu">Menu</a><a id="new-cart" href="/cart" data-mz-open="cart">Cart</a>';
    runtime.emit('page');
    expect(['new-menu', 'new-cart'].map((id) => $(id).getAttribute('aria-expanded'))).toEqual(['true', 'false']);
    expect([$('new-menu').getAttribute('aria-controls'), $('new-menu').getAttribute('role')]).toEqual(['menu', 'button']);
  });
});
