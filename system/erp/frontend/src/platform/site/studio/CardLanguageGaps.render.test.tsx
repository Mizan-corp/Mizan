// @vitest-environment jsdom
import {afterEach,describe,expect,it} from 'vitest';
import {renderToStaticMarkup} from 'react-dom/server';
import {createElement as h} from 'react';
import CardLanguageGaps,{cardSectionLabel,type CardLanguageGap} from './CardLanguageGaps';
import type {PageNode} from './pagetree';
import {setUILang} from './uiStrings';

// The publish dialog warns that a product-card section is set up in one language only: the
// page still publishes (the renderer serves the other language's setup), but the owner is told
// which section and which language, in the Studio's own language.

const n=(id:string,type:string,content:PageNode['content']={},children?:PageNode[],extra:Partial<PageNode>={}):PageNode=>({id,type,settings:{},content,...(children?{children}:{}),...extra});
const card=n('n_cardcol','column',{},[n('n_cname','heading',{ar:{text:'اسم المنتج'}}),n('n_cprice','text'),n('n_cimage','image')],
 {card:{schema:'mizan.page-card.experimental.v0',content:{ar:{}}} as unknown as PageNode['card']});
const tree=n('n_root01','section',{},[
 n('n_hero01','columns',{},[n('n_herocl','column',{},[n('n_herohd','heading',{ar:{text:'أهلا بيك'},en:{text:'Welcome'}})])]),
 n('n_title1','columns',{},[n('n_titlec','column',{},[n('n_titleh','heading',{ar:{text:'منتجاتنا'},en:{text:'Our products'}})])]),
 n('n_cards1','columns',{},[card]),
]);
const enGap:CardLanguageGap={node:'n_cardcol',missing:'en',fallback:'ar'};
const arGap:CardLanguageGap={node:'n_cardcol',missing:'ar',fallback:'en'};
const render=(gaps:CardLanguageGap[]|undefined)=>renderToStaticMarkup(h(CardLanguageGaps,{tree,gaps}));

afterEach(()=>setUILang('en'));

describe('card section language notice',()=>{
 it('names the section by its place and the title above it, never by a product name',()=>{
  setUILang('en');
  expect(cardSectionLabel(tree,'n_cardcol')).toBe('3 «Our products»');
  setUILang('ar');
  expect(cardSectionLabel(tree,'n_cardcol')).toBe('3 «منتجاتنا»');
 });

 it('says in English which language is missing and what visitors get instead',()=>{
  setUILang('en');
  const html=render([enGap]);
  expect(html).toContain('Product-card section 3 «Our products» is set up in Arabic only.');
  expect(html).toContain('Visitors to the English version will get its Arabic setup instead.');
  expect(html).toContain('The page still publishes.');
  expect(render([arGap])).toContain('is set up in English only. Visitors to the Arabic version will get its English setup instead.');
 });

 it('says the same in Arabic when the Studio is in Arabic',()=>{
  setUILang('ar');
  const html=render([enGap]);
  expect(html).toContain('قسم كروت المنتجات رقم 3 «منتجاتنا» متظبط بالعربية بس.');
  expect(html).toContain('زوار النسخة الإنجليزية هيشوفوا إعداده العربي بداله.');
  expect(html).toContain('الصفحة بتنشر عادي.');
 });

 it('is a notice, not a refusal, and shows nothing when every section has both languages',()=>{
  expect(render([enGap])).not.toContain('role="alert"');
  expect(render([])).toBe('');
  expect(render(undefined)).toBe('');
 });

 it('falls back to the section number when no title sits beside or above the card',()=>{
  const bare=n('n_root01','section',{},[n('n_cards1','columns',{},[card])]);
  expect(cardSectionLabel(bare,'n_cardcol')).toBe('1');
 });
});
