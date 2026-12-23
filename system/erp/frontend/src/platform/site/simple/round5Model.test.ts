import {describe,it,expect} from 'vitest';
import {brandFor,footerLinks,fromView,ownRows,problems,stopFollowing,toBody,toggle,type MenuView} from './menuModel';
import {lineRows} from './Menu';
import {VIEW} from './menuFixture';
import {itemView,type CheckItem} from './publishModel';
import {setUILang} from '../studio/uiStrings';

const hrefs=(rows:{href:string}[])=>rows.map(r=>r.href);
const FOLLOWING:MenuView={...VIEW,footer:{...VIEW.footer,follows:true}};

describe('the header brand (round 5: the preview matches the public header)',()=>{
 it('shows the logo alone unless the name is asked for, and the name alone without a logo',()=>{
  expect(brandFor(VIEW.shop,'en')).toEqual({name:'Reem',logo:'/uploads/reem-logo.png',showName:false});
  expect(brandFor({...VIEW.shop!,show_name:true},'ar')).toEqual({name:'ريم',logo:'/uploads/reem-logo.png',showName:true});
  expect(brandFor({name:{ar:'ريم'},logo:null,show_name:false},'en')).toEqual({name:'ريم',logo:null,showName:true});
 });
});

describe('«زي القائمة»',()=>{
 it('puts the menu first and the page bottom own links after, once each',()=>{
  const m=fromView(FOLLOWING);
  expect(m.follows).toBe(true);
  expect(hrefs(footerLinks(m))).toEqual(['/','/shop','/contact','/policies']);
  expect(hrefs(ownRows(m).filter(r=>r.on))).toEqual(['/policies']);
  // The menu's pages are not listed again as unticked rows of the page bottom.
  expect(ownRows(m).some(r=>r.href==='/shop')).toBe(false);
  const body=toBody(m,'t'.repeat(64));
  expect(body.footer).toMatchObject({follows:true,links:[{href:'/policies',labels:{ar:'السياسات',en:'Policies'}}]});
 });
 it('takes a page ticked in the menu into the page bottom, and keeps the count to the limit',()=>{
  let m=fromView(FOLLOWING);
  m={...m,top:toggle(m.top,m.top.findIndex(r=>r.href==='/track'),true)};
  expect(hrefs(footerLinks(m))).toEqual(['/','/shop','/contact','/track','/policies']);
  expect(problems(m,{...VIEW.limits,footer:4})).toContain('bottom_full');
  expect(problems(m,VIEW.limits)).not.toContain('bottom_full');
 });
 it('switched off, the page bottom keeps what it showed as its own list',()=>{
  const m=stopFollowing(fromView(FOLLOWING));
  expect(m.follows).toBe(false);
  expect(hrefs(m.bottom.filter(r=>r.on))).toEqual(['/','/shop','/contact','/policies']);
  expect(toBody(m,'t'.repeat(64)).footer.follows).toBe(false);
  expect(hrefs(toBody(m,'t'.repeat(64)).footer.links)).toEqual(['/','/shop','/contact','/policies']);
 });
});

describe('the menu rows (round 5: «7 من 8» with 9 rows)',()=>{
 it('does not add the home page twice when the menu links it by its own address',()=>{
  const v:MenuView={...VIEW,header:{...VIEW.header,links:[{href:'/home',labels:{ar:'الرئيسية',en:'Home'}},...VIEW.header.links.slice(1)]},
   pages:VIEW.pages.map(p=>p.slug==='home'?{...p,is_home:true}:p)};
  const m=fromView(v);
  expect(m.top.filter(r=>r.labels.ar==='الرئيسية').length).toBe(1);
  expect(m.bottom.filter(r=>r.labels.ar==='الرئيسية').length).toBe(1);
 });
 it('gives a page-bottom line the rows its words need',()=>{
  expect(lineRows('')).toBe(2);
  expect(lineRows('Saturday – Thursday · Open 24 hours · Friday closed')).toBe(3);
  expect(lineRows('x'.repeat(120))).toBe(5);
 });
});

describe('the home page main headings item',()=>{
 const item:CheckItem={id:'home_title',level:'can_wait',ok:false,count:2,title:{ar:'الرئيسية',en:'Home'},hero:{ar:'صيانة اللابتوب'},
  fix:{kind:'action',action:'home_title',node_id:'n_title1'}};
 it('quotes the titles in the language the owner reads, the other one when missing',()=>{
  setUILang('ar');
  expect(itemView(item).title).toBe('الصفحة الرئيسية فيها عنوانين رئيسيين: «الرئيسية» و«صيانة اللابتوب»');
  expect(itemView(item).action).toBe('احذف العنوان المكرر');
  setUILang('en');
  expect(itemView(item).title).toBe('The home page has two main headings: «Home» and «صيانة اللابتوب»');
  expect(itemView(item).tone).toBe('warn');
 });
});
