// @vitest-environment jsdom
import {it,expect,afterEach} from 'vitest';
import {createElement as h,type ComponentProps} from 'react';
import {render,fireEvent,cleanup} from '@testing-library/react';
import NativeCardRepeatControls from './NativeCardRepeatControls';
import {SiteApiError} from './sitePages';
import {setUILang} from './uiStrings';

// Regression: the source list swallowed every failure into one sentence, so a
// refused request (403/404/422) looked exactly like an unreadable answer. The
// panel now names the status and the server detail, and an empty list says so
// instead of leaving the author with nothing to read.

type Props=ComponentProps<typeof NativeCardRepeatControls>;
const node={id:'c1',type:'column',children:[
  {id:'h1',type:'heading',content:{}},{id:'t1',type:'text',content:{}},{id:'i1',type:'image',content:{}},
]} as unknown as Props['node'];

afterEach(()=>{cleanup();setUILang('en');});

it('names the HTTP status when the source list is refused',async()=>{
  setUILang('en');
  const discover=async()=>{throw new SiteApiError(403,'Forbidden');};
  const r=render(h(NativeCardRepeatControls,{node,language:'en',apiBase:'/api',discover,onChange:()=>{}}));
  fireEvent.click(r.getByText(/Choose a collection/));
  const alert=await r.findByRole('alert');
  expect(alert.textContent||'').toContain('403');
  expect(alert.textContent||'').toContain('Forbidden');
});

it('says so when no collection fits the column',async()=>{
  setUILang('en');
  const discover=async()=>({collections:[]});
  const r=render(h(NativeCardRepeatControls,{node,language:'en',apiBase:'/api',discover,onChange:()=>{}}));
  fireEvent.click(r.getByText(/Choose a collection/));
  const alert=await r.findByRole('alert');
  expect(alert.textContent||'').toContain('No collection has fields');
});
