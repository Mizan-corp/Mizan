import {describe,it,expect,afterEach} from 'vitest';
import {setUILang} from '../studio/uiStrings';
import './simpleStrings';
import {countForm,countText} from './count';
import {canonical,derivable,fromView,move,problems,rowKind,toBody,toggle} from './menuModel';
import {VIEW} from './menuFixture';
import {itemView,statusLine,buttonText,canPublish,type CheckItem,type PublishState} from './publishModel';

afterEach(()=>setUILang('en'));



describe('the menu model',()=>{
 it('lists what shows in order, then what does not: parked links and the pages and categories left out',()=>{
  const m=fromView(VIEW);
  expect(m.top.map(r=>[r.href,r.on])).toEqual([['/',true],['/shop',true],['/contact',true],['https://facebook.com/reem',false],['/track',false]]);
  // The home page is `/` even before it is marked; product pages never offer a menu row.
  expect(m.top.some(r=>r.href==='/home'||r.href==='/product')).toBe(false);
  expect(m.bar.map(r=>[r.href,r.on])).toEqual([['/category/c/1',true],['/category/c/2',false]]);
  expect(m.bottom.filter(r=>!r.on).map(r=>r.href)).toEqual(['/','/shop','/track','/contact']);
 });
 it('round-trips: the body is the shown rows, hidden links the screen cannot rebuild are parked',()=>{
  const m=fromView(VIEW);
  const body=toBody(m,'tok',derivable(VIEW));
  expect(body.header.links.map(l=>l.href)).toEqual(['/','/shop','/contact']);
  expect(body.parked.header.map(l=>l.href)).toEqual(['https://facebook.com/reem']);
  // Unticking a page does not park it (it comes back as a hidden row by itself).
  const off=toggle(m.top,2,false);
  const b2=toBody({...m,top:off},'tok',derivable(VIEW));
  expect(b2.header.links.map(l=>l.href)).toEqual(['/','/shop']);
  expect(b2.parked.header.map(l=>l.href)).toEqual(['https://facebook.com/reem']);
  expect(canonical(m,derivable(VIEW))).toBe(canonical(fromView(VIEW),derivable(VIEW)));
 });
 it('ticks to the end of what shows, unticks to the top of what does not, moves one step at a time',()=>{
  const m=fromView(VIEW);
  const on=toggle(m.top,4,true);
  expect(on.map(r=>r.href)).toEqual(['/','/shop','/contact','/track','https://facebook.com/reem']);
  const up=move(on,3,2);
  expect(up.map(r=>r.href).slice(0,4)).toEqual(['/','/shop','/track','/contact']);
  expect(move(on,0,-1)).toBe(on);
 });
 it('refuses to save a shown row with no name and a list past its limit',()=>{
  const m=fromView(VIEW);
  m.top[0]={...m.top[0],labels:{ar:' ',en:''}};
  expect(problems(m,VIEW.limits)).toContain('unnamed');
  expect(problems(fromView(VIEW),{...VIEW.limits,header:2})).toContain('top_full');
 });
 it('names each kind of link',()=>{
  expect([rowKind('/'),rowKind('/shop?lang=en'),rowKind('/category/c/9'),rowKind('https://wa.me/20100'),rowKind('https://x.com/a')])
   .toEqual(['home','page','category','whatsapp','link']);
 });
});

describe('counted Arabic',()=>{
 it('picks one, two, three to ten and eleven up',()=>{
  expect([1,2,3,10,11,100,103].map(countForm)).toEqual([0,1,2,2,3,3,2]);
 });
 it('never says «1 نصوص» or «2 منتج»',()=>{
  setUILang('ar');
  expect(countText(1,'english_only')).toBe('نص واحد مكتوب بالإنجليزي بس');
  expect(countText(2,'untranslated')).toBe('نصين لسه مش مترجمين');
  expect(countText(6,'products')).toBe('6 منتجات');
  expect(countText(12,'products')).toBe('12 منتج');
  expect(countText(2,'categories')).toBe('فئتين');
  expect(countText(1,'dead_links')).toBe('لينك واحد مش وراه صفحة');
  setUILang('en');
  expect(countText(1,'english_only')).toBe('One text is in English only');
  expect(countText(2,'untranslated')).toBe('Two texts are not translated yet');
 });
});

const item=(over:Partial<CheckItem>):CheckItem=>({id:'menu',level:'can_wait',ok:true,count:4,fix:{kind:'simple',screen:'menu'},...over});
const state:PublishState={live:true,public_url:null,published:true,pending:[],skipped:[],home:null,checklist:[],blocking:[],audience_version:'v',state_token:'s'};

describe('the checklist and the menu draft',()=>{
 it('words the menu item',()=>{
  setUILang('ar');
  expect(itemView(item({}))).toMatchObject({title:'القائمة فوق: 4 روابط',detail:'كل صفحة مهمة ليها رابط',action:'رتّب'});
  expect(itemView(item({draft:true,count:2}))).toMatchObject({title:'القائمة فوق: رابطين',detail:'فيها تعديلات هتتنشر مع الموقع'});
  expect(itemView(item({ok:false,unlinked:['تتبع الصيانة']}))).toMatchObject({title:'صفحة «تتبع الصيانة» مش في القائمة',action:'صلّح',tone:'warn'});
  expect(itemView(item({ok:false,unlinked:['تتبع الصيانة','حسابي']}))).toMatchObject({title:'صفحتين مش في القائمة',detail:'تتبع الصيانة، حسابي'});
  expect(itemView(item({ok:false,level:'must',conflict:true}))).toMatchObject({title:'القائمة اتعدّلت من الوضع المتقدّم',tone:'must'});
  expect(itemView({id:'products',level:'must',ok:true,count:7,categories:2,fix:null}).title).toBe('المنتجات ظاهرة: 7 منتجات في فئتين');
 });
 it('counts the menu draft as one change and lets it be published alone',()=>{
  setUILang('ar');
  const drafted={...state,chrome:{pending:true,conflict:false}};
  expect(statusLine(drafted)).toBe('تعديل واحد لسه متنشرش');
  expect(buttonText(drafted)).toBe('انشر التعديلات (1)');
  expect(canPublish(drafted)).toBe(true);
  expect(canPublish(state)).toBe(false);
 });
});
