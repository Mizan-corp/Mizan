// The brand per language and phone numbers in Arabic lines (owner trial 23 Dec): the canvas
// shows what render.py prints, and the header panel's value saves without a refusal.
import {describe,it,expect} from 'vitest';
import {createElement as h} from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import {ThemeFooter,ThemeHeader,isolatePhones} from './treerender';
import {chromeProblems,pruneBlankLinks} from './sharedChrome';

describe('the brand per language',()=>{
 const header={brand:'وريا',brand_labels:{en:'Wirya'},links:[],actions:[]};
 it('shows the English name on the English page and the one name elsewhere',()=>{
  expect(renderToStaticMarkup(h(ThemeHeader,{header,lang:'en'}))).toContain('>Wirya<');
  expect(renderToStaticMarkup(h(ThemeHeader,{header,lang:'en'}))).not.toContain('وريا');
  expect(renderToStaticMarkup(h(ThemeHeader,{header,lang:'ar'}))).toContain('>وريا<');
  expect(renderToStaticMarkup(h(ThemeHeader,{header:{brand:'وريا',links:[],actions:[]},lang:'en'}))).toContain('>وريا<');
 });
 it('saves as the header panel writes it, and refuses a name that is too long',()=>{
  expect(chromeProblems({header})).toEqual([]);
  expect(pruneBlankLinks({header:{...header,brand_labels:{en:' Wirya ',ar:''}}}).header?.brand_labels).toEqual({en:'Wirya'});
  expect(chromeProblems({header:{...header,brand_labels:{en:'x'.repeat(81)}}}).join(' ')).toContain('اسم البراند');
 });
});

describe('phone numbers in a line',()=>{
 it('keeps a + number left to right, and leaves prices and codes alone',()=>{
  const html=renderToStaticMarkup(h(ThemeFooter,{footer:{lines:['واتساب: +201067790350 · 37495.00 ج.م · ORD-202612-4919']},lang:'ar'}));
  expect(html).toContain('واتساب: <bdi dir="ltr">+201067790350</bdi> · 37495.00 ج.م · ORD-202612-4919');
  expect(isolatePhones('مفتوح 24 ساعة')).toEqual(['مفتوح 24 ساعة']);
 });
});
