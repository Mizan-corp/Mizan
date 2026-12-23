// @vitest-environment jsdom
import {describe,it,expect,beforeEach,afterEach,vi} from 'vitest';
import {createElement as h} from 'react';
import {render,fireEvent,cleanup,waitFor,screen,within} from '@testing-library/react';
import SimpleStudio from './SimpleStudio';
import {setUILang} from '../studio/uiStrings';
import {rememberSimpleLang} from './simpleStrings';
import type {SimpleState} from './simpleApi';
import type {PublishState} from './publishModel';
import type {Today} from './todayModel';
import {message,order,request,tracking} from './todayFixture';

// Typed mocks of GET /site/simple/today and the existing ERP endpoints its steps call: the same
// shapes test_simple_today_pg.py pins on the server.
const live:SimpleState={enabled:true,built:true,kit_version:1,state_token:'a'.repeat(64),live:true,
 answers:{name:{ar:'وريا',en:'Wirya'},whatsapp:'01067790350',languages:['ar','en'],activity:'retail',sells:{products:true,services:true,track:true,accounts:false}},
 prefill:{name:'وريا',phone:'01067790350',has_inventory:true,has_helpdesk:true,product_count:6,category_count:2},
 pages:[{id:'h',slug:'home',role:'home',kit_state:'untouched',status:'published',is_home:true,has_draft:false}]};
const ADDRESS='https://wirya-c.allmizan.live/site/wirya/';
const published:PublishState={live:true,public_url:ADDRESS,published:true,pending:[],skipped:[],home:null,checklist:[],blocking:[],audience_version:'v',state_token:'c'.repeat(64)};
const NOW='2026-12-23T09:45:00+00:00';
const sections={orders:{allowed:true,can_act:true,new:1,waiting:1},requests:{allowed:true,can_act:true,new:1,waiting:1},
 messages:{allowed:true,can_act:true,new:0,waiting:1},tracking:{allowed:true,can_act:false,new:1,waiting:0}};
const full:Today={now:NOW,since:'2026-12-23T08:00:00+00:00',window_days:7,sections,items:[tracking,message,request,order]};

type Call={method:string;path:string;body:unknown};
let calls:Call[]=[];
let routes:Record<string,(body:unknown,query:string)=>{status?:number;json:unknown}>={};
const json=(status:number,data:unknown)=>new Response(JSON.stringify(data),{status,headers:{'Content-Type':'application/json'}});
beforeEach(()=>{
 calls=[];
 routes={
  'GET /auth/me':()=>({json:{permissions:['site.manage','inventory','helpdesk:view','helpdesk:manage']}}),
  'GET /site/module-settings/inventory/simple':()=>({status:404,json:{}}),
  'GET /site/module-settings/inventory/choices':()=>({json:{products:{items:[]},categories:{items:[]}}}),
  'GET /site/settings':()=>({json:{value:{}}}),
  'GET /site/pages':()=>({json:{items:[]}}),
  'GET /site/simple/publish':()=>({json:published}),
  'GET /site/simple/today':(_b,q)=>({json:q.includes('items=false')?{...full,items:null}:full}),
  'POST /site/simple/today/seen':()=>({json:{since:NOW}}),
  'POST /site/orders/o1/status':b=>({json:{ok:true,status:(b as {status:string}).status,payment_status:'unpaid'}}),
  'PATCH /helpdesk/enquiries/r1/status':()=>({json:{status:'contacted'}}),
  'POST /site/forms/submissions/m1/read':()=>({json:{read_at:NOW}}),
 };
 vi.stubGlobal('fetch',vi.fn(async(input:string|URL|Request,init?:RequestInit)=>{
  const url=String(input).replace(/^\/api/,'');
  const method=init?.method??'GET';
  const body=init?.body?JSON.parse(String(init.body)):undefined;
  calls.push({method,path:url,body});
  const [path,query='']=url.split('?');
  const r=routes[method+' '+path];
  if(!r)return json(404,{detail:'not mocked'});
  const out=r(body,query);return json(out.status??200,out.json);
 }));
 vi.stubGlobal('matchMedia',(q:string)=>({matches:q.includes('reduce'),media:q,addEventListener(){},removeEventListener(){}}));
 vi.stubGlobal('scrollTo',()=>{});
 try{localStorage.clear()}catch{/* jsdom */}
 setUILang('ar');rememberSimpleLang('ar');
});
afterEach(()=>{cleanup();vi.unstubAllGlobals();setUILang('en')});

async function openToday(){
 render(h(SimpleStudio,{apiBase:'/api',initialState:live}));
 const card=await screen.findByRole('region',{name:'النهارده في موقعك'});
 return card;
}

describe('«النهارده في موقعك»',()=>{
 it('shows a card on the site’s home with what is new since the last visit',async()=>{
  const card=await openToday();
  expect(within(card).getByText('من آخر مرة فتحت')).toBeTruthy();
  expect(within(card).getByText('طلب جديد')).toBeTruthy();
  expect(within(card).getByText('طلب خدمة جديد')).toBeTruthy();
  expect(within(card).getByText('عميل سأل على جهازه')).toBeTruthy();
  expect(within(card).getByText('طلب مستني تأكيدك')).toBeTruthy();
  // The card only counts: no list, and the visit is not marked by looking at it.
  expect(calls.some(c=>c.path==='/site/simple/today?items=false')).toBe(true);
  expect(calls.some(c=>c.path==='/site/simple/today/seen')).toBe(false);
 });

 it('lists everything newest first, marks the visit, and takes an order one step at a time',async()=>{
  const card=await openToday();
  fireEvent.click(within(card).getByRole('button',{name:'افتح الطلبات والرسايل'}));
  const list=await screen.findByRole('list',{name:'اللي وصلك من الموقع'});
  const rows=within(list).getAllByRole('listitem');
  expect(rows.map(r=>r.getAttribute('data-kind'))).toEqual(['tracking','message','request','order']);
  await waitFor(()=>expect(calls.find(c=>c.path==='/site/simple/today/seen')?.body).toEqual({at:NOW}));

  const o=rows[3];
  expect(within(o).getByText('ORD-202612-4919')).toBeTruthy();
  expect(within(o).getByText('1,855 ج.م')).toBeTruthy();
  expect(within(o).getByText('مستني تأكيدك')).toBeTruthy();
  expect(within(o).getByText('رامة 8 جيجا، ماوس M90 × 2',{exact:false})).toBeTruthy();
  const wa=within(o).getByRole('link',{name:'كلّم العميل على واتساب'}) as HTMLAnchorElement;
  expect(wa.target).toBe('_blank');
  expect(decodeURIComponent(wa.href)).toBe('https://wa.me/201012345678?text=أهلاً منى علي، معاك وريا. بخصوص طلبك رقم ORD-202612-4919 من موقعنا.');
  expect((within(o).getByRole('link',{name:'افتح في ميزان'}) as HTMLAnchorElement).getAttribute('href')).toBe('/website');
  expect((within(rows[2]).getByRole('link',{name:'افتح في ميزان'}) as HTMLAnchorElement).getAttribute('href')).toBe('/helpdesk');

  fireEvent.click(within(o).getByRole('button',{name:'أكّد الطلب'}));
  await waitFor(()=>expect(within(o).getByText('مؤكد')).toBeTruthy());
  expect(calls.filter(c=>c.method==='POST'&&c.path==='/site/orders/o1/status').map(c=>c.body)).toEqual([{status:'confirmed'}]);
  expect(screen.getByText('اتأكد الطلب')).toBeTruthy();
  fireEvent.click(within(o).getByRole('button',{name:'ابدأ التحضير'}));
  await waitFor(()=>expect(within(o).getByRole('button',{name:'خرج للتوصيل'})).toBeTruthy());

  fireEvent.click(within(rows[2]).getByRole('button',{name:'اتكلمت معاه'}));
  await waitFor(()=>expect(within(rows[2]).getByText('اتكلمنا معاه')).toBeTruthy());
  expect(calls.find(c=>c.method==='PATCH')?.body).toEqual({status:'contacted'});
  fireEvent.click(within(rows[1]).getByRole('button',{name:'علّمها اتقرت'}));
  await waitFor(()=>expect(within(rows[1]).getByText('اتقرت')).toBeTruthy());
  expect(within(rows[0]).queryByRole('button')).toBeNull();

  // Filters by kind.
  fireEvent.click(screen.getByRole('button',{name:/^الطلبات/}));
  expect(within(screen.getByRole('list',{name:'اللي وصلك من الموقع'})).getAllByRole('listitem').map(r=>r.getAttribute('data-kind'))).toEqual(['order']);
  fireEvent.click(screen.getByRole('button',{name:'ارجع لموقعك'}));
  await screen.findByRole('region',{name:'النهارده في موقعك'});
 });

 it('says what the server refused, in plain words',async()=>{
  routes['POST /site/orders/o1/status']=()=>({status:400,json:{detail:'حدد المخزن الافتراضي لحسابك أولاً حتى يتحرك المخزون من مخزن معروف'}});
  const card=await openToday();
  fireEvent.click(within(card).getByRole('button',{name:'افتح الطلبات والرسايل'}));
  const list=await screen.findByRole('list',{name:'اللي وصلك من الموقع'});
  const o=within(list).getAllByRole('listitem')[3];
  fireEvent.click(within(o).getByRole('button',{name:'أكّد الطلب'}));
  expect((await within(o).findByRole('alert')).textContent).toBe('حدد المخزن الافتراضي لحسابك أولاً حتى يتحرك المخزون من مخزن معروف');
  expect(within(o).getByText('مستني تأكيدك')).toBeTruthy();
 });

 it('hides what the account may not see and says who to ask, in English too',async()=>{
  setUILang('en');rememberSimpleLang('en');
  const limited:Today={...full,since:null,sections:{orders:{allowed:false},requests:{allowed:true,can_act:false,new:1,waiting:1},messages:{allowed:false},tracking:{allowed:false}},
   items:[{...request,next:null}]};
  routes['GET /site/simple/today']=(_b,q)=>({json:q.includes('items=false')?{...limited,items:null}:limited});
  render(h(SimpleStudio,{apiBase:'/api',initialState:live}));
  const card=await screen.findByRole('region',{name:'Today on your site'});
  expect(within(card).getByText('in the last 7 days')).toBeTruthy();
  expect(within(card).getByText('one new service request')).toBeTruthy();
  fireEvent.click(within(card).getByRole('button',{name:'Open orders and messages'}));
  const list=await screen.findByRole('list',{name:'What came in from your site'});
  const rows=within(list).getAllByRole('listitem');
  expect(rows.map(r=>r.getAttribute('data-kind'))).toEqual(['request']);
  expect(within(rows[0]).getByText('Waiting for your call')).toBeTruthy();
  expect(within(rows[0]).queryByRole('button')).toBeNull();
  expect(within(rows[0]).getByRole('link',{name:'WhatsApp the customer'})).toBeTruthy();
  expect(screen.getByText('Site orders are hidden from this account. Ask the shop owner.')).toBeTruthy();
 });

 it('is one tap from «موقعك اتنشر»',async()=>{
  routes['GET /site/simple/publish']=()=>({json:{...published,published:false,live:false,pending:[{id:'h',slug:'home',role:'home',titles:{ar:'الرئيسية'},reason:'changed',private:false}]}});
  routes['POST /site/simple/publish']=()=>({json:{...published,result:'published',pages:[{id:'h',slug:'home',role:'home',reason:'changed',public:true,steps:['published']}]}});
  render(h(SimpleStudio,{apiBase:'/api',initialState:live}));
  fireEvent.click(await screen.findByRole('button',{name:'انشر'}));
  fireEvent.click(await screen.findByRole('button',{name:'انشر الموقع'}));
  fireEvent.click(await screen.findByRole('button',{name:'شوف الطلبات والرسايل'}));
  expect(await screen.findByRole('list',{name:'اللي وصلك من الموقع'})).toBeTruthy();
 });
});
