import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { events } from '../src/core';
import { init as startCarousel } from '../src/modules/carousel';
import { init as startCart } from '../src/modules/cart';

const settle = () => new Promise((done) => setTimeout(done, 0));
const said: Array<[string, unknown]> = [];
let stop: AbortController;

function start(init: typeof startCart) {
  const bus = events(document);
  bus.on('toast', (detail) => said.push(['toast', detail]));
  bus.on('cart', (detail) => said.push(['cart', detail]));
  void init({ root: document.documentElement, ...bus, haptic: () => {} });
}

beforeEach(() => {
  said.length = 0;
  stop = new AbortController();
  const add = document.addEventListener.bind(document);
  vi.spyOn(document, 'addEventListener').mockImplementation((name: string, run: EventListenerOrEventListenerObject) =>
    add(name, run, { signal: stop.signal }));
});

afterEach(() => {
  stop.abort();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe('cart', () => {
  const button = () => document.querySelector('button')!;
  const badge = () => document.querySelector<HTMLElement>('[data-mz-count]')!;
  const fetched = vi.fn();

  async function press(status: number, body: unknown) {
    fetched.mockReset().mockImplementation(async () => new Response(typeof body === 'string' ? body : JSON.stringify(body), { status }));
    vi.stubGlobal('fetch', fetched);
    document.body.innerHTML = `<span data-mz-count="cart" hidden></span>
      <div data-mz-cart='{"href":"/cart","label":"Cart","stock":"Not enough left"}'>
      <form action="/cart/shop/home/add?lang=en" method="post" data-mz-add><input type="hidden" name="product" value="p1"><button>Add</button></form></div>`;
    start(startCart);
    const event = new SubmitEvent('submit', { bubbles: true, cancelable: true });
    document.querySelector('form')!.dispatchEvent(event);
    expect(event.defaultPrevented).toBe(true);
    await settle();
    await settle();
  }

  it('adds in place, ticks the button, updates the count and leads to the cart', async () => {
    await press(200, { count: 3 });
    const [address, sent] = fetched.mock.calls[0];
    expect(address).toContain('/cart/shop/home/add?lang=en');
    expect(String(sent.body)).toBe('product=p1');
    expect(sent.headers.Accept).toBe('application/json');
    expect([badge().textContent, badge().hidden]).toEqual(['3', false]);
    expect(button().hasAttribute('data-added')).toBe(true);
    expect(button().hasAttribute('aria-busy')).toBe(false);
    expect(said).toEqual([['cart', { count: 3 }], ['toast', { kind: 'added', action: { href: '/cart', label: 'Cart' } }]]);
  });

  it('says why the shop refused, and counts nothing', async () => {
    await press(409, { error: 'stock' });
    expect(said).toEqual([['toast', { kind: 'error', text: 'Not enough left' }]]);
    expect([badge().hidden, button().hasAttribute('data-added')]).toEqual([true, false]);
  });

  it('says why a site that is closed took nothing, in the page’s language', async () => {
    const closed = { detail: 'closed', said: { ar: 'الموقع مقفول', en: 'The site is closed' } };
    document.documentElement.lang = 'en';
    await press(503, closed);
    expect(said.at(-1)).toEqual(['toast', { kind: 'error', text: 'The site is closed' }]);
    document.documentElement.lang = 'ar';
    await press(503, closed);
    expect(said.at(-1)).toEqual(['toast', { kind: 'error', text: 'الموقع مقفول' }]);
    await press(503, '<html>');
    expect(said.at(-1)).toEqual(['toast', { kind: 'error', text: undefined }]);
  });

  it('has the page’s own words when the answer is not the cart’s', async () => {
    await press(429, '<html>');
    expect(said).toEqual([['toast', { kind: 'error', text: undefined }]]);
    await press(200, '<html>');
    expect(said.at(-1)).toEqual(['toast', { kind: 'error' }]);
  });
});

describe('carousel', () => {
  const track = () => document.querySelector<HTMLElement>('[data-mz-track]')!;
  const off = () => [...document.querySelectorAll<HTMLButtonElement>('[data-mz-go]')].map((arrow) => arrow.disabled);

  function strip(dir: 'rtl' | 'ltr', width: number, scrolled = 0) {
    vi.stubGlobal('matchMedia', () => ({ matches: false }));
    document.body.innerHTML = `<div data-mz-carousel><ul data-mz-track style="direction:${dir}"><li>1</li></ul>
      <button data-mz-go="-1" disabled></button><button data-mz-go="1" disabled></button></div>`;
    Object.defineProperties(track(), { scrollWidth: { value: width }, clientWidth: { value: 500 } });
    track().scrollLeft = scrolled;
    track().scrollBy = vi.fn();
    start(startCarousel);
  }

  it('starts on the next page’s list, and once on one come back to', () => {
    strip('ltr', 1000);
    const list = document.querySelector('[data-mz-carousel]')!;
    list.replaceWith(list.cloneNode(true));
    Object.defineProperties(track(), { scrollWidth: { value: 1000 }, clientWidth: { value: 500 } });
    track().scrollBy = vi.fn();
    document.dispatchEvent(new CustomEvent('mz:page'));
    document.dispatchEvent(new CustomEvent('mz:page'));
    expect(off()).toEqual([true, false]);
    document.querySelector<HTMLElement>('[data-mz-go="1"]')!.click();
    expect(vi.mocked(track().scrollBy)).toHaveBeenCalledTimes(1);
  });

  it('offers an arrow only where there is more to see', () => {
    strip('ltr', 500);
    expect(off()).toEqual([true, true]);
    strip('ltr', 1000);
    expect(off()).toEqual([true, false]);
    track().scrollLeft = 200;
    track().dispatchEvent(new Event('scroll'));
    expect(off()).toEqual([false, false]);
    strip('rtl', 1000, -500);
    expect(off()).toEqual([false, true]);
  });

  it('moves the way the page reads', () => {
    strip('rtl', 1000);
    document.querySelector<HTMLButtonElement>('[data-mz-go="1"]')!.click();
    expect(track().scrollBy).toHaveBeenCalledWith({ left: -400, behavior: 'smooth' });
    strip('ltr', 1000);
    document.querySelector<HTMLButtonElement>('[data-mz-go="1"]')!.click();
    expect(track().scrollBy).toHaveBeenCalledWith({ left: 400, behavior: 'smooth' });
  });
});
