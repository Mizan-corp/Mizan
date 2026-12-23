// Leftover English in an Arabic Studio (owner trial round 5: "Page" on the canvas, "Drag a block
// to the page…", "Ink & paper", "Total"). Two rules over every screen of the Studio and the Simple
// Studio, so a new untranslated word fails here instead of in front of an owner:
//  1. every t()/tf()/tr() key written in Arabic has its English;
//  2. no English sentence is written straight into what the owner reads: JSX text, aria-label,
//     title, placeholder and alt, confirm dialogs and status lines. Words in a language's own name
//     (English, عربي) and font names are fine; the few left below are listed by file and text,
//     each with its reason, and the list may only shrink.
import {describe,it,expect} from 'vitest';
import {readFileSync,readdirSync,statSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {join,relative} from 'node:path';
import {setUILang,t,hasString} from './uiStrings';
import {SIMPLE_STRINGS} from '../simple/simpleStrings';
import {EDIT_STRINGS} from '../simple/edit/editStrings';

const site=fileURLToPath(new URL('..',import.meta.url));
function files(dir:string):string[]{
 return readdirSync(dir).flatMap(f=>{const p=join(dir,f);return statSync(p).isDirectory()?files(p):/\.tsx?$/.test(f)&&!/\.test\./.test(f)?[p]:[]});
}
const SOURCES=[...files(join(site,'studio')),...files(join(site,'simple'))].map(p=>({file:relative(site,p),src:readFileSync(p,'utf8')}));
const ARABIC=/[\u0600-\u06FF]/;

// What the owner reads that may stay English, by kind.
const NAMES=new Set(['English','IBM Plex Sans Arabic','Cairo','Exo','Aa']);
// Left as they are, with the reason. The list may only shrink.
const KNOWN=new Set([
 // card controls: the card-source work owns these files (open at the time of round 5)
 'studio/NativeCardControls.tsx | aria-label | Maximum product cards',
 'studio/NativeCardRepeatControls.tsx | aria-label | Collection maximum items',
 'studio/NativeCardRepeatControls.tsx | aria-label | Category for the repeat',
 'studio/WebsiteCardSettings.tsx | setError | Choose an explicit display currency. There is no conversion.',
 // routine notices: the app hides them (studio.css .routine-notice); refusals are marked important
 'studio/NativeStudio.tsx | setNotice | Choose a page to edit, or create a new one.',
 'studio/NativeStudio.tsx | setNotice | Native tree loaded. IDs, other languages and untouched fields are preserved. ',
 'studio/NativeStudio.tsx | setNotice | Unsaved native tree edit. No project reconstruction.',
 'studio/NativeStudio.tsx | setNotice | Unsaved structure edit. Existing node IDs retained. Column-count changes are limited to the edited row.',
 'studio/NativeStudio.tsx | setNotice | Saving native tree snapshot...',
 'studio/NativeStudio.tsx | setNotice | Opening selected page...',
 'studio/NativeStudio.tsx | setNotice | This destination is not an available private draft. No external link was opened.',
 'studio/NativeStudio.tsx | setNotice | Private draft navigation unavailable. No external link was opened.',
]);
// Arabic keys left without English, with the reason (each by how it starts).
const KNOWN_KEYS=new Set([
 // card controls (the card-source work's files; their tests read the Arabic in an English Studio)
 'كرّر من الكتالوج','محتاج عنوان للاسم ونص للسعر','حط العمود في صف لوحده الأول.','زرار واحد: بيربط العمود بالكتالوج',
 '— غير متاح','فيه اختيارات محفوظة في الموافقة','مفيش صفحة قالب للمنتجات',
 // the pinned consent wording, both languages in one confirm on purpose
 'بالموافقة، أسماء الخدمات المختارة',
]);
// The site's own output (drawn in the page's language, like render.py) and icon tables.
const SITE_OUTPUT=new Set(['studio/treerender.tsx','studio/nativeIcons.tsx']);

function englishInUI():string[]{
 const out:string[]=[];
 const english=(v:string)=>/[A-Za-z]{2,}/.test(v)&&!ARABIC.test(v);
 for(const {file,src} of SOURCES){
  if(!file.endsWith('.tsx')||SITE_OUTPUT.has(file))continue;
  for(const m of src.matchAll(/(?<![=\-])>([^<>{}]+)<\/?[A-Za-z]/g)){
   const v=m[1].trim();
   if(v&&english(v)&&/^[A-Za-z][A-Za-z0-9 ,.'’!?…:&·-]*$/.test(v)&&!NAMES.has(v))out.push(`${file} | jsx | ${v}`);
  }
  for(const m of src.matchAll(/\b(aria-label|title|placeholder|alt)="([^"]*)"/g)){
   const v=m[2];
   // A placeholder that shows an address or a page slug is an example, not words.
   if(english(v)&&!/[/#.:]/.test(v)&&!/^[a-z0-9-]+$/.test(v))out.push(`${file} | ${m[1]} | ${v}`);
  }
  for(const m of src.matchAll(/\b(setStatus|setNotice|setError|confirmAction|confirm|alert)\((['"`])([A-Z][^'"`]*\s[^'"`]*)\2/g)){
   if(english(m[3]))out.push(`${file} | ${m[1]} | ${m[3]}`);
  }
 }
 return out;
}

describe('the Studio speaks Arabic (round 5 sweep)',()=>{
 it('has English for every key written in Arabic',()=>{
  setUILang('en');
  const missing:string[]=[];
  const known=(k:string)=>hasString(k)||k in SIMPLE_STRINGS||k in EDIT_STRINGS||[...KNOWN_KEYS].some(p=>k.startsWith(p));
  for(const {file,src} of SOURCES){
   for(const m of src.matchAll(/\b(?:t|tf|tr|fill)\((['"])((?:(?!\1)[^\\]|\\.)*)\1/g)){
    const key=m[2].replace(/\\(['"\\])/g,'$1');
    if(ARABIC.test(key)&&!known(key))missing.push(`${file}: ${key}`);
   }
  }
  setUILang('ar');
  expect(missing).toEqual([]);
 });

 it('writes no English straight into what an Arabic owner reads',()=>{
  const found=englishInUI();
  expect(found.filter(x=>!KNOWN.has(x))).toEqual([]);
  // A fixed one leaves the list too.
  expect([...KNOWN].filter(x=>!found.includes(x))).toEqual([]);
 });

 it('names the canvas, the drag labels and the design identities in Arabic',async()=>{
  const {readableName,typeName}=await import('./nativePresets');
  const {assetName}=await import('./library/ar');
  setUILang('ar');
  expect(readableName({id:'n_root',type:'section',settings:{},content:{}} as never,'ar')).toBe('صفحة');
  expect(typeName('columns')).toBe('قسم');
  expect(assetName('builtin.design.ink','Ink & paper')).toBe('حبر وورق');
  expect(t('اسحب بلوك للصفحة. على الموبايل اختار العنصر واستعمل «انقل». ومن الكيبورد اختار «الصق هنا».')).toContain('اسحب بلوك');
  setUILang('en');
  expect(readableName({id:'n_root',type:'section',settings:{},content:{}} as never,'ar')).toBe('Page');
  expect(assetName('builtin.design.ink','Ink & paper')).toBe('Ink & paper');
  expect(t('اسحب بلوك للصفحة. على الموبايل اختار العنصر واستعمل «انقل». ومن الكيبورد اختار «الصق هنا».')).toBe('Drag a block to the page. On touch, select an element and use Move. Keyboard users can choose Insert here.');
 });
});
