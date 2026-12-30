// @vitest-environment jsdom
import {afterEach,describe,expect,it} from 'vitest';
import {readFileSync,readdirSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {wearAppLook} from './appLook';

const at=(path:string)=>fileURLToPath(new URL(path,import.meta.url).href);
const read=(path:string)=>readFileSync(at(path),'utf8');
const css=read('./studio.css'),tokens=read('../../../../../../core/frontend/src/tokens.css');
const theme={id:'ocean',colors:{light:{primary:'#00557A'},dark:{primary:'#77CCEE'}}};

describe('the website editor wears the app’s look',()=>{
 afterEach(()=>{localStorage.clear();wearAppLook()});
 it('takes the theme this workspace chose, and Mizan’s own without one',()=>{
  localStorage.setItem('mizan.tenant',JSON.stringify({slug:'reem',theme}));
  wearAppLook();
  expect(document.getElementById('mizan-theme')?.textContent).toContain('--primary: #00557A;');
  expect(document.documentElement.classList.contains('dark')).toBe(false);
  for(const kept of ['{"slug":"reem"}','not json']){
   localStorage.setItem('mizan.tenant',kept);
   wearAppLook();
   if(kept.startsWith('{'))expect(document.getElementById('mizan-theme')).toBeNull();
  }
 });
 it('takes every colour of its own from the app, with none of the old green',()=>{
  const own=css.match(/^html\{[^}]*\}/m)![0];
  for(const [,name] of own.matchAll(/var\(--([a-z-]+)[,)]/g))if(!own.includes(`--${name}:`)&&name!=='font-sans')expect(tokens,name).toContain(`--${name}:`);
  const sheets=[css,...['.','./edit','./editor'].flatMap(dir=>readdirSync(at(`../simple/${dir}`)).filter(f=>f.endsWith('.css')).map(f=>read(`../simple/${dir}/${f}`)))];
  for(const sheet of sheets)expect(sheet).not.toMatch(/--teal|#0A5C4C|[^,]#0E7C66/i);
  // Text takes the dark one of each colour: a workspace's own may be yellow (honey) on white.
  for(const sheet of sheets)expect(sheet).not.toMatch(/[^-\w]color:var\(--(brand|good|danger)\)/);
 });
 it('keeps the app’s colours out of the shop’s site it draws',()=>{
  const forgotten=[...css.match(/^body\{[^}]*initial\}/m)![0].matchAll(/--([a-z-]+):initial/g)].map(m=>m[1]);
  const site=[read('./storefront.generated.css'),read('./shop.generated.css'),read('../simple/menu.css').match(/\.sm-mpv[^\n]*/g)!.join(''),css.match(/\.preview-frame[^{}]*\{[^}]*\}/g)!.join('')].join('');
  const shared=[...new Set([...site.matchAll(/var\(--([a-z-]+)[,)]/g)].map(m=>m[1]!))].filter(name=>tokens.includes(`\n  --${name}:`));
  expect(shared.length).toBeGreaterThan(3);
  expect(shared.filter(name=>!forgotten.includes(name))).toEqual([]);
 });
});
