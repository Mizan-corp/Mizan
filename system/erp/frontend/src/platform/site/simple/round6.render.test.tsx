// @vitest-environment jsdom
// Owner trial round 6 in the Simple Studio: «احفظ» on «المحل» with nothing changed writes nothing,
// «خلّي آخر الصفحة زي القائمة؟» after the wizard added pages to the menu, and «اعمل جولة».
import {describe,it,expect,beforeEach,afterEach,vi} from 'vitest';
import {createElement as h} from 'react';
import {render,fireEvent,cleanup,configure,waitFor,screen,within} from '@testing-library/react';
import SimpleStudio from './SimpleStudio';
import {MenuSummary} from './Menu';
import Tour from './Tour';
import {sameShop} from './Shop';
import {setUILang} from '../studio/uiStrings';
import {createMenuClient,type MenuView} from './menuModel';
import type {SimpleState} from './simpleApi';
import type {PublishState} from './publishModel';
import {tourItems,type TourFacts} from './tourModel';
import {VIEW} from './menuFixture';

// A busy machine (rules.sh, a release) needs far longer than the usual second to draw the first screen.
configure({asyncUtilTimeout:20_000});
vi.setConfig({testTimeout:90_000});

const built:SimpleState={enabled:true,built:true,kit_version:1,state_token:'a'.repeat(64),live:true,
 answers:{name:{ar:'ريم',en:'Reem'},whatsapp:'01067790350',languages:['ar','en'],activity:'retail',sells:{products:true,services:false,track:true,accounts:false}},
 prefill:{name:'ريم',phone:'01067790350',has_inventory:true,has_helpdesk:false,product_count:6,category_count:2},
 pages:[{id:'1',slug:'home',role:'home',kit_state:'untouched',status:'published',is_home:true,has_draft:false}]};
const published:PublishState={live:true,public_url:'https://reem-c.shop.test/site/reem/',published:true,pending:[],chrome:{pending:false,conflict:false},skipped:[],home:null,
 checklist:[],blocking:[],audience_version:'mizan.site-audience.connected-data.v1',state_token:'c'.repeat(64)};
const switches={consent_version:'v4',wording:'w',recorded_schema:'v4',show_prices:true,show_images:true,currency:'EGP',on_site:['p1'],
 counts:{active:2,on_site:1,no_photo:0},limit:200,needs_align:[],public_ready:true};

type Call={method:string;path:string;body:unknown};
let calls:Call[]=[];
let routes:Record<string,(body:unknown)=>{status?:number;json:unknown}>={};
let view:MenuView;
const json=(status:number,data:unknown)=>new Response(JSON.stringify(data),{status,headers:{'Content-Type':'application/json'}});
beforeEach(()=>{
 calls=[];
 view={...VIEW};
 routes={
  'GET /auth/me':()=>({json:{permissions:['site.design','inventory']}}),
  'GET /site/module-settings/inventory/simple':()=>({json:switches}),
  'GET /site/module-settings/inventory/choices':()=>({json:{products:{items:[]},categories:{items:[]}}}),
  'GET /site/settings':()=>({json:{value:{header:{brand:'ريم'}}}}),
  'GET /site/pages':()=>({json:{items:[]}}),
  'GET /site/simple/publish':()=>({json:published}),
  'GET /site/simple/menu':()=>({json:view}),
  'PUT /site/simple/menu':b=>{const body=b as {header:MenuView['header'];footer:MenuView['footer']};view={...view,header:body.header,footer:body.footer,draft:true,token:'u'.repeat(64)};return {json:{...view,outcome:'draft'}}},
  'PUT /site/simple/shop':()=>({json:{...view,outcome:'unchanged'}}),
 };
 vi.stubGlobal('fetch',vi.fn(async(input:string|URL|Request,init?:RequestInit)=>{
  const url=String(input).replace(/^\/api/,'');
  const method=init?.method??'GET';
  const body=init?.body?JSON.parse(String(init.body)):undefined;
  calls.push({method,path:url,body});
  const r=routes[method+' '+url.split('?')[0]];
  if(!r)return json(404,{detail:'not mocked'});
  const out=r(body);return json(out.status??200,out.json);
 }));
 vi.stubGlobal('matchMedia',(q:string)=>({matches:q.includes('reduce'),media:q,addEventListener(){},removeEventListener(){}}));
 vi.stubGlobal('scrollTo',()=>{});
 try{localStorage.clear()}catch{/* jsdom */}
 setUILang('ar');
});
afterEach(()=>{cleanup();vi.unstubAllGlobals();setUILang('en')});

describe('«المحل» with nothing changed',()=>{
 it('closes without writing anything, so nothing waits for «انشر»',async()=>{
  render(h(SimpleStudio,{apiBase:'/api',initialState:built}));
  const card=await screen.findByRole('region',{name:'المحل'});
  fireEvent.click(within(card).getByRole('button',{name:'غيّر الاسم أو الشعار'}));
  const sheet=await screen.findByRole('dialog',{name:'المحل'});
  fireEvent.click(within(sheet).getByRole('button',{name:'احفظ'}));
  await waitFor(()=>expect(screen.queryByRole('dialog',{name:'المحل'})).toBeNull());
  expect(calls.some(c=>c.method==='PUT'&&c.path==='/site/simple/shop')).toBe(false);
 });
 it('compares what each language reads',()=>{
  const was={name:{ar:'ريم',en:'Reem'},logo:'/l.png',show_name:false};
  expect(sameShop({name:{ar:'ريم',en:'Reem'},logo:'/l.png',show_name:false},was,['ar','en'])).toBe(true);
  expect(sameShop({name:{ar:'ريم',en:'Reem Shop'},logo:'/l.png',show_name:false},was,['ar','en'])).toBe(false);
  expect(sameShop({name:{ar:'ريم'},logo:'/l.png',show_name:true},was,['ar'])).toBe(false);
 });
});

describe('«خلّي آخر الصفحة زي القائمة؟»',()=>{
 const client=()=>createMenuClient({baseUrl:'/api'});
 it('is offered when the wizard put pages in the menu and the page bottom lacks them',async()=>{
  view={...VIEW,header:{...VIEW.header,links:[...VIEW.header.links,{href:'/track',labels:{ar:'تتبع الصيانة',en:'Track a repair'}}]},footer:{...VIEW.footer,follows:false}};
  render(h(MenuSummary,{client:client(),added:['track'],onOpen:()=>{}}));
  const offer=await screen.findByRole('group',{name:'خلّي آخر الصفحة زي القائمة؟'});
  expect(offer.textContent).toContain('تتبع الصيانة اتضافت للقائمة فوق');
  fireEvent.click(within(offer).getByRole('button',{name:'خلّيها زي القائمة'}));
  await waitFor(()=>expect(calls.find(c=>c.method==='PUT'&&c.path==='/site/simple/menu')?.body).toMatchObject({footer:{follows:true}}),{timeout:3000});
  await waitFor(()=>expect(screen.queryByRole('group',{name:'خلّي آخر الصفحة زي القائمة؟'})).toBeNull());
 });
 it('is not offered without new pages, or once declined',async()=>{
  view={...VIEW,header:{...VIEW.header,links:[...VIEW.header.links,{href:'/track',labels:{ar:'تتبع الصيانة'}}]},footer:{...VIEW.footer,follows:false}};
  const {unmount}=render(h(MenuSummary,{client:client(),added:[],onOpen:()=>{}}));
  await screen.findByText('القائمة فوق');
  expect(screen.queryByRole('group',{name:'خلّي آخر الصفحة زي القائمة؟'})).toBeNull();
  unmount();
  render(h(MenuSummary,{client:client(),added:['track'],onOpen:()=>{}}));
  fireEvent.click(within(await screen.findByRole('group',{name:'خلّي آخر الصفحة زي القائمة؟'})).getByRole('button',{name:'لأ، سيبها'}));
  expect(screen.queryByRole('group',{name:'خلّي آخر الصفحة زي القائمة؟'})).toBeNull();
  expect(calls.some(c=>c.method==='PUT')).toBe(false);
 });
});

describe('«اعمل جولة»',()=>{
 it('ticks each step from the shop\'s real state',()=>{
  const base:TourFacts={shop:{name:{ar:'ريم'},logo:null,show_name:false},languages:['ar','en'],switches:null,hasInventory:true,publish:null,live:false,shared:false};
  const done=(f:TourFacts)=>tourItems(f).filter(i=>i.done).map(i=>i.id);
  expect(tourItems(base).map(i=>i.id)).toEqual(['shop','logo','products','publish','share']);
  expect(done(base)).toEqual([]);
  expect(done({...base,shop:{name:{ar:'ريم',en:'Reem'},logo:'/l.png',show_name:false}})).toEqual(['shop','logo']);
  expect(done({...base,switches:switches as never,publish:published,shared:true})).toEqual(['products','publish','share']);
  expect(done({...base,publish:{...published,pending:[{id:'1',slug:'home',role:'home',titles:{},reason:'changed' as const,private:false}]}})).toEqual([]);
  expect(tourItems({...base,hasInventory:false}).map(i=>i.id)).not.toContain('products');
  // The name is there in one language: the step asks for the other one, not for "the name".
  const name=(f:Partial<TourFacts>)=>tourItems({...base,...f})[0]!.action;
  expect([name({}),name({shop:{name:{en:'Reem'},logo:null,show_name:false}}),name({shop:{name:{},logo:null,show_name:false}})]).toEqual(['اكتبه بالإنجليزي','اكتبه بالعربي','اكتب الاسم']);
 });
 it('asks for no name and no logo before it knows they are missing',async()=>{
  render(h(Tour,{menu:{...createMenuClient({baseUrl:'/api'}),get:()=>new Promise<never>(()=>{})},switches:null,hasInventory:true,publish:null,live:false,name:'ريم',onStep:()=>{}}));
  const tour=screen.getByRole('region',{name:'اعمل جولة'});
  expect(within(tour).queryByRole('button',{name:'اكتب الاسم'})).toBeNull();
  expect(within(tour).queryByRole('button',{name:'حط الشعار'})).toBeNull();
  expect(within(tour).getByRole('button',{name:'افتح المنتجات'})).toBeTruthy();
 });
 it('sits on the home, opens each step and hides for good',async()=>{
  const {unmount}=render(h(SimpleStudio,{apiBase:'/api',initialState:built}));
  const tour=await screen.findByRole('region',{name:'اعمل جولة'});
  // the shop's name in both languages, the logo, products on the site and nothing pending: done
  await waitFor(()=>expect(within(tour).getByText('فاضل 1 من 5')).toBeTruthy());
  const share=within(tour).getByRole('link',{name:'ابعته على واتساب'});
  expect(share.getAttribute('href')).toContain('wa.me');
  fireEvent.click(share);
  expect(within(tour).getByText('خلصت الجولة')).toBeTruthy();
  fireEvent.click(within(tour).getByRole('button',{name:'اخفي الجولة'}));
  expect(screen.queryByRole('region',{name:'اعمل جولة'})).toBeNull();
  unmount();
  render(h(SimpleStudio,{apiBase:'/api',initialState:built}));
  await screen.findByRole('region',{name:'المحل'});
  expect(screen.queryByRole('region',{name:'اعمل جولة'})).toBeNull();
 });
 it('offers the link to share only once the site is published',async()=>{
  routes['GET /site/simple/publish']=()=>({json:{...published,live:false,published:false}});
  render(h(SimpleStudio,{apiBase:'/api',initialState:{...built,live:false}}));
  const tour=await screen.findByRole('region',{name:'اعمل جولة'});
  await within(tour).findByText('بعد ما تنشر');
  expect(within(tour).queryByRole('link',{name:'ابعته على واتساب'})).toBeNull();
 });
 it('opens «المحل» for the name and the logo steps',async()=>{
  view={...VIEW,shop:{name:{ar:'ريم'},logo:null,show_name:false}};
  render(h(SimpleStudio,{apiBase:'/api',initialState:built}));
  const tour=await screen.findByRole('region',{name:'اعمل جولة'});
  fireEvent.click(await within(tour).findByRole('button',{name:'حط الشعار'}));
  expect(await screen.findByRole('dialog',{name:'المحل'})).toBeTruthy();
 });
});
