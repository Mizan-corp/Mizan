import {describe,it,expect} from 'vitest';
import {existsSync,readFileSync,readdirSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {setUILang,t} from '../../studio/uiStrings';
import {SIMPLE_STRINGS} from '../simpleStrings';
import {EDIT_STRINGS} from './editStrings';

describe('the editor speaks Arabic and English',()=>{
 it('gives each of its keys its own English, with no clash with an older key',()=>{
  setUILang('en');
  for(const [ar,en] of Object.entries(EDIT_STRINGS)){expect(en.trim(),ar).not.toBe('');expect(t(ar),ar).toBe(en)}
  setUILang('ar');
  for(const ar of Object.keys(EDIT_STRINGS))expect(t(ar)).toBe(ar);
 });
 it('has an entry for every t() and tf() literal in the editor, and for its section names',()=>{
  const dir=fileURLToPath(new URL('.',import.meta.url));
  const missing:string[]=[];
  setUILang('en');
  // the editor also uses words the Studio already has (موبايل, تراجع, …)
  const known=(k:string)=>k in EDIT_STRINGS||k in SIMPLE_STRINGS||t(k)!==k;
  for(const f of readdirSync(dir).filter(f=>/\.(tsx?)$/.test(f)&&!/\.test\./.test(f))){
   const src=readFileSync(dir+f,'utf8');
   for(const m of src.matchAll(/\btf?\('((?:[^'\\]|\\.)*)'/g))if(!known(m[1]))missing.push(f+': '+m[1]);
  }
  // the section names the editor puts on a chosen section go through t() from a table
  const editor=existsSync(dir+'Editor.tsx')?readFileSync(dir+'Editor.tsx','utf8'):'';
  const labels=editor.match(/KIND_LABEL:Record<string,string>=\{([^}]*)\}/)?.[1]??'';
  for(const m of labels.matchAll(/:'([^']+)'/g))if(!known(m[1]))missing.push('KIND_LABEL: '+m[1]);
  // the gallery's names, groups, links and reasons go through t() from tables
  const gallery=readFileSync(dir+'gallery.ts','utf8');
  for(const m of gallery.matchAll(/(?:name|line):'([^']+)'|:'([^']*[\u0600-\u06FF][^']*)'/g)){const k=m[1]??m[2];if(k&&!known(k))missing.push('gallery: '+k)}
  for(const m of gallery.matchAll(/return '([^']+)'/g))if(!known(m[1]))missing.push('gallery: '+m[1]);
  const products=readFileSync(dir+'productsModel.ts','utf8');
  for(const m of products.matchAll(/return '([^']+)'/g))if(!known(m[1]))missing.push('productsModel: '+m[1]);
  expect(missing).toEqual([]);
 });
});
