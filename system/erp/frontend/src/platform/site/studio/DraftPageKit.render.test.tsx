// @vitest-environment jsdom
import {it,expect,beforeEach,afterEach} from 'vitest';
import {createElement as h} from 'react';
import {render,fireEvent,cleanup} from '@testing-library/react';
import DraftPageKit from './DraftPageKit';
import {setUILang} from './uiStrings';

// Regression: the page-set kit was the last English-only chrome block. Its
// labels, hints, error text and confirm copy now go through t(), with the
// Arabic literal as the lookup key and an English entry in the en map, so
// both languages must render and the local prefix validation error must
// follow the selected language.

beforeEach(()=>{try{localStorage.clear();}catch{}});
afterEach(()=>{cleanup();setUILang('en');});

it('renders the kit chrome in Arabic when Arabic is selected',()=>{
  setUILang('ar');
  const r=render(h(DraftPageKit,{apiBase:'/api/site',onDone:()=>{},onCancel:()=>{}}));
  const text=r.container.textContent||'';
  expect(text).toContain('طقم صفحات بيزنس تقني / أصلي');
  expect(text).toContain('التكوين');
  expect(text).toContain('راجع الأربع صفحات');
  expect(text).toContain('إلغاء طقم الصفحات');
  expect(text).not.toContain('Review four pages');
});

it('renders the kit chrome in English when English is selected',()=>{
  setUILang('en');
  const r=render(h(DraftPageKit,{apiBase:'/api/site',onDone:()=>{},onCancel:()=>{}}));
  const text=r.container.textContent||'';
  expect(text).toContain('Technical business / native page set');
  expect(text).toContain('Composition');
  expect(text).toContain('Review four pages');
  expect(text).toContain('Cancel page set');
  expect(text).not.toContain('راجع الأربع صفحات');
});

it('reports the prefix rule in the selected language',()=>{
  setUILang('ar');
  const r=render(h(DraftPageKit,{apiBase:'/api/site',onDone:()=>{},onCancel:()=>{}}));
  const input=r.container.querySelector('input') as HTMLInputElement;
  fireEvent.change(input,{target:{value:'Bad Prefix'}});
  fireEvent.click(r.container.querySelector('.entry-kit-review') as HTMLElement);
  expect((r.container.textContent||'')).toContain('استخدم لحد 40 حرف إنجليزي صغير وأرقام وشرطات فردية.');

  cleanup();
  setUILang('en');
  const r2=render(h(DraftPageKit,{apiBase:'/api/site',onDone:()=>{},onCancel:()=>{}}));
  const input2=r2.container.querySelector('input') as HTMLInputElement;
  fireEvent.change(input2,{target:{value:'Bad Prefix'}});
  fireEvent.click(r2.container.querySelector('.entry-kit-review') as HTMLElement);
  expect((r2.container.textContent||'')).toContain('Use up to 40 lowercase letters, numbers and single hyphens.');
});
