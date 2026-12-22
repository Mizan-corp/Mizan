// @vitest-environment jsdom
import {it,expect,vi,afterEach} from 'vitest';
import {createElement as h} from 'react';
import {render,fireEvent,cleanup} from '@testing-library/react';
import fixture from './nativeRouteCard.fixture.json';
import NativeCardControls from './NativeCardControls';
import NativeItemControls from './NativeItemControls';
import {setUILang} from './uiStrings';
import type {PageNode} from './pagetree';

const f=fixture as unknown as {seed:PageNode;source:PageNode;plan:unknown;bound:PageNode};
const column=(t:PageNode)=>t.children![0].children![0];
afterEach(()=>{cleanup();setUILang('en')});

it('offers the page link on the product page and connects exactly the route plan',()=>{
 setUILang('en');const onChange=vi.fn();
 const view=render(h(NativeCardControls,{node:column(f.seed),language:'ar',apiBase:'',soloRow:true,onSoloRow:()=>{},onChange,routePage:true}));
 fireEvent.click(view.getByRole('button',{name:'Product from the page link'}));
 expect(onChange).toHaveBeenCalledWith(f.plan);
});

it('describes a connected route card instead of the section and listing controls',()=>{
 setUILang('en');
 const view=render(h(NativeCardControls,{node:column(f.source),language:'en',apiBase:'',soloRow:true,onSoloRow:()=>{},onChange:()=>{},routePage:true}));
 const text=view.container.textContent??'';
 expect(text).toContain('This card shows the product the page link names');
 expect(text).toContain('/product/');
 expect(text).not.toContain('/p/<id>');
 expect(view.queryByRole('button',{name:'Choose products for this section'})).toBeNull();
 expect(view.queryByRole('radio')).toBeNull();
 expect(view.getByRole('button',{name:'Detach product cards for this language'})).toBeTruthy();
});

it('names the real product address on a page-link element and switches it back to Static',()=>{
 setUILang('en');const onChange=vi.fn();
 const view=render(h(NativeItemControls,{node:column(f.bound).children![0],language:'ar',apiBase:'',onChange}));
 const text=view.container.textContent??'';
 expect(text).toContain('/product/');
 expect(text).not.toContain('/p/<id>');
 fireEvent.click(view.getByRole('button',{name:'Static'}));
 expect(onChange).toHaveBeenCalledWith(null);
});

// Acceptance rerun, 22 Dec: once the card was connected the panel still offered "Use this column
// as a product card", which would have replaced the page-link card with a repeating one.
it('stops offering to turn the column into a card once it is one',()=>{
 setUILang('en');
 const view=render(h(NativeCardControls,{node:column(f.source),language:'en',apiBase:'',soloRow:true,onSoloRow:()=>{},onChange:()=>{},routePage:true}));
 expect(view.queryByText('Use this column as a product card')).toBeNull();
 cleanup();
 const before=render(h(NativeCardControls,{node:column(f.seed),language:'en',apiBase:'',soloRow:true,onSoloRow:()=>{},onChange:()=>{},routePage:true}));
 expect(before.getByText('Use this column as a product card')).toBeTruthy();
});

// «بدون عنوان» is "Untitled" (an element with no text yet), not "No address".
it('names an element with no text yet "Untitled" in the English Studio',()=>{
 setUILang('en');
 const blank=structuredClone(column(f.seed));
 for(const child of blank.children!)child.content={};
 const view=render(h(NativeCardControls,{node:blank,language:'en',apiBase:'',soloRow:true,onSoloRow:()=>{},onChange:()=>{},routePage:true}));
 const options=Array.from(view.container.querySelectorAll('option')).map(o=>o.textContent);
 expect(options).toContain('heading · Untitled');
 expect(options.join()).not.toContain('No address');
});
