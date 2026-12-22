// @vitest-environment jsdom
// The Studio's own language (owner trial 23 Dec): an Arabic owner met an English sign-in screen
// whose button read «Entrance». The Studio now opens in Arabic for an Arabic site, an Arabic
// browser or an Arabic ERP, keeps the owner's own choice, and says "Sign in" in English.
import {describe,it,expect,vi,afterEach,beforeEach} from 'vitest';
import {createElement as h} from 'react';
import {render,screen,fireEvent,cleanup,waitFor} from '@testing-library/react';
import PreviewSession,{siteHasArabic} from './PreviewSession';
import {STUDIO_LANG_KEY,chosenUILang,getUILang,studioDefaultLang,syncUILang,t} from './uiStrings';

describe('studioDefaultLang',()=>{
 const en=['en-US','en'];
 it('opens in Arabic unless everything says English',()=>{
  expect(studioDefaultLang({simple:null,erp:null,browser:en})).toBe('ar');
  expect(studioDefaultLang({simple:null,erp:'ar',browser:en})).toBe('ar');
  expect(studioDefaultLang({simple:null,erp:'en',browser:['ar-EG']})).toBe('ar');
  expect(studioDefaultLang({simple:null,erp:'en',browser:en,siteArabicFirst:true})).toBe('ar');
  expect(studioDefaultLang({simple:null,erp:'en',browser:en})).toBe('en');
 });
 it('follows the language the owner picked in the Simple Studio',()=>{
  expect(studioDefaultLang({simple:'en',erp:null,browser:['ar']})).toBe('en');
  expect(studioDefaultLang({simple:'ar',erp:'en',browser:en})).toBe('ar');
 });
 it('reads a site with Arabic pages as Arabic-first',()=>{
  expect(siteHasArabic([{titles:{en:'Home'}},{titles:{ar:'السلة',en:'Cart'}}])).toBe(true);
  expect(siteHasArabic([{titles:{en:'Home'}},{titles:{ar:' '}}])).toBe(false);
  expect(siteHasArabic([])).toBe(false);
 });
});

describe('the sign-in screen',()=>{
 beforeEach(()=>{
  localStorage.clear();
  vi.stubGlobal('fetch',vi.fn(async()=>new Response('{}',{status:401})));
 });
 afterEach(()=>{cleanup();vi.unstubAllGlobals();localStorage.clear();syncUILang('en')});

 it('is Arabic for a fresh Arabic owner, and its button says «دخول»',async()=>{
  syncUILang(studioDefaultLang({simple:null,erp:null,browser:['en-US']}));
  render(h(PreviewSession,{config:{apiBase:'/api',label:'x'}}));
  const button=await screen.findByRole('button',{name:'دخول'});
  expect(button.closest('[dir]')?.getAttribute('dir')).toBe('rtl');
  expect(screen.getByRole('heading',{name:'سجّل دخولك'})).toBeTruthy();
  expect(chosenUILang()).toBeNull();
 });

 it('switches to English on request, remembers it, and says "Sign in", never "Entrance"',async()=>{
  syncUILang('ar');
  render(h(PreviewSession,{config:{apiBase:'/api',label:'x'}}));
  fireEvent.click(await screen.findByRole('button',{name:'Interface in English'}));
  await waitFor(()=>expect(getUILang()).toBe('en'));
  expect(localStorage.getItem(STUDIO_LANG_KEY)).toBe('en');
  expect(screen.getByRole('button',{name:'Sign in'})).toBeTruthy();
  expect(screen.queryByText('Entrance')).toBeNull();
  expect(t('دخول')).toBe('Sign in');
 });
});

describe('after signing in',()=>{
 afterEach(()=>{cleanup();vi.unstubAllGlobals();localStorage.clear();syncUILang('en')});
 it('an Arabic site opens the Studio in Arabic unless the owner chose the Studio language',async()=>{
  localStorage.clear();
  localStorage.setItem('mizan.locale','en');
  syncUILang('en');
  const pages={items:[{id:'p1',slug:'cart',titles:{ar:'السلة',en:'Cart'},status:'draft',has_draft:true,created_at:null,updated_at:null,published:false}]};
  vi.stubGlobal('fetch',vi.fn(async(url:string)=>String(url).endsWith('/site/pages')?new Response(JSON.stringify(pages),{status:200}):new Response('{}',{status:404})));
  render(h(PreviewSession,{config:{apiBase:'/api',label:'x'}}));
  await waitFor(()=>expect(getUILang()).toBe('ar'));
  cleanup();
  localStorage.setItem(STUDIO_LANG_KEY,'en');
  syncUILang('en');
  render(h(PreviewSession,{config:{apiBase:'/api',label:'x'}}));
  await screen.findByText('Your pages');
  expect(getUILang()).toBe('en');
 });
});
