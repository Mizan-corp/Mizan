import {describe,it,expect} from 'vitest';
import type {PageNode} from '../../studio/pagetree';
import kit from './kitPages.fixture.json';
import {blocked,defaults,offered,optionsBody,optionsProblem,productRoom,type Gallery} from './gallery';
import {groupLocked,groupRows,groups,insertRows,moveGroup,removeGroup,rowAfter,sections,titleBand,walk} from './editModel';

const pages=kit as unknown as Record<'home'|'shop'|'product'|'checkout'|'policies',PageNode>;
const home=pages.home;
const gallery=(over:Partial<Gallery['data']>={},reasons:Record<string,string>={}):Gallery=>({
 kinds:['products','category','categories','services','banner','why','reviews','faq','ask','hours','whatsapp'].map(kind=>({kind:kind as never,group:'yours',reason:reasons[kind]??null})),
 data:{languages:['ar','en'],products:[{id:'p1',name:'ماوس',name_en:'Mouse',price:'295',image_url:null,category_id:'c1'}],categories:[{id:'c1',name:'ماوسات',count:1}],
  services:[],whatsapp:'01012345678',pages:['/','/shop','/contact','/category'],ask:{ar:'اطلب أي جهاز أو قطعة',en:'Ask for any device or part'},...over},
 limits:{card_sections:4,fixed_cards:12,counts:[2,4,6]},starter:[]});
const card=(limit:number):PageNode=>({id:'n_cardrow'+limit+'0000001',type:'columns',settings:{},content:{},children:[{id:'n_cardcol'+limit+'0000001',type:'column',settings:{},content:{},children:[],
 card:{schema:'mizan.page-card.experimental.v0',content:{ar:{module:'inventory',source:'website_cards',limit,targets:{name:'n_a',price:'n_b',image:'n_c'}}}} as never}]});

describe('a strip a module brings',()=>{
 const brought=(reason:string|null):Gallery=>{const g=gallery();return {...g,kinds:[...g.kinds,{kind:'module:notes',group:'yours',reason,
  name:{ar:'آخر الملاحظات',en:'Latest notes'},line:{ar:'سطر',en:'A line'},empty:{ar:'اكتب واحدة الأول.',en:'Write one first.'}}]}};
 it('is offered after the built-in ones, in its own words',()=>{
  const ar=offered(brought(null),'ar',s=>s,home),en=offered(brought(null),'en',s=>s,home);
  expect(ar).toHaveLength(12);
  expect(ar[11]).toEqual({kind:'module:notes',group:'yours',name:'آخر الملاحظات',line:'سطر',why:null});
  expect(en[11]).toMatchObject({name:'Latest notes',line:'A line'});
  expect(offered(gallery(),'ar',s=>s,home)).toHaveLength(11);
 });
 it('says why it cannot be added yet, and takes no choices',()=>{
  expect(offered(brought('اكتب واحدة الأول.'),'en',s=>s,home)[11].why).toBe('Write one first.');
  expect(optionsBody('module:notes',defaults('module:notes',brought(null),home))).toEqual({});
  expect(optionsProblem('module:notes',{})).toBeNull();
 });
});

describe('sections as the owner sees them',()=>{
 it('keeps a title band with the cards or tiles it names',()=>{
  const spans=groups(home);
  const rows=sections(home);
  const products=spans.find(g=>walk(rows[g.end]).some(n=>n.card))!;
  expect(products.end-products.start).toBe(1);
  expect(titleBand(rows[products.start])).toBe(true);
  // one category tile is a band of its own, not a title's row of tiles
  expect(spans.filter(g=>g.end>g.start).length).toBe(1);
  expect(spans.reduce((n,g)=>n+g.end-g.start+1,0)).toBe(rows.length);
  expect(titleBand(rows[0])).toBe(false);
 });
 it('moves, deletes and inserts whole sections',()=>{
  const spans=groups(home);
  const g=spans.findIndex(s=>s.end>s.start&&walk(sections(home)[s.end]).some(n=>n.card));
  const moved=moveGroup(home,g,0);
  expect(groupRows(moved,0).map(r=>r.id)).toEqual(groupRows(home,g).map(r=>r.id));
  expect(walk(moved).length).toBe(walk(home).length);
  const gone=removeGroup(home,g);
  expect(sections(gone).length).toBe(sections(home).length-2);
  expect(rowAfter(home,g)).toBe(spans[g].end+1);
  expect(rowAfter(home,null)).toBe(sections(home).length);
  const extra={...card(2),id:'n_extrarow0000001'};
  expect(sections(insertRows(home,1,[extra]))[1].id).toBe('n_extrarow0000001');
  expect(groupLocked(pages.shop,groups(pages.shop).length-1)).toBe(true);
  expect(removeGroup(pages.shop,groups(pages.shop).length-1)).toBe(pages.shop);
 });
});

describe('what fits on a page',()=>{
 it('counts product sections and fixed cards the way the server does',()=>{
  expect(productRoom(home)).toEqual({sections:3,cards:8,why:null});
  expect(productRoom(pages.policies)).toEqual({sections:4,cards:12,why:null});
  const full={...home,children:[...home.children!,card(6),card(2)]};
  expect(productRoom(full).why).toBe('cards');
  const four={...pages.policies,children:[card(1),card(1),card(1),card(1)]};
  expect(productRoom(four).why).toBe('sections');
  const category={...home,children:[{...home.children![0],repeat:{} as never}]};
  expect(productRoom(category).why).toBe('repeat');
 });
 it('says why a kind cannot go in, the workspace reason first',()=>{
  const g=gallery({},{services:'الدعم الفني مش مفعّل في مساحة العمل دي.'});
  expect(blocked('services',g,home)).toContain('الدعم الفني');
  expect(blocked('why',g,home)).toBe(null);
  const four={...pages.policies,children:[card(1),card(1),card(1),card(1)]};
  expect(blocked('products',g,four)).toContain('4 أقسام');
  expect(blocked('banner',g,four)).toBe(null);
 });
 it('starts from the shop data and sends only each kind\'s choices',()=>{
  const g=gallery();
  expect(defaults('category',g,home)).toEqual({count:4,category_id:'c1'});
  expect(defaults('products',g,{...home,children:[...home.children!,card(6)]}).count).toBe(2);
  expect(defaults('whatsapp',g)).toEqual({number:'01012345678'});
  expect(defaults('banner',g).link).toBe('/shop');
  expect(optionsBody('products',{count:4,pick:['p1']})).toEqual({count:2,pick:['p1']});
  expect(optionsBody('banner',{background:'brand',photo:'/uploads/x.png',link:'/contact'})).toEqual({background:'brand',link:'/contact'});
  expect(optionsProblem('banner',{background:'photo'})).toContain('صورة');
  expect(optionsProblem('whatsapp',{number:'12'})).toContain('رقم');
  expect(optionsProblem('categories',{ids:[]})).toContain('فئة');
  expect(optionsProblem('why',{})).toBe(null);
 });
 it('sends the Google Maps link of the address & hours section only when there is one',()=>{
  expect(defaults('hours',gallery())).toEqual({address:'',hours:'',map:''});
  expect(optionsBody('hours',{address:'x',hours:'',map:''})).toEqual({address:'x',hours:''});
  expect(optionsBody('hours',{address:'x',hours:'',map:' https://maps.app.goo.gl/AbC '})).toEqual({address:'x',hours:'',map:'https://maps.app.goo.gl/AbC'});
  expect(optionsProblem('hours',{map:'https://maps.app.goo.gl/AbC'})).toBe(null);
  expect(optionsProblem('hours',{map:'https://www.google.com/maps/place/Suez'})).toBe(null);
  expect(optionsProblem('hours',{map:''})).toBe(null);
  for(const map of ['https://evil.test/maps','https://wa.me/2010','http://maps.app.goo.gl/x','maps'])
   expect(optionsProblem('hours',{map})).toContain('خرايط جوجل');
 });
});
