import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { backLinks, backToTop, boot, events, haptics, load, pageState, scrollDirection, wanted } from '../src/core';
import type { Runtime } from '../src/runtime';

const BASE = 'https://shop.example/_m/0123456789abcdef/core.js';

function runtime(): Runtime {
  return { root: document.documentElement, ...events(document), haptic: () => {} };
}

function metrics(y: number, screen: number, page: number) {
  Object.defineProperty(window, 'scrollY', { value: y, configurable: true });
  Object.defineProperty(window, 'innerHeight', { value: screen, configurable: true });
  Object.defineProperty(document.documentElement, 'scrollHeight', { value: page, configurable: true });
}

function click(target: Element, init: MouseEventInit = {}) {
  const event = new MouseEvent('click', { bubbles: true, cancelable: true, button: 0, ...init });
  target.dispatchEvent(event);
  return event;
}

beforeEach(() => {
  const root = document.documentElement;
  for (const name of root.getAttributeNames()) root.removeAttribute(name);
  document.body.innerHTML = '';
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe('wanted', () => {
  it('takes the names the page and its elements give, that the build holds, once each', () => {
    document.documentElement.setAttribute('data-mz-runtime', 'core share carousel');
    document.body.innerHTML = '<details data-mz-runtime="share"></details><div data-mz-runtime="  nav "></div>';
    expect(wanted(document, ['core', 'nav', 'share'])).toEqual(['nav', 'share']);
  });

  it('never loads core twice, a name outside the build or anything that is not a module name', () => {
    document.body.innerHTML = '<div data-mz-runtime="core ../x Share https://evil.example/x carousel"></div>';
    expect(wanted(document, ['core', 'share'])).toEqual([]);
  });
});

describe('load', () => {
  it('imports each module from beside core and starts it with the runtime', async () => {
    const started: string[] = [];
    const urls: string[] = [];
    const rt = runtime();
    await load(['nav', 'share'], BASE, rt, async (url) => {
      urls.push(url);
      return { init: (given: Runtime) => { expect(given).toBe(rt); started.push(url); } };
    });
    expect(urls).toEqual(['https://shop.example/_m/0123456789abcdef/nav.js',
                          'https://shop.example/_m/0123456789abcdef/share.js']);
    expect(started).toHaveLength(2);
  });

  it('reports a module that fails and keeps the others', async () => {
    const error = vi.spyOn(console, 'error').mockImplementation(() => {});
    const started: string[] = [];
    await load(['broken', 'share'], BASE, runtime(), async (url) => {
      if (url.endsWith('/broken.js')) throw new Error('offline');
      return { init: () => { started.push(url); } };
    });
    expect(started).toEqual(['https://shop.example/_m/0123456789abcdef/share.js']);
    expect(error).toHaveBeenCalledOnce();
    expect(String(error.mock.calls[0][0])).toContain('broken');
  });
});

describe('events', () => {
  it('emits mz:<name> on the document and stops listening when asked', () => {
    const { emit, on } = events(document);
    const heard: unknown[] = [];
    const stop = on('cart', (detail) => heard.push(detail));
    emit('cart', { count: 2 });
    stop();
    emit('cart', { count: 3 });
    expect(heard).toEqual([{ count: 2 }]);
  });
});

describe('haptics', () => {
  function pointer(coarse: boolean) {
    window.matchMedia = ((query: string) => ({ matches: coarse && query === '(pointer: coarse)' })) as never;
  }

  it('vibrates 8 ms on touch screens', () => {
    pointer(true);
    const vibrate = vi.fn(() => true);
    Object.defineProperty(window.navigator, 'vibrate', { value: vibrate, configurable: true });
    haptics(window)();
    expect(vibrate).toHaveBeenCalledWith(8);
  });

  it('stays still under a mouse', () => {
    pointer(false);
    const vibrate = vi.fn(() => true);
    Object.defineProperty(window.navigator, 'vibrate', { value: vibrate, configurable: true });
    haptics(window)();
    expect(vibrate).not.toHaveBeenCalled();
  });
});

describe('pageState', () => {
  const root = () => document.documentElement;

  it('marks a page scrolled past 8 px', () => {
    metrics(0, 800, 1000);
    const update = pageState(window);
    expect(root().hasAttribute('data-scrolled')).toBe(false);
    metrics(9, 800, 1000);
    update();
    expect(root().hasAttribute('data-scrolled')).toBe(true);
  });

  it('marks a page taller than 2.5 screens long', () => {
    metrics(0, 800, 2000);
    const update = pageState(window);
    expect(root().hasAttribute('data-long')).toBe(false);
    metrics(0, 800, 2001);
    update();
    expect(root().hasAttribute('data-long')).toBe(true);
  });

  it('marks far only past 1.5 screens on a page taller than 3', () => {
    metrics(1201, 800, 2400);
    const update = pageState(window);
    expect(root().hasAttribute('data-far')).toBe(false);
    metrics(1201, 800, 2401);
    update();
    expect(root().hasAttribute('data-far')).toBe(true);
    metrics(1200, 800, 2401);
    update();
    expect(root().hasAttribute('data-far')).toBe(false);
  });
});

describe('scrollDirection', () => {
  it('marks the way down past 64 px, and the turn back', () => {
    metrics(0, 800, 5000);
    const update = scrollDirection(window);
    const at = (y: number) => { metrics(y, 800, 5000); update(); return document.documentElement.hasAttribute('data-down'); };
    expect([at(40), at(60), at(120), at(300)]).toEqual([false, false, true, true]);
    expect([at(296), at(293)]).toEqual([true, true]); // a small move back is not a turn
    expect([at(280), at(300)]).toEqual([false, true]);
    expect(at(30)).toBe(false);
  });
});

describe('backLinks', () => {
  const press = (referrer: string, init?: MouseEventInit) => {
    Object.defineProperty(document, 'referrer', { value: referrer, configurable: true });
    const back = vi.spyOn(history, 'back').mockImplementation(() => {});
    history.pushState(null, '', '/here');
    document.body.innerHTML = '<a id="back" href="/shop" data-mz-back><i id="arrow"></i></a>';
    const root = new EventTarget();
    // Its own window, so no earlier test's listener answers.
    backLinks({ document: { addEventListener: root.addEventListener.bind(root), referrer }, history, location } as never);
    const event = new MouseEvent('click', { cancelable: true, button: 0, ...init });
    Object.defineProperty(event, 'target', { value: document.getElementById('arrow') });
    root.dispatchEvent(event);
    return [event.defaultPrevented, back.mock.calls.length];
  };

  it('goes back in the history when the visitor came from this site', () => {
    expect(press(`${location.origin}/shop`)).toEqual([true, 1]);
  });

  it('goes back too when they moved here in place, whatever brought them to the site', () => {
    const push = history.pushState.bind(history);
    vi.spyOn(history, 'pushState').mockImplementation((_, ...where) => push({ mzAt: 2 }, ...where));
    expect(press('https://www.google.com/')).toEqual([true, 1]);
  });

  it('stays a link to the page above when they came from elsewhere, or straight', () => {
    expect(press('https://www.google.com/')).toEqual([false, 0]);
    expect(press('')).toEqual([false, 0]);
    expect(press(`${location.origin}/shop`, { ctrlKey: true })).toEqual([false, 0]);
  });
});

describe('backToTop', () => {
  const press = (reduced: boolean, runtime?: Pick<Runtime, 'glide'>) => {
    document.body.innerHTML = '<main id="mz-main" tabindex="-1"></main><a id="top" href="#mz-main" data-mz-top></a>';
    const listeners = new EventTarget();
    const frames: FrameRequestCallback[] = [];
    const places: number[] = [];
    backToTop({
      document: { addEventListener: listeners.addEventListener.bind(listeners), getElementById: (id: string) => document.getElementById(id), documentElement: document.documentElement },
      matchMedia: () => ({ matches: reduced }), getComputedStyle: () => ({ getPropertyValue: () => '1' }),
      requestAnimationFrame: (f: FrameRequestCallback) => frames.push(f), scrollTo: (_: number, y: number) => places.push(y),
      scrollY: 2000, performance: { now: () => 0 }, addEventListener: listeners.addEventListener.bind(listeners), removeEventListener: listeners.removeEventListener.bind(listeners),
    } as never, runtime);
    const event = new MouseEvent('click', { cancelable: true, button: 0 });
    Object.defineProperty(event, 'target', { value: document.getElementById('top') });
    listeners.dispatchEvent(event);
    const at = (ms: number) => { frames.shift()?.(ms); return places[places.length - 1]; };
    return { at, places, frames, listeners };
  };

  it('goes through what moves the page, where something does', () => {
    const glide = vi.fn();
    const { frames, places } = press(false, { glide });
    expect(glide.mock.calls).toEqual([[0, 1100]]);
    expect([frames.length, places.length]).toEqual([0, 0]);
    expect(press(true, { glide }).places).toEqual([0]); // reduced motion: at once
  });

  it('arrives in 1.1 s, slowing down, with the content focused', () => {
    const { at, frames } = press(false);
    expect(document.activeElement?.id).toBe('mz-main');
    const [a, b, c] = [at(0), at(220), at(550)];
    expect(a).toBe(2000);
    expect(a - b).toBeGreaterThan(b - c);
    expect(at(1100)).toBe(0);
    expect(frames).toHaveLength(0);
  });

  it('goes at once with reduced motion, and stops for the visitor', () => {
    expect(press(true).places).toEqual([0]);
    const { at, listeners, frames } = press(false);
    at(0);
    listeners.dispatchEvent(new Event('wheel'));
    const y = at(400);
    expect([y, frames.length]).toEqual([2000, 0]);
  });
});

describe('boot', () => {
  it('runs once per page, loads what the page names and then says it is ready', async () => {
    metrics(0, 800, 1000);
    document.documentElement.setAttribute('data-mz-runtime', 'core share');
    const imported: string[] = [];
    const ready = new Promise((resolve) => document.addEventListener('mz:ready', resolve, { once: true }));
    const rt = boot(window, BASE, ['core', 'share'], async (url) => { imported.push(url); return {}; });
    expect(rt).not.toBeNull();
    expect(document.documentElement.hasAttribute('data-mz-js')).toBe(true);
    await ready;
    expect(imported).toEqual(['https://shop.example/_m/0123456789abcdef/share.js']);
    expect(boot(window, BASE, ['core', 'share'], async () => ({}))).toBeNull();
  });

  it('starts what only the next page names, once, and puts its state right', async () => {
    metrics(0, 800, 1000);
    document.documentElement.setAttribute('data-mz-runtime', 'core share');
    const imported: string[] = [];
    const rt = boot(window, BASE, ['core', 'forms', 'share'], async (url) => { imported.push(url.slice(-8)); return {}; })!;
    document.documentElement.setAttribute('data-mz-runtime', 'core forms share');
    document.documentElement.setAttribute('data-down', '');
    metrics(0, 800, 9000);
    rt.emit('page');
    rt.emit('page');
    expect(imported).toEqual(['share.js', 'forms.js']);
    expect(['data-down', 'data-long'].map((name) => document.documentElement.hasAttribute(name))).toEqual([false, true]);
  });

  it('vibrates on a tap of a marked control', () => {
    metrics(0, 800, 1000);
    window.matchMedia = (() => ({ matches: true })) as never;
    const vibrate = vi.fn(() => true);
    Object.defineProperty(window.navigator, 'vibrate', { value: vibrate, configurable: true });
    document.body.innerHTML = '<button data-mz-haptic><span id="inner">Add</span></button><button id="plain">x</button>';
    boot(window, BASE, ['core'], async () => ({}));
    click(document.getElementById('plain')!);
    expect(vibrate).not.toHaveBeenCalled();
    click(document.getElementById('inner')!);
    expect(vibrate).toHaveBeenCalledWith(8);
  });
});
