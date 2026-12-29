// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { init } from '../src/modules/editor-bridge';
import type { Runtime } from '../src/runtime';

const EDITOR = 'https://erp.example';
const page = (title: string, more = '') => `<!doctype html><html data-mz-editor="${EDITOR}"><head><link rel="stylesheet" href="/a.css"></head><body class="mz-site">
<header><section id="s_head" data-mz-type="header"><a href="/shop">المتجر</a></section></header>
<main id="mz-main"><section id="s_hero" data-mz-type="hero"><h1>${title}</h1></section><section id="s_faq" data-mz-type="faq"><p>س</p></section>${more}</main></body></html>`;

let said: { at: string; section?: string | null }[];
let served: string;
let parent: { postMessage: ReturnType<typeof vi.fn> };
const emit = vi.fn();
const ask = (data: object, origin = EDITOR) =>
  window.dispatchEvent(new MessageEvent('message', { data: { mz: 'editor', ...data }, origin, source: parent as unknown as Window }));
const flush = () => vi.waitFor(() => expect(said.at(-1)?.at).toBe('updated'));

beforeEach(async () => {
  Element.prototype.scrollIntoView = vi.fn(); // jsdom has none
  said = [];
  emit.mockClear();
  served = page('أهلاً');
  document.documentElement.innerHTML = new DOMParser().parseFromString(served, 'text/html').documentElement.innerHTML;
  document.documentElement.dataset.mzEditor = EDITOR;
  document.body.className = 'mz-site';
  parent = { postMessage: vi.fn((message, origin) => { expect(origin).toBe(EDITOR); said.push(message); }) };
  vi.spyOn(window, 'parent', 'get').mockReturnValue(parent as unknown as Window);
  vi.stubGlobal('fetch', vi.fn(async () => new Response(served)));
  init({ root: document.documentElement, emit } as unknown as Runtime);
  await new Promise((done) => setTimeout(done));
});
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });

it('says which section was pressed, and no link leads anywhere', () => {
  const press = new MouseEvent('click', { bubbles: true, cancelable: true });
  document.querySelector('a')!.dispatchEvent(press);
  expect([press.defaultPrevented, said[0]!.at, said.at(-1)]).toEqual([true, 'ready', { mz: 'preview', at: 'pick', section: 's_head' }]);
  expect(document.querySelector('[data-mz-picked]')!.id).toBe('s_head');
  document.body.click();
  expect([said.at(-1)!.section, document.querySelector('[data-mz-picked]')]).toEqual([null, null]);
});

it('puts on what changed and leaves the rest of the page as it is', async () => {
  const faq = document.getElementById('s_faq')!;
  faq.dataset.running = 'yes'; // what a page's own script leaves on it
  ask({ do: 'show', section: 's_hero' });
  served = page('مرحبا');
  ask({ do: 'refresh' });
  await flush();
  expect(document.querySelector('h1')!.textContent).toBe('مرحبا');
  expect(document.getElementById('s_faq')).toBe(faq);
  expect(document.querySelector('[data-mz-picked]')!.id).toBe('s_hero');
  expect(emit).toHaveBeenCalledWith('page', { main: document.querySelector('main'), back: true });
});

it('puts on a section added, moved or taken away', async () => {
  served = page('أهلاً', '<section id="s_new" data-mz-type="steps"><p>١</p></section>');
  ask({ do: 'refresh' });
  await flush();
  expect([...document.querySelectorAll('main > section')].map((s) => s.id)).toEqual(['s_hero', 's_faq', 's_new']);
});

it('puts on a draft saved between the page and its first reading', async () => {
  document.documentElement.dataset.mzDraft = 'a';
  document.querySelector('h1')!.textContent = 'كلام أقدم';
  served = served.replace('<html ', '<html data-mz-draft="b" ');
  init({ root: document.documentElement, emit } as unknown as Runtime);
  delete document.documentElement.dataset.mzDraft;
  await new Promise((done) => setTimeout(done));
  ask({ do: 'refresh' });
  await flush();
  expect(document.querySelector('h1')!.textContent).toBe('أهلاً');
});

it('listens to the editor alone', () => {
  ask({ do: 'show', section: 's_faq' }, 'https://evil.example');
  expect(document.querySelector('[data-mz-picked]')).toBeNull();
  ask({ do: 'show', section: 's_faq' });
  expect(document.querySelector('[data-mz-picked]')!.id).toBe('s_faq');
});
