// @vitest-environment jsdom
// ADR-020 Phase 1 in the Simple Studio: «شكل المتجر الجديد» in «المحل» (a draft on a live site),
// and «حطّ شريط العنوان» in the publish list for pages that open with a white title card.
import {describe,it,expect,beforeEach,afterEach,vi} from 'vitest';
import {createElement as h} from 'react';
import {render,fireEvent,cleanup,waitFor,screen,within} from '@testing-library/react';
import SimpleStudio from './SimpleStudio';
import {setUILang} from '../studio/uiStrings';
import type {SimpleState} from './simpleApi';
import type {MenuView} from './menuModel';
import type {PublishState} from './publishModel';
import {VIEW} from './menuFixture';

const built:SimpleState={enabled:true,built:true,kit_version:1,state_token:'a'.repeat(64),live:true,
 answers:{name:{ar:'ريم',en:'Reem'},whatsapp:'01067790350',languages:['ar','en'],activity:'retail',sells:{products:true,services:false,track:true,accounts:false}},
 prefill:{name:'ريم',phone:'01067790350',has_inventory:true,has_helpdesk:false,product_count:6,category_count:2},
 pages:[{id:'1',slug:'home',role:'home',kit_state:'untouched',status:'published',is_home:true,has_draft:false}]};
const publishState:PublishState={live:true,public_url:'https://reem-c.shop.test/site/reem/',published:true,pending:[],chrome:{pending:false,conflict:false},skipped:[],home:null,
 checklist:[{id:'title_bands',level:'can_wait',ok:false,count:2,pages:[
   {id:'p-about',titles:{ar:'من نحن',en:'About us'},heading:{ar:'من نحن',en:'About us'}},
   {id:'p-policies',titles:{ar:'السياسات'},heading:{ar:'سياسات وريا'}}],
             fix:{kind:'action',action:'title_bands'}}],
 blocking:[],audience_version:'mizan.site-audience.connected-data.v1',state_token:'c'.repeat(64)};

type Call={method:string;path:string;body:unknown};
let calls:Call[]=[];
let routes:Record<string,(body:unknown)=>{status?:number;json:unknown}>={};
const json=(status:number,data:unknown)=>new Response(JSON.stringify(data),{status,headers:{'Content-Type':'application/json'}});
beforeEach(()=>{
 calls=[];
 let view:MenuView={...VIEW};
 routes={
  'GET /auth/me':()=>({json:{permissions:['site.design','inventory']}}),
  'GET /site/module-settings/inventory/simple':()=>({status:404,json:{}}),
  'GET /site/module-settings/inventory/choices':()=>({json:{products:{items:[]},categories:{items:[]}}}),
  'GET /site/settings':()=>({json:{value:{header:{brand:'ريم'}}}}),
  'GET /site/pages':()=>({json:{items:[]}}),
  'GET /site/simple/publish':()=>({json:publishState}),
  'GET /site/simple/menu':()=>({json:view}),
  'PUT /site/simple/menu':b=>{const body=b as {header:MenuView['header'];footer:MenuView['footer']};view={...view,header:body.header,footer:body.footer,draft:true,token:'u'.repeat(64)};return {json:{...view,outcome:'draft'}}},
  'PUT /site/simple/shop':b=>{const body=b as {name:{ar?:string;en?:string};logo:string|null;show_name:boolean};view={...view,shop:{name:body.name,logo:body.logo,show_name:body.show_name,storefront:(body as {storefront?:boolean}).storefront},draft:true,token:'s'.repeat(64)};return {json:{...view,outcome:'draft'}}},
  'POST /site/simple/title-bands':()=>({json:{...publishState,checklist:[],pending:[{id:'1',slug:'home',role:'home',titles:{ar:'الرئيسية'},reason:'changed',private:false}]}}),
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
});
afterEach(()=>{cleanup();vi.unstubAllGlobals();setUILang('en')});

const last=(method:string,path:string)=>[...calls].reverse().find(c=>c.method===method&&c.path===path);

describe('«شكل المتجر الجديد»',()=>{
 it('is off for a site without it, and turning it on saves a draft that waits for «انشر»',async()=>{
  setUILang('ar');
  render(h(SimpleStudio,{apiBase:'/api',initialState:built}));
  const card=await screen.findByRole('region',{name:'المحل'});
  fireEvent.click(within(card).getByRole('button',{name:'غيّر الاسم أو الشعار'}));
  const sheet=await screen.findByRole('dialog',{name:'المحل'});
  const toggle=within(sheet).getByRole('switch',{name:/شكل المتجر الجديد/}) as HTMLInputElement;
  expect(toggle.checked).toBe(false);
  expect(within(sheet).getByText('الهيدر والفوتر زي ما هما دلوقتي.')).toBeTruthy();
  fireEvent.click(toggle);
  expect(within(sheet).getByText(/شريط تنقل تحت على الموبايل/)).toBeTruthy();
  // The switch is a chrome draft: the count of what waits for «انشر» follows at once, no reload.
  expect((await screen.findAllByText('كل التعديلات منشورة')).length).toBeGreaterThan(0);
  routes['GET /site/simple/publish']=()=>({json:{...publishState,chrome:{pending:true,conflict:false}}});
  fireEvent.click(within(sheet).getByRole('button',{name:'احفظ'}));
  await waitFor(()=>expect(last('PUT','/site/simple/shop')?.body).toMatchObject({storefront:true}));
  await waitFor(()=>expect(screen.queryByRole('dialog',{name:'المحل'})).toBeNull());
  expect(within(card).getByText('اتحفظت، وهتظهر للناس لما تنشر')).toBeTruthy();
  expect((await screen.findAllByText('تعديل واحد لسه متنشرش')).length).toBeGreaterThan(0);
  // Opened again, the switch shows the saved draft; closing without a change writes nothing.
  const writes=calls.filter(c=>c.method==='PUT').length;
  fireEvent.click(within(card).getByRole('button',{name:'غيّر الاسم أو الشعار'}));
  const again=await screen.findByRole('dialog',{name:'المحل'});
  expect((within(again).getByRole('switch',{name:/شكل المتجر الجديد/}) as HTMLInputElement).checked).toBe(true);
  fireEvent.click(within(again).getByRole('button',{name:'احفظ'}));
  await waitFor(()=>expect(screen.queryByRole('dialog',{name:'المحل'})).toBeNull());
  expect(calls.filter(c=>c.method==='PUT').length).toBe(writes);
 });
});

describe('title cards become the title band',()=>{
 it('names each page with the title its band prints, and swaps one page or all of them',async()=>{
  setUILang('ar');
  render(h(SimpleStudio,{apiBase:'/api',initialState:built}));
  fireEvent.click(await screen.findByRole('button',{name:'انشر'}));
  await screen.findByText('صفحتين بيبدأوا بعنوانهم في كارت');
  // A page whose heading is not the page's name is offered too, with its own heading.
  expect(screen.getByText('«سياسات وريا»')).toBeTruthy();
  expect(screen.getByText('صفحة «السياسات»')).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'حطّ شريط العنوان: السياسات'}));
  await screen.findByText(/حطّينا شريط العنوان في الصفحة دي في المسودة/);
  expect(last('POST','/site/simple/title-bands')!.body).toEqual({state_token:'c'.repeat(64),page_id:'p-policies'});
 });

 it('does every page at once from the item\'s own button',async()=>{
  setUILang('ar');
  render(h(SimpleStudio,{apiBase:'/api',initialState:built}));
  fireEvent.click(await screen.findByRole('button',{name:'انشر'}));
  fireEvent.click(await screen.findByRole('button',{name:'حطّه في كل الصفحات'}));
  await screen.findByText(/حطّينا شريط العنوان مكان كروت العناوين في المسودات/);
  expect(last('POST','/site/simple/title-bands')!.body).toEqual({state_token:'c'.repeat(64)});
  expect(screen.queryByText(/في كارت/)).toBeNull();
 });

 it('quotes the one page by its title in the language the owner reads',async()=>{
  const {itemView}=await import('./publishModel');
  setUILang('en');
  const item={id:'title_bands',level:'can_wait' as const,ok:false,count:1,pages:[{id:'p1',titles:{ar:'من نحن',en:'About us'},heading:{en:'About us'}}],fix:{kind:'action' as const,action:'title_bands' as const}};
  expect(itemView(item).title).toBe('The page “About us” opens with its title in a card, not in the title band');
  expect(itemView(item).action).toBe('Use the title band');
 });
});
