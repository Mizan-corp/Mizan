// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { events } from '../src/core';
import type { Runtime } from '../src/runtime';

const made: Fake[] = [];

class Fake {
  isScrolling: false | 'smooth' = false;
  calls: string[] = [];
  constructor(readonly options: { lerp: number; prevent(node: Element): boolean }) { made.push(this); }
  stop() { this.calls.push('stop'); this.isScrolling = false; }
  start() { this.calls.push('start'); }
  resize() { this.calls.push('resize'); }
  destroy() { this.calls.push('destroy'); }
  scrollTo(top: number, { duration }: { duration: number }) { this.calls.push(`to ${top} in ${duration}`); }
}

vi.mock('lenis', () => ({ default: Fake }));
const { init } = await import('../src/modules/smooth-scroll');

const root = document.documentElement;
const runtime: Runtime = { root, ...events(document), haptic: () => {} };
const page = (names: string) => { root.setAttribute('data-mz-runtime', names); runtime.emit('page'); };
const last = () => made[made.length - 1];
const height = (y: number) => Object.defineProperty(window, 'scrollY', { value: y, configurable: true });

root.setAttribute('data-mz-runtime', 'core nav smooth-scroll');
init(runtime);

beforeEach(() => {
  page('core nav smooth-scroll');
  last().calls.length = 0;
  last().isScrolling = false;
  document.body.innerHTML = '';
});

describe('the wheel', () => {
  it('moves the page at the pace of allwirya.live', () => {
    expect(last().options.lerp).toBe(0.11);
  });

  it('stays the browser\'s own in a drawer, a text box and a list', () => {
    document.body.innerHTML = '<dialog><p id="in"></p></dialog><textarea id="text"></textarea><select id="list"></select><p id="page"></p>';
    const own = (id: string) => last().options.prevent(document.getElementById(id)!);
    expect(['in', 'text', 'list', 'page'].map(own)).toEqual([true, true, true, false]);
  });

  it('stops for what opens over the page, and for back and forward', () => {
    runtime.emit('overlay-opened', { id: 'menu' });
    expect(last().calls).toEqual(['stop', 'start', 'resize']);
    window.dispatchEvent(new PopStateEvent('popstate'));
    expect(last().calls).toHaveLength(6);
  });

  it('gives way to a key only while it moves the page', () => {
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'PageDown' }));
    expect(last().calls).toEqual([]);
    last().isScrolling = 'smooth';
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'PageDown' }));
    expect(last().calls).toEqual(['stop', 'start', 'resize']);
  });
});

describe('from page to page', () => {
  it('is measured again on the next page, and is the same one', () => {
    const before = made.length;
    page('core nav smooth-scroll');
    expect(made).toHaveLength(before);
    expect(last().calls).toEqual(['stop', 'start', 'resize']);
  });

  it('ends on a page that doesn\'t ask for it, and starts again after', () => {
    const one = last();
    page('core forms nav');
    expect(one.calls).toEqual(['destroy']);
    expect(runtime.glide).toBeUndefined();
    page('core nav smooth-scroll');
    expect(last()).not.toBe(one);
    expect(runtime.glide).toBeTypeOf('function');
  });
});

describe('a jump within the page', () => {
  const frame = () => new Promise((done) => { requestAnimationFrame(done); });
  const press = async (init: MouseEventInit = {}, href = '#faq', late = 0) => {
    document.body.innerHTML = `<a href="${href}"><b id="on">Questions</b></a>`;
    height(300);
    const moves = vi.spyOn(window, 'scrollTo').mockImplementation(() => {});
    // The browser's own jump comes once the press is over.
    const event = new MouseEvent('click', { bubbles: true, cancelable: true, button: 0, detail: 1, ...init });
    // height() plays the browser's jump. jsdom's own is held back: its popstate comes some timers later, on a busy machine
    // after the glide, and stops it.
    let left = false;
    window.addEventListener('click', () => { left = !event.defaultPrevented; event.preventDefault(); }, { once: true });
    document.getElementById('on')!.dispatchEvent(event);
    for (let n = 0; n < late; n += 1) await frame();
    height(1800);
    await frame();
    await frame();
    return { left, moves: moves.mock.calls };
  };

  it('is left to the browser, then glides to where it went', async () => {
    const { left, moves } = await press();
    expect(left).toBe(true);
    expect(moves).toEqual([[{ top: 300, behavior: 'instant' }]]);
    expect(last().calls.at(-1)).toBe('to 1800 in 0.9');
  });

  it('glides too in a browser that jumps a few frames later', async () => {
    expect((await press({}, '#faq', 3)).moves).toHaveLength(1);
    expect(last().calls.at(-1)).toBe('to 1800 in 0.9');
  });

  it('happens at once from the keyboard, and in a page or tab of its own', async () => {
    expect((await press({ detail: 0 })).moves).toEqual([]);
    expect((await press({ ctrlKey: true })).moves).toEqual([]);
    expect((await press({}, '/services#prices')).moves).toEqual([]);
    expect(last().calls).toEqual([]);
  });
});
