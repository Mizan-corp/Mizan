// @vitest-environment jsdom
import {describe,it,expect,beforeEach,afterEach,vi} from 'vitest';
import {createElement as h} from 'react';
import {render,fireEvent,cleanup,waitFor,screen,within} from '@testing-library/react';
import SimpleStudio from './SimpleStudio';
import {setUILang} from '../studio/uiStrings';
import {rememberSimpleLang} from './simpleStrings';
import type {SimpleState} from './simpleApi';
import type {CheckItem,PublishState} from './publishModel';
import type {Today} from './todayModel';
import {confirmedMessages,message,order,request,tracking} from './todayFixture';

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
  'GET /auth/me':()=>({json:{permissions:['site.design','site.orders','site.messages','inventory','helpdesk:view','helpdesk:manage']}}),
  'GET /site/module-settings/inventory/simple':()=>({status:404,json:{}}),
  'GET /site/module-settings/inventory/choices':()=>({json:{products:{items:[]},categories:{items:[]}}}),
  'GET /site/settings':()=>({json:{value:{}}}),
  'GET /site/pages':()=>({json:{items:[]}}),
  'GET /site/simple/publish':()=>({json:published}),
  'GET /site/simple/today':(_b,q)=>({json:q.includes('items=false')?{...full,items:null}:full}),
  'POST /site/simple/today/seen':()=>({json:{since:NOW}}),
  'POST /site/orders/o1/status':b=>({json:{ok:true,status:(b as {status:string}).status,payment_status:'unpaid',messages:{...confirmedMessages,consent:{agreed:false,source:'team',by:'منى',at:NOW}}}}),
  'POST /customer-messages/opened':()=>({json:{ok:true}}),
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
 const card=await screen.findByRole('region',{name:'اللي وصلك من موقعك'});
 return card;
}

describe('«اللي وصلك من موقعك»',()=>{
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
  // WhatsApp: a ready reply first, in the customer's language, then the chat.
  fireEvent.click(within(o).getByRole('button',{name:'كلّم العميل على واتساب'}));
  const sheet=await screen.findByRole('dialog',{name:'ابعت للعميل على واتساب'});
  expect(within(sheet).getByRole('radio',{name:'وصلنا الطلب'}).getAttribute('aria-checked')).toBe('true');
  let wa=within(sheet).getByRole('link',{name:'افتح واتساب'}) as HTMLAnchorElement;
  expect(wa.target).toBe('_blank');
  expect(decodeURIComponent(wa.href)).toBe('https://wa.me/201012345678?text=أهلاً منى علي، معاك وريا. طلبك وصلنا، ورقمه ORD-202612-4919.');
  // Only what is true of the order now: it isn't confirmed or on its way.
  expect(within(sheet).getAllByRole('radio').map(r=>r.textContent)).toEqual(['وصلنا الطلب','تواصل عادي']);
  fireEvent.click(within(sheet).getByRole('radio',{name:'تواصل عادي'}));
  fireEvent.click(within(sheet).getByRole('button',{name:'English'}));
  wa=within(sheet).getByRole('link',{name:'افتح واتساب'}) as HTMLAnchorElement;
  expect(decodeURIComponent(wa.href)).toBe('https://wa.me/201012345678?text=Hello منى علي, this is Wirya. About your order ORD-202612-4919 from our website.');
  // Opening the chat tells the server which message went out, so it no longer waits.
  fireEvent.click(wa);
  await waitFor(()=>expect(screen.queryByRole('dialog')).toBeNull());
  expect(calls.find(c=>c.path==='/customer-messages/opened')?.body).toEqual({record:'website_order',record_id:'o1',message:'order.about',lang:'en'});
  expect((within(o).getByRole('link',{name:'افتح في ميزان'}) as HTMLAnchorElement).getAttribute('href')).toBe('/website/orders');
  expect((within(rows[2]).getByRole('link',{name:'افتح في ميزان'}) as HTMLAnchorElement).getAttribute('href')).toBe('/helpdesk');

  // The counts at the top follow the list: what is new, then what still waits on the owner.
  const sum=()=>document.querySelector('.td-sum')!.textContent;
  expect(sum()).toContain('طلب جديد · طلب خدمة جديد · عميل سأل على جهازه');
  expect(sum()).toContain('طلب مستني تأكيدك · طلب خدمة مستني مكالمتك · رسالة لسه ما اتقرتش');
  const chip=(name:RegExp)=>screen.getByRole('button',{name});
  expect(chip(/^الطلبات/).textContent).toBe('الطلبات1');
  fireEvent.click(within(o).getByRole('button',{name:'أكّد الطلب'}));
  await waitFor(()=>expect(within(o).getByText('مؤكد')).toBeTruthy());
  expect(calls.filter(c=>c.method==='POST'&&c.path==='/site/orders/o1/status').map(c=>c.body)).toEqual([{status:'confirmed'}]);
  expect(screen.getByText('اتأكد الطلب')).toBeTruthy();
  expect(sum()).not.toContain('طلب جديد ·');
  expect(sum()).not.toContain('طلب مستني تأكيدك');
  expect(chip(/^الطلبات/).textContent).toBe('الطلبات');
  expect(within(o).queryByText('جديد')).toBeNull();
  fireEvent.click(within(o).getByRole('button',{name:'ابدأ التحضير'}));
  await waitFor(()=>expect(within(o).getByRole('button',{name:'خرج للتوصيل'})).toBeTruthy());
  // The step brought the messages that fit it, and the customer has since asked for none.
  fireEvent.click(within(o).getByRole('button',{name:'كلّم العميل على واتساب'}));
  const after=await screen.findByRole('dialog',{name:'ابعت للعميل على واتساب'});
  expect(within(after).getByRole('radio',{name:'اتأكد الطلب'}).getAttribute('aria-checked')).toBe('true');
  expect(within(after).getByText('مش عايز رسايل على واتساب.')).toBeTruthy();
  fireEvent.click(within(after).getByRole('button',{name:'اقفل'}));

  fireEvent.click(within(rows[2]).getByRole('button',{name:'اتكلمت معاه'}));
  await waitFor(()=>expect(within(rows[2]).getByText('اتكلمنا معاه')).toBeTruthy());
  expect(calls.find(c=>c.method==='PATCH')?.body).toEqual({status:'contacted'});
  fireEvent.click(within(rows[1]).getByRole('button',{name:'علّمها اتقرت'}));
  await waitFor(()=>expect(within(rows[1]).getByText('اتقرت')).toBeTruthy());
  expect(sum()).toContain('عميل سأل على جهازه');
  expect(sum()).not.toContain('مستني');
  // A tracking check has no step; WhatsApp and the ERP are still there.
  expect(rows[0].querySelector('.td-step')).toBeNull();
  expect(within(rows[0]).getByRole('button',{name:'كلّم العميل على واتساب'})).toBeTruthy();

  // Filters by kind.
  fireEvent.click(screen.getByRole('button',{name:/^الطلبات/}));
  expect(within(screen.getByRole('list',{name:'اللي وصلك من الموقع'})).getAllByRole('listitem').map(r=>r.getAttribute('data-kind'))).toEqual(['order']);
  fireEvent.click(screen.getByRole('button',{name:'ارجع لموقعك'}));
  await screen.findByRole('region',{name:'اللي وصلك من موقعك'});
 });

 async function openOrder(){
  const card=await openToday();
  fireEvent.click(within(card).getByRole('button',{name:'افتح الطلبات والرسايل'}));
  const list=await screen.findByRole('list',{name:'اللي وصلك من الموقع'});
  return within(list).getAllByRole('listitem')[3];
 }
 const NEEDS={status:409,json:{detail:'حدد المخزن اللي بضاعة طلبات الموقع بتطلع منه الأول'}};
 const noWarehouse={warehouse:null,warehouses:[],any_warehouse:false,can_create:true,suggested_name:'المحل'};

 it('says what the server refused, in plain words',async()=>{
  routes['POST /site/orders/o1/status']=()=>({status:400,json:{detail:'الرصيد غير كافٍ من «ماوس» في هذا المخزن: المتاح 0 والمطلوب 1'}});
  const o=await openOrder();
  fireEvent.click(within(o).getByRole('button',{name:'أكّد الطلب'}));
  expect((await within(o).findByRole('alert')).textContent).toBe('المخزون مش مكفّي المنتج ده في المخزن. زوّد المخزون في ميزان، أو الغِ الطلب.');
  expect(within(o).getByText('مستني تأكيدك')).toBeTruthy();
 });

 it('tells the owner in one line when taking the order on left a product below zero (sf2 trial)',async()=>{
  routes['POST /site/orders/o1/status']=b=>({json:{ok:true,status:(b as {status:string}).status,payment_status:'unpaid',below_zero:[{product_id:'p1',name:'ماوس لوجيتك B100',qty:-1}]}});
  const o=await openOrder();
  fireEvent.click(within(o).getByRole('button',{name:'أكّد الطلب'}));
  await waitFor(()=>expect(within(o).getByText('مؤكد')).toBeTruthy());
  expect(within(o).getByText('المخزون بقى بالسالب: ماوس لوجيتك B100 (\u22121). صحّح الكمية في المخزن.')).toBeTruthy();
 });

 it('says a refused session plainly instead of reverting silently (round 6: 403 CSRF)',async()=>{
  routes['POST /site/orders/o1/status']=()=>({status:403,json:{detail:'CSRF token missing or invalid'}});
  const o=await openOrder();
  fireEvent.click(within(o).getByRole('button',{name:'أكّد الطلب'}));
  expect((await within(o).findByRole('alert')).textContent).toBe('الجلسة مش متأكدة إنها إنت. حدّث الصفحة وجرّب تاني.');
 });

 it('on a shop with no warehouse, one tap makes «المحل», makes it the account’s, and confirms',async()=>{
  let made=false;
  routes['POST /site/orders/o1/status']=b=>made?({json:{ok:true,status:(b as {status:string}).status,payment_status:'unpaid'}}):NEEDS;
  routes['GET /site/orders/stock-warehouse']=()=>({json:noWarehouse});
  routes['POST /site/orders/stock-warehouse']=()=>{made=true;return {json:{...noWarehouse,warehouse:{id:'w1',name:'المحل'},warehouses:[{id:'w1',name:'المحل'}],any_warehouse:true,can_create:false}}};
  const o=await openOrder();
  fireEvent.click(within(o).getByRole('button',{name:'أكّد الطلب'}));
  expect(await within(o).findByText('لسه مفيش مخزن في حسابك. بضاعة الطلب لازم تطلع من مخزن عشان المخزون يفضل مظبوط.')).toBeTruthy();
  expect(within(o).queryByRole('alert')).toBeNull();
  fireEvent.click(within(o).getByRole('button',{name:'اعمل مخزن «المحل» واستخدمه'}));
  await waitFor(()=>expect(within(o).getByText('مؤكد')).toBeTruthy());
  expect(calls.find(c=>c.method==='POST'&&c.path==='/site/orders/stock-warehouse')?.body).toEqual({create:true,name:'المحل'});
  expect(calls.filter(c=>c.method==='POST'&&c.path==='/site/orders/o1/status').map(c=>c.body)).toEqual([{status:'confirmed'},{status:'confirmed'}]);
  expect(screen.getByText('اتأكد الطلب')).toBeTruthy();
  expect(within(o).queryByText('اعمل مخزن «المحل» واستخدمه')).toBeNull();
 });

 it('with warehouses and no default, picks one inline',async()=>{
  let set=false;
  routes['POST /site/orders/o1/status']=b=>set?({json:{ok:true,status:(b as {status:string}).status,payment_status:'unpaid'}}):NEEDS;
  routes['GET /site/orders/stock-warehouse']=()=>({json:{...noWarehouse,any_warehouse:true,can_create:false,warehouses:[{id:'a',name:'فرع أ'},{id:'b',name:'فرع ب'}]}});
  routes['POST /site/orders/stock-warehouse']=()=>{set=true;return {json:noWarehouse}};
  const o=await openOrder();
  fireEvent.click(within(o).getByRole('button',{name:'أكّد الطلب'}));
  fireEvent.change(await within(o).findByRole('combobox',{name:'المخزن'}),{target:{value:'b'}});
  fireEvent.click(within(o).getByRole('button',{name:'استخدمه وكمّل'}));
  await waitFor(()=>expect(within(o).getByText('مؤكد')).toBeTruthy());
  expect(calls.find(c=>c.method==='POST'&&c.path==='/site/orders/stock-warehouse')?.body).toEqual({warehouse_id:'b'});
 });

 it('without the Settings permission says who to ask',async()=>{
  routes['POST /site/orders/o1/status']=()=>NEEDS;
  routes['GET /site/orders/stock-warehouse']=()=>({json:{...noWarehouse,can_create:false}});
  const o=await openOrder();
  fireEvent.click(within(o).getByRole('button',{name:'أكّد الطلب'}));
  expect(await within(o).findByText('لسه مفيش مخزن، وإضافة مخزن محتاجة صلاحية الإعدادات. اطلب من صاحب المحل يعمل مخزن أو يحدد لك واحد.')).toBeTruthy();
  expect(within(o).queryByRole('button',{name:/اعمل مخزن/})).toBeNull();
 });

 it('cancels an order after asking',async()=>{
  const o=await openOrder();
  fireEvent.click(within(o).getByRole('button',{name:'الغِ الطلب'}));
  expect(within(o).getByText('تلغي الطلب ده؟ لو البضاعة كانت طلعت من المخزن هترجع له.')).toBeTruthy();
  fireEvent.click(within(o).getByRole('button',{name:'لأ'}));
  expect(calls.some(c=>c.path==='/site/orders/o1/status')).toBe(false);
  fireEvent.click(within(o).getByRole('button',{name:'الغِ الطلب'}));
  fireEvent.click(within(o).getByRole('button',{name:'أيوه، الغيه'}));
  await waitFor(()=>expect(within(o).getByText('ملغي')).toBeTruthy());
  expect(calls.filter(c=>c.path==='/site/orders/o1/status').map(c=>c.body)).toEqual([{status:'cancelled'}]);
  expect(screen.getByText('اتلغى الطلب')).toBeTruthy();
  expect(within(o).queryByRole('button',{name:'الغِ الطلب'})).toBeNull();
  expect(within(o).queryByRole('button',{name:'أكّد الطلب'})).toBeNull();
 });

 // Wirya trial of #488 (sf5): the reason goes with the move, into the order's stage history.
 it('cancels with the reason the owner gives, and the card shows it',async()=>{
  const o=await openOrder();
  fireEvent.click(within(o).getByRole('button',{name:'الغِ الطلب'}));
  const ask=within(o).getByRole('group',{name:'الغِ الطلب'});
  fireEvent.change(within(ask).getByLabelText('سبب الإلغاء (اختياري)'),{target:{value:' العميل لغى بالتليفون '}});
  fireEvent.click(within(ask).getByRole('button',{name:'أيوه، الغيه'}));
  await waitFor(()=>expect(within(o).getByText('ملغي')).toBeTruthy());
  expect(calls.filter(c=>c.path==='/site/orders/o1/status').map(c=>c.body)).toEqual([{status:'cancelled',internal_note:'العميل لغى بالتليفون'}]);
  expect(within(o).getByText('سبب الإلغاء: العميل لغى بالتليفون')).toBeTruthy();
 });

 // sf5: the customer's checkout note was saved but neither the ERP nor the Studio showed it.
 it('shows the customer\'s checkout note and the last move\'s note on the order card',async()=>{
  const noted={...order,note:'اتصل قبل ما توصل، الجرس بايظ',status:'confirmed',next:'preparing',stage_note:'اتأكد بالتليفون'};
  routes['GET /site/simple/today']=(_b,q)=>({json:q.includes('items=false')?{...full,items:null}:{...full,items:[tracking,message,request,noted]}});
  const o=await openOrder();
  expect(within(o).getByText('ملاحظة العميل: اتصل قبل ما توصل، الجرس بايظ')).toBeTruthy();
  expect(within(o).getByText('ملاحظة الفريق: اتأكد بالتليفون')).toBeTruthy();
 });

 it('makes the first warehouse «Shop» in English',async()=>{
  setUILang('en');rememberSimpleLang('en');
  let made=false;
  routes['POST /site/orders/o1/status']=b=>made?({json:{ok:true,status:(b as {status:string}).status,payment_status:'unpaid'}}):NEEDS;
  routes['GET /site/orders/stock-warehouse']=()=>({json:noWarehouse});
  routes['POST /site/orders/stock-warehouse']=()=>{made=true;return {json:noWarehouse}};
  render(h(SimpleStudio,{apiBase:'/api',initialState:live}));
  fireEvent.click(within(await screen.findByRole('region',{name:'What came in from your site'})).getByRole('button',{name:'Open orders and messages'}));
  const o=within(await screen.findByRole('list',{name:'What came in from your site'})).getAllByRole('listitem')[3];
  fireEvent.click(within(o).getByRole('button',{name:'Confirm the order'}));
  fireEvent.click(await within(o).findByRole('button',{name:'Make a “Shop” warehouse and use it'}));
  await waitFor(()=>expect(within(o).getByText('Confirmed')).toBeTruthy());
  expect(calls.find(c=>c.method==='POST'&&c.path==='/site/orders/stock-warehouse')?.body).toEqual({create:true,name:'Shop'});
 });

 it('writes the delivery line left to right in English under Arabic product names (sf5)',async()=>{
  // The card's lines take their direction from the products («رامة 8 جيجا»): an English delivery
  // line inside that right-to-left paragraph read «Delivery to “50 :”داخل السويس EGP».
  setUILang('en');rememberSimpleLang('en');
  const zoned:Today={...full,items:[{...order,delivery:'delivery',zone:'داخل السويس',zone_en:null,fee:'50.00'}]};
  routes['GET /site/simple/today']=(_b,q)=>({json:q.includes('items=false')?{...zoned,items:null}:zoned});
  render(h(SimpleStudio,{apiBase:'/api',initialState:live}));
  fireEvent.click(within(await screen.findByRole('region',{name:'What came in from your site'})).getByRole('button',{name:'Open orders and messages'}));
  const o=within(await screen.findByRole('list',{name:'What came in from your site'})).getAllByRole('listitem')[0];
  const line=within(o).getByText('Delivery to “\u2068داخل السويس\u2069”: 50 EGP');
  expect(line.getAttribute('dir')).toBe('ltr');
  // The total from the API's exact text, in the interface's language (sf5 follow-up 2).
  expect(within(o).getByText('1,855 EGP')).toBeTruthy();
 });

 it('hides what the account may not see and says who to ask, in English too',async()=>{
  setUILang('en');rememberSimpleLang('en');
  const limited:Today={...full,since:null,sections:{orders:{allowed:false},requests:{allowed:true,can_act:false,new:1,waiting:1},messages:{allowed:false},tracking:{allowed:false}},
   items:[{...request,next:null,name:'Karim',service:'Laptop repair',note:'Screen is broken',lang:'en'}]};
  routes['GET /site/simple/today']=(_b,q)=>({json:q.includes('items=false')?{...limited,items:null}:limited});
  render(h(SimpleStudio,{apiBase:'/api',initialState:live}));
  const card=await screen.findByRole('region',{name:'What came in from your site'});
  expect(within(card).getByText('in the last 7 days')).toBeTruthy();
  expect(within(card).getByText('one new service request')).toBeTruthy();
  fireEvent.click(within(card).getByRole('button',{name:'Open orders and messages'}));
  const list=await screen.findByRole('list',{name:'What came in from your site'});
  const rows=within(list).getAllByRole('listitem');
  expect(rows.map(r=>r.getAttribute('data-kind'))).toEqual(['request']);
  expect(within(rows[0]).getByText('Waiting for your call')).toBeTruthy();
  expect(within(rows[0]).queryByRole('button',{name:'I contacted them'})).toBeNull();
  // The customer wrote in English: the reply is English, whatever the site's first language.
  fireEvent.click(within(rows[0]).getByRole('button',{name:'WhatsApp the customer'}));
  const sheet=await screen.findByRole('dialog',{name:'Send the customer a WhatsApp message'});
  expect(within(sheet).getByText('The customer wrote in English')).toBeTruthy();
  expect(within(sheet).getByRole('radio',{name:'We got it'}).getAttribute('aria-checked')).toBe('true');
  expect(decodeURIComponent((within(sheet).getByRole('link',{name:'Open WhatsApp'}) as HTMLAnchorElement).href))
   .toBe('https://wa.me/201112223333?text=Hello Karim, this is Wirya. We received your request ENQ-0A1B2C3D4E (Laptop repair) from our website. We will look at it and get back to you.');
  expect(screen.getByText('The last 7 days, and what still waits on you',{selector:'.sm-ttl small'})).toBeTruthy();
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

 it('offers the contact form’s phone field, and «انشر» once it is in the draft',async()=>{
  const withSuggestion:Today={...full,suggestions:[{id:'contact_phone',count:1,pages:1,draft:false,page:{ar:'تواصل معنا'}}]};
  routes['GET /site/simple/today']=(_b,q)=>({json:q.includes('items=false')?{...withSuggestion,items:null}:withSuggestion});
  routes['POST /site/simple/contact-phone']=()=>({json:published});
  const card=await openToday();
  fireEvent.click(within(card).getByRole('button',{name:'افتح الطلبات والرسايل'}));
  expect(await screen.findByText('فورم التواصل مفيهوش خانة موبايل: ضيفها؟')).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'ضيف خانة الموبايل'}));
  expect(await screen.findByText('خانة الموبايل اتضافت لفورم التواصل في المسودة')).toBeTruthy();
  expect(calls.filter(c=>c.path==='/site/simple/contact-phone').map(c=>c.body)).toEqual([{}]);
  fireEvent.click(screen.getByRole('button',{name:'انشر'}));
  expect(await screen.findByText('قبل ما تنشر')).toBeTruthy();
 });

 it('names the form in the publish checklist and adds the field with the list’s token',async()=>{
  const item={id:'contact_phone',level:'can_wait',ok:false,count:1,draft:false,fix:{kind:'action',action:'contact_phone'}} as CheckItem;
  routes['GET /site/simple/publish']=()=>({json:{...published,checklist:[item]}});
  routes['POST /site/simple/contact-phone']=()=>({json:{...published,checklist:[{...item,ok:true,draft:true,fix:null}],pending:[{id:'c',slug:'contact',role:'contact',titles:{ar:'تواصل معنا'},reason:'changed',private:false}]}});
  render(h(SimpleStudio,{apiBase:'/api',initialState:live}));
  fireEvent.click(await screen.findByRole('button',{name:'انشر'}));
  expect(await screen.findByText('فورم التواصل مفيهوش خانة موبايل: ضيفها؟')).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'ضيف خانة الموبايل'}));
  expect(await screen.findByText('فورم التواصل هيطلب رقم الموبايل')).toBeTruthy();
  expect(screen.getByText('ضفنا خانة الموبايل لفورم التواصل في المسودة. بتظهر للعملاء لما تنشر.')).toBeTruthy();
  expect(calls.filter(c=>c.path==='/site/simple/contact-phone').map(c=>c.body)).toEqual([{state_token:'c'.repeat(64)}]);
 });
});
