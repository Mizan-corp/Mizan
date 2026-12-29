import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { Win } from '../src/core';
import { blocks, entrances, mask, slots } from '../src/motion/enter';
import { pointer } from '../src/motion/pointer';
import { passed, scrollPhotos } from '../src/motion/scroll';

const win = window as unknown as Win;
const SCREEN = 800;
const $ = (selector: string) => document.querySelector<HTMLElement>(selector)!;

/** Where each element sits, from its `data-top`; one without a box (another screen size's) has none. */
function layout() {
  vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (this: Element) {
    const top = Number(this.closest('[data-top]')?.getAttribute('data-top') ?? 0);
    return { top, left: 0, width: 200, height: 100, right: 200, bottom: top + 100, x: 0, y: top, toJSON: () => ({}) } as DOMRect;
  });
  vi.spyOn(Element.prototype, 'getClientRects').mockImplementation(function (this: Element) {
    return (this.closest('[data-gone]') ? [] : [{}]) as unknown as DOMRectList;
  });
}

type Seen = { margin: string; targets: Set<Element>; into: (...elements: Element[]) => void; past: (...elements: Element[]) => void };
let watchers: Seen[] = [];
let media: Record<string, boolean> = {};
let stop: AbortController;

beforeEach(() => {
  vi.useFakeTimers();
  watchers = [];
  media = { '(hover: hover) and (pointer: fine)': true };
  stop = new AbortController();
  for (const target of [window, document, document.documentElement] as EventTarget[]) {
    const add = target.addEventListener.bind(target);
    vi.spyOn(target, 'addEventListener').mockImplementation((name: string, run: unknown, how?: unknown) =>
      add(name, run as EventListener, { ...(typeof how === 'object' ? how : {}), signal: stop.signal }));
  }
  vi.stubGlobal('matchMedia', (query: string) => ({ matches: !!media[query] }));
  vi.stubGlobal('innerHeight', SCREEN);
  vi.stubGlobal('requestAnimationFrame', (run: FrameRequestCallback) => { run(0); return 0; });
  vi.stubGlobal('IntersectionObserver', class {
    targets = new Set<Element>();
    constructor(run: IntersectionObserverCallback, how?: IntersectionObserverInit) {
      const told = (bottom: number) => (...elements: Element[]) => run(elements.map((target) => (
        { target, isIntersecting: true, boundingClientRect: { bottom } }) as unknown as IntersectionObserverEntry), this as unknown as IntersectionObserver);
      watchers.push({ margin: how?.rootMargin ?? '', targets: this.targets, into: told(500), past: told(-10) });
    }
    observe(e: Element) { this.targets.add(e); }
    unobserve(e: Element) { this.targets.delete(e); }
    disconnect() { this.targets.clear(); }
  });
  layout();
});

afterEach(() => {
  stop.abort();
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  document.body.innerHTML = '';
});

const scroll = () => window.dispatchEvent(new Event('scroll'));
const list = (motion: string, top = 2000) => `<section data-mz-motion="${motion}"><div class="mz-wrap" data-top="${top}">
  <div class="mz-head"><h2 class="mz-title">Two words</h2></div><div class="col"><ul data-mz-items><li>1</li><li>2</li><li>3</li></ul></div></div></section>`;

describe('what comes in', () => {
  it('reads the slots the server resolved', () => {
    document.body.innerHTML = list('entrance:rise stagger:items hover:none');
    expect(slots($('section'))).toEqual({ entrance: 'rise', stagger: 'items', hover: 'none' });
  });
  it('is each block, or each item of a list instead of the block that holds it', () => {
    document.body.innerHTML = list('entrance:rise');
    expect(blocks($('section'), true).map((e) => e.tagName + e.className)).toEqual(['DIVmz-head', 'LI', 'LI', 'LI']);
    expect(blocks($('section'), false).map((e) => e.className)).toEqual(['mz-head', 'col']);
  });
  it('is the items when the list itself is the wrap', () => {
    document.body.innerHTML = '<section><ul class="mz-wrap" data-mz-items><li>1</li><li>2</li></ul></section>';
    expect(blocks($('section'), true).length).toBe(2);
  });
});

describe('a list that scrolls sideways', () => {
  it('comes in whole', () => {
    document.body.innerHTML = '<section><ul class="mz-wrap" data-mz-items><li>1</li><li>2</li></ul></section>';
    vi.spyOn($('ul'), 'scrollWidth', 'get').mockReturnValue(900);
    expect(blocks($('section'), true)).toEqual([$('ul')]);
  });
});

describe('entrances', () => {
  it('hide nothing until the visitor scrolls, and then only what is still below the fold', () => {
    document.body.innerHTML = list('entrance:rise stagger:items', 100) + list('entrance:rise stagger:items');
    entrances(win);
    expect(document.querySelectorAll('[data-mz-armed]').length).toBe(0);
    scroll();
    expect($('section').querySelectorAll('[data-mz-armed]').length).toBe(0);
    expect(document.querySelectorAll('[data-mz-armed][data-mz-enter=rise]').length).toBe(4);
  });
  it('wait on the next page for its own first scroll, and don’t play again on one come back to', () => {
    const page = (id: string) => { document.body.innerHTML = `<main id="${id}">${list('entrance:rise stagger:items')}</main>`; return $('main'); };
    let frame = () => {};
    vi.stubGlobal('requestAnimationFrame', (run: () => void) => { frame = run; return 1; });
    const first = page('first');
    const next = entrances(win);
    scroll();
    expect(first.querySelectorAll('[data-mz-armed]').length).toBe(4);
    page('second');
    next();
    scroll(); // the page put at its top, not the visitor
    expect(document.querySelectorAll('[data-mz-armed]').length).toBe(0);
    frame();
    scroll();
    expect(document.querySelectorAll('[data-mz-armed]').length).toBe(4);
    const before = watchers.length;
    $('main').replaceWith(first);
    next();
    frame();
    scroll();
    expect(watchers.length).toBe(before);
  });
  it('play once, a row one after another, and leave the page as it came', () => {
    document.body.innerHTML = list('entrance:rise stagger:items');
    const before = document.body.innerHTML;
    entrances(win);
    scroll();
    const items = [...document.querySelectorAll<HTMLElement>('li')];
    watchers.find((w) => w.targets.has(items[0]!))!.into(...items);
    expect(items.map((e) => e.style.getPropertyValue('--mz-delay'))).toEqual(['', '80ms', '160ms']);
    expect(items.some((e) => e.hasAttribute('data-mz-armed'))).toBe(false);
    watchers.find((w) => w.targets.has($('.mz-head')))!.into($('.mz-head'));
    vi.advanceTimersByTime(3000);
    expect(document.body.innerHTML).toBe(before);
    expect(watchers.every((w) => !w.targets.size)).toBe(true);
    scroll();
    expect(document.querySelectorAll('[data-mz-armed]').length).toBe(0);
  });
  it('a fast scroll past a block leaves it there, not waiting to be scrolled back to', () => {
    document.body.innerHTML = list('entrance:line-reveal stagger:items');
    const before = document.body.innerHTML;
    entrances(win);
    scroll();
    for (const w of watchers) w.past(...w.targets);
    expect(document.body.innerHTML).toBe(before);
    expect(watchers.every((w) => !w.targets.size)).toBe(true);
  });
  it('a headline rises line by line while the rest rises, and gets its own words back', () => {
    document.body.innerHTML = list('entrance:line-reveal stagger:items');
    const title = $('.mz-title');
    title.innerHTML = 'كلمة <span class="mz-accent">تانية</span>';
    const words = title.firstChild;
    entrances(win);
    scroll();
    expect($('.mz-head').hasAttribute('data-mz-armed')).toBe(false);
    expect(title.getAttribute('data-mz-enter')).toBe('line-reveal');
    expect($('li').getAttribute('data-mz-enter')).toBe('rise');
    expect([...title.querySelectorAll('.mz-rw')].map((w) => w.textContent)).toEqual(['كلمة', 'تانية']);
    expect(title.textContent).toBe('كلمة تانية');
    const line = watchers.find((w) => w.targets.has(title))!;
    expect(line.margin).toBe('9999999px 0px -12% 0px');
    line.into(title);
    vi.advanceTimersByTime(3000);
    expect(title.innerHTML).toBe('كلمة <span class="mz-accent">تانية</span>');
    expect(title.firstChild).toBe(words);
  });
  it('leave alone what is switched off, hidden on this screen, or in use', () => {
    document.body.innerHTML = list('entrance:none stagger:items') + '<div data-gone>' + list('entrance:rise') + '</div>'
      + '<section data-mz-motion="entrance:rise"><div class="mz-wrap" data-top="2000"><form><input id="now"></form></div></section>';
    $('#now').focus();
    entrances(win);
    scroll();
    expect(document.querySelectorAll('[data-mz-armed]').length).toBe(0);
  });
  it('do nothing for a visitor who asked for less motion', () => {
    media['(prefers-reduced-motion: reduce)'] = true;
    document.body.innerHTML = list('entrance:line-reveal stagger:items');
    const before = document.body.innerHTML;
    entrances(win);
    scroll();
    expect(document.body.innerHTML).toBe(before);
  });
});

describe('a masked headline', () => {
  it('keeps the spaces between words, and one word a line has its line’s delay', () => {
    document.body.innerHTML = '<h2>One  two\n three</h2>';
    const back = mask($('h2'));
    expect($('h2').textContent).toBe('One  two\n three');
    back();
    expect($('h2').innerHTML).toBe('One  two\n three');
  });
});

describe('photos tied to the scroll', () => {
  const photo = (preset: string) => `<section data-mz-motion="scroll:${preset}"><div data-mz-photo data-top="400"><img></div></section>`;
  it('go from 0 to 1 as they pass through the screen', () => {
    expect([passed(800, 200, 800), passed(300, 200, 800), passed(-200, 200, 800), passed(-900, 200, 800)]).toEqual([0, 0.5, 1, 1]);
  });
  it('are left to the browser where it can', () => {
    vi.stubGlobal('CSS', { supports: () => true });
    document.body.innerHTML = photo('photo-settle');
    scrollPhotos(win);
    expect(watchers.length).toBe(0);
  });
  it('elsewhere get the same numbers from here', () => {
    vi.stubGlobal('CSS', { supports: () => false });
    document.body.innerHTML = photo('photo-settle') + photo('parallax-soft');
    const next = scrollPhotos(win);
    const images = [...document.querySelectorAll('img')];
    watchers[0]!.into(...images);
    expect(images.map((i) => i.style.getPropertyValue('--mz-p'))).toEqual(['0.9877', '0.4444']);
    document.body.innerHTML = photo('photo-settle'); // the next page's
    next();
    expect([watchers.length, watchers[0]!.targets.has($('img'))]).toEqual([1, true]);
  });
});

describe('what follows the pointer', () => {
  const at = (element: Element, x: number, y: number) => element.dispatchEvent(new MouseEvent('pointermove', { bubbles: true, clientX: x, clientY: y }));
  const cards = (preset: string) => `<section data-mz-motion="pointer:${preset}"><ul data-mz-items><li data-top="0"><a class="mz-link--primary">1</a></li><li data-top="0">2</li></ul></section>`;
  it('a light on the card under it', () => {
    document.body.innerHTML = cards('spotlight');
    pointer(win);
    at($('a'), 50, 25);
    expect([$('li').style.getPropertyValue('--mz-x'), $('li').style.getPropertyValue('--mz-y')]).toEqual(['50px', '25px']);
  });
  it('a card tilts at most 2° and 2.5° each way, and goes back when left', () => {
    document.body.innerHTML = cards('tilt');
    pointer(win);
    at($('li'), 200, 0);
    expect([$('li').style.getPropertyValue('--mz-rx'), $('li').style.getPropertyValue('--mz-ry')]).toEqual(['2.00deg', '2.50deg']);
    at($('li:last-child'), 100, 50);
    expect($('li').style.getPropertyValue('--mz-rx')).toBe('');
    document.documentElement.dispatchEvent(new Event('pointerleave'));
    expect($('li:last-child').style.getPropertyValue('--mz-rx')).toBe('');
  });
  it('a button is pulled a little', () => {
    document.body.innerHTML = cards('magnetic');
    pointer(win);
    at($('a'), 200, 100);
    expect([$('a').style.getPropertyValue('--mz-tx'), $('a').style.getPropertyValue('--mz-ty')]).toEqual(['18.0px', '15.0px']);
  });
  it('nothing for a finger, for less motion, or where no section asks', () => {
    for (const [query, value, preset] of [['(hover: hover) and (pointer: fine)', false, 'tilt'], ['(prefers-reduced-motion: reduce)', true, 'tilt'], ['', false, 'none']] as const) {
      media = { '(hover: hover) and (pointer: fine)': true, [query]: value };
      document.body.innerHTML = cards(preset);
      pointer(win);
      at($('li'), 200, 0);
      expect($('li').getAttribute('style')).toBeNull();
    }
  });
});
