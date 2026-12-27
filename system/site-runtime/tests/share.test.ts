import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { events } from '../src/core';
import { init } from '../src/modules/share';

const URL_ = 'https://shop.example/site/s/product/lamp';

function setNavigator(name: 'share' | 'clipboard', value: unknown) {
  Object.defineProperty(window.navigator, name, { value, configurable: true });
}

function secure(value: boolean) {
  Object.defineProperty(window, 'isSecureContext', { value, configurable: true });
}

function press() {
  const event = new MouseEvent('click', { bubbles: true, cancelable: true });
  document.getElementById('label')!.dispatchEvent(event);
  return event;
}

const menu = () => document.querySelector('details')!;
const notice = () => document.querySelector('.mz-share-done')!;

let started = false;

beforeEach(() => {
  document.title = 'Lamp';
  document.body.innerHTML = `
    <details class="mz-share" data-mz-runtime="share">
      <summary data-mz-share="${URL_}" data-mz-copied="Link copied"><span id="label">Share</span>
        <span class="mz-share-done" role="status"></span></summary>
      <div class="mz-share-menu"><a href="https://wa.me/?text=x">WhatsApp</a></div>
    </details>`;
  setNavigator('share', undefined);
  setNavigator('clipboard', undefined);
  secure(true);
  if (!started) {
    // One listener on the document, as on a page: core starts the module once.
    init({ root: document.documentElement, ...events(document), haptic: () => {} });
    started = true;
  }
});

afterEach(() => {
  vi.useRealTimers();
});

describe('share', () => {
  it('opens the phone’s share sheet with the page title and the product’s address', async () => {
    const share = vi.fn(() => Promise.resolve());
    setNavigator('share', share);
    const event = press();
    expect(event.defaultPrevented).toBe(true);
    expect(share).toHaveBeenCalledWith({ title: 'Lamp', url: URL_ });
  });

  it('a cancelled share sheet changes nothing', async () => {
    setNavigator('share', vi.fn(() => Promise.reject(new DOMException('cancelled', 'AbortError'))));
    press();
    await Promise.resolve();
    expect(menu().open).toBe(false);
  });

  it('without a share sheet, copies the address and says so for a moment', async () => {
    vi.useFakeTimers();
    const writeText = vi.fn(() => Promise.resolve());
    setNavigator('clipboard', { writeText });
    const event = press();
    expect(event.defaultPrevented).toBe(true);
    expect(writeText).toHaveBeenCalledWith(URL_);
    await vi.waitFor(() => expect(notice().textContent).toBe('Link copied'));
    vi.advanceTimersByTime(2500);
    expect(notice().textContent).toBe('');
  });

  it('opens the menu when copying fails', async () => {
    setNavigator('clipboard', { writeText: vi.fn(() => Promise.reject(new Error('denied'))) });
    press();
    await vi.waitFor(() => expect(menu().open).toBe(true));
  });

  it('leaves the menu to open by itself where nothing can share or copy', () => {
    setNavigator('clipboard', { writeText: vi.fn() });
    secure(false);
    expect(press().defaultPrevented).toBe(false);
  });

  it('without a notice of its own, says it copied in a toast', async () => {
    document.body.innerHTML = `<button id="label" data-mz-share="${URL_}" data-mz-copied="Copied"></button>`;
    setNavigator('share', undefined);
    setNavigator('clipboard', { writeText: () => Promise.resolve() });
    secure(true);
    const said = vi.fn();
    document.addEventListener('mz:toast', (event) => said((event as CustomEvent).detail), { once: true });
    expect(press().defaultPrevented).toBe(true);
    await Promise.resolve();
    await Promise.resolve();
    expect(said).toHaveBeenCalledWith({ text: 'Copied', kind: 'copied' });
  });
});
