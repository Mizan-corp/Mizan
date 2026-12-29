// @vitest-environment jsdom
// «التوصيل» (ADR-020 P2-D4) in the Simple Studio and the shared model: the zones and pickup the
// checkout offers, in plain words, and the order's zone and fee in «اللي وصلك».
import {afterEach,describe,expect,it,vi} from 'vitest';
import {createElement as h} from 'react';
import {cleanup,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {setUILang} from '../studio/uiStrings';
import {DeliverySummary} from './Delivery';
import {createDeliveryClient,daysText,feeText,summaryText,zoneBody,zoneProblem,type DeliveryView} from './deliveryModel';
import {deliveryText} from './todayModel';
import {orderMessages} from './todayFixture';

const SUEZ={id:'z1',name:'السويس',name_en:'Suez',fee:'50.00',free_above:'1000.00',active:true,position:1};
const json=(status:number,data:unknown)=>new Response(JSON.stringify(data),{status,headers:{'Content-Type':'application/json'}});
afterEach(()=>{cleanup();vi.unstubAllGlobals();setUILang('en')});

describe('the delivery model',()=>{
 it('checks a zone the way the server does and sends it as the API wants',()=>{
  setUILang('ar');
  expect(zoneProblem({name:'',name_en:'',fee:'50',free_above:'',active:true})).toBe('اكتب اسم المنطقة.');
  expect(zoneProblem({name:'x',name_en:'',fee:'1.234',free_above:'',active:true})).toMatch(/قرشين/);
  expect(zoneProblem({name:'x',name_en:'',fee:'0',free_above:'0',active:true})).toMatch(/مجاني من/);
  expect(zoneProblem({name:'x',name_en:'',fee:'0',free_above:'',active:true})).toBeNull();
  expect(zoneBody({name:'x',name_en:'',fee:'33,5',free_above:'١٬٠٠٠',active:true,days_min:'٢',days_max:''})).toMatchObject({fee:'33.5',free_above:'1000',days_min:2});
  // Left empty it was saved as free, which the shop never said.
  expect(zoneProblem({name:'x',name_en:'',fee:' ',free_above:'',active:true})).toBe('اكتب مصاريف التوصيل، أو 0 لو التوصيل مجاني.');
  expect(zoneBody({name:' السويس ',name_en:'',fee:'0',free_above:'',active:true})).toEqual({name:'السويس',name_en:null,fee:'0',free_above:null,active:true,days_min:null,days_max:null});
  // Delivery time per zone (sf2 trial): days, 0 for the same day, one alone is both.
  expect(zoneBody({name:'x',name_en:'',fee:'0',free_above:'',active:true,days_min:'1',days_max:'2'})).toMatchObject({days_min:1,days_max:2});
  expect(zoneBody({name:'x',name_en:'',fee:'0',free_above:'',active:true,days_min:'',days_max:'3'})).toMatchObject({days_min:3,days_max:3});
  expect(zoneProblem({name:'x',name_en:'',fee:'0',free_above:'',active:true,days_min:'3',days_max:'1'})).toMatch(/أقل مدة/);
  expect(zoneProblem({name:'x',name_en:'',fee:'0',free_above:'',active:true,days_min:'x',days_max:''})).toMatch(/عدد أيام/);
  expect(daysText(1,2,'ar')).toBe('يصلك خلال 1\u20132 أيام');
  expect(daysText(3,5,'ar')).toBe('يصلك خلال 3\u20135 أيام');
  expect(daysText(2,2,'ar')).toBe('يصلك خلال يومين');
  expect(daysText(0,0,'en')).toBe('Arrives the same day');
  expect(daysText(1,2,'en')).toBe('Arrives in 1\u20132 days');
  expect(daysText(null,null,'ar')).toBe('');
 });
 it('says what the checkout offers',()=>{
  setUILang('ar');
  expect(feeText(SUEZ)).toBe('50 ج.م · مجاني من 1000 ج.م');
  expect(feeText({fee:'0.00',free_above:null})).toBe('التوصيل مجاني');
  const none:DeliveryView={zones:[],pickup:{enabled:false,address:null,address_en:null}};
  expect(summaryText(none)).toMatch(/هتتفقوا معاه على التوصيل/);
  expect(summaryText({zones:[SUEZ],pickup:{enabled:true,address:'x',address_en:null}})).toBe('التوصيل لـ «السويس» · الاستلام من المحل');
 });
 it('names the zone and its fee on an order in «اللي وصلك»',()=>{
  setUILang('ar');
  const base={kind:'order' as const,id:'o',ref:'ORD',at:null,new:true,status:'pending',next:null,waiting:true,amount:'250.00',payment:'cod',paid:false,name:'',phone:'',wa:null,address:null,note:null,lines:[],messages:orderMessages};
  expect(deliveryText({...base,zone:'السويس',fee:'50.00'},'ar')).toBe('التوصيل لـ «\u2068السويس\u2069»: 50 ج.م');
  expect(deliveryText({...base,delivery:'pickup'},'ar')).toBe('استلام من المحل');
  expect(deliveryText({...base,zone:'السويس',fee:'12.50'},'ar')).toBe('التوصيل لـ «\u2068السويس\u2069»: 12.50 ج.م');
  expect(deliveryText({...base,zone:'السويس',fee:'0.00'},'ar')).toBe('التوصيل لـ «\u2068السويس\u2069»: التوصيل مجاني');
  expect(deliveryText(base,'ar')).toBe('التوصيل: اتفق عليه مع العميل');
  // The English name on an English screen (sf2 trial).
  expect(deliveryText({...base,zone:'داخل السويس',zone_en:'Inside Suez',fee:'50.00'},'en')).toContain('Inside Suez');
 });
 it('keeps a zone with no English name from reordering the English line around it (sf5)',()=>{
  // «Delivery to “50 :”داخل السويس EGP»: the Arabic name took the fee into its own run. Isolated,
  // the name reads right to left inside a line that stays left to right.
  setUILang('en');
  const base={kind:'order' as const,id:'o',ref:'ORD',at:null,new:true,status:'pending',next:null,waiting:true,amount:'250.00',payment:'cod',paid:false,name:'',phone:'',wa:null,address:null,note:null,lines:[],messages:orderMessages};
  expect(deliveryText({...base,zone:'داخل السويس',zone_en:null,fee:'50.00'},'en')).toBe('Delivery to “\u2068داخل السويس\u2069”: 50 EGP');
 });
});

describe('«التوصيل» on the ready screen',()=>{
 it('adds a zone and turns pickup on, each a save of its own',async()=>{
  setUILang('ar');
  let view:DeliveryView={zones:[],pickup:{enabled:false,address:null,address_en:null}};
  const calls:{method:string;path:string;body:unknown}[]=[];
  vi.stubGlobal('fetch',vi.fn(async(input:string,init?:RequestInit)=>{
   const path=String(input).replace(/^\/api/,''),method=init?.method??'GET',body=init?.body?JSON.parse(String(init.body)):undefined;
   calls.push({method,path,body});
   if(method==='POST'&&path==='/site/delivery/zones'){view={...view,zones:[{...SUEZ,fee:'50.00',free_above:null}]};}
   if(method==='PUT'&&path==='/site/delivery/pickup'){view={...view,pickup:body}}
   return json(200,view);
  }));
  render(h(DeliverySummary,{client:createDeliveryClient({baseUrl:'/api'})}));
  const card=await screen.findByRole('region',{name:'التوصيل'});
  expect(within(card).getByText(/هتتفقوا معاه على التوصيل/)).toBeTruthy();
  fireEvent.click(within(card).getByRole('button',{name:'ظبّط التوصيل'}));
  const sheet=await screen.findByRole('dialog',{name:'التوصيل'});
  fireEvent.change(within(sheet).getByLabelText('اسم المنطقة'),{target:{value:'السويس'}});
  fireEvent.change(within(sheet).getByLabelText('مصاريف التوصيل (ج.م)'),{target:{value:'50'}});
  fireEvent.click(within(sheet).getByRole('button',{name:'احفظ المنطقة'}));
  await waitFor(()=>expect(calls.find(c=>c.method==='POST')?.body).toEqual({name:'السويس',name_en:null,fee:'50',free_above:null,active:true,days_min:null,days_max:null}));
  await within(sheet).findByText('السويس');
  fireEvent.click(within(sheet).getByRole('switch',{name:/العميل يقدر يستلم من المحل/}));
  fireEvent.change(within(sheet).getByLabelText('عنوان المحل'),{target:{value:'شارع الجيش'}});
  fireEvent.change(within(sheet).getByLabelText('العنوان بالإنجليزي (اختياري)'),{target:{value:'El Geish St'}});
  fireEvent.click(within(sheet).getByRole('button',{name:'احفظ الاستلام'}));
  await waitFor(()=>expect(calls.find(c=>c.path==='/site/delivery/pickup')?.body).toEqual({enabled:true,address:'شارع الجيش',address_en:'El Geish St',show_ready:true}));
  fireEvent.click(within(sheet).getByRole('button',{name:'خلاص'}));
  expect(await within(card).findByText('التوصيل لـ «السويس» · الاستلام من المحل')).toBeTruthy();
 });
 it('turns the pickup readiness time off and keeps the days with no delivery (sf6 trial)',async()=>{
  setUILang('ar');
  let view:DeliveryView={zones:[{...SUEZ,days_min:1,days_max:2}],pickup:{enabled:true,address:'شارع الجيش',address_en:null,show_ready:true},closed_days:[]};
  const calls:{method:string;path:string;body:unknown}[]=[];
  vi.stubGlobal('fetch',vi.fn(async(input:string,init?:RequestInit)=>{
   const path=String(input).replace(/^\/api/,''),method=init?.method??'GET',body=init?.body?JSON.parse(String(init.body)):undefined;
   calls.push({method,path,body});
   if(method==='PUT'&&path==='/site/delivery/pickup'){view={...view,pickup:body}}
   if(method==='PUT'&&path==='/site/delivery/calendar'){view={...view,closed_days:(body as {closed_days:DeliveryView['closed_days']}).closed_days}}
   return json(200,view);
  }));
  render(h(DeliverySummary,{client:createDeliveryClient({baseUrl:'/api'})}));
  const card=await screen.findByRole('region',{name:'التوصيل'});
  fireEvent.click(within(card).getByRole('button',{name:'غيّر التوصيل'}));
  const sheet=await screen.findByRole('dialog',{name:'التوصيل'});
  const ready=within(sheet).getByRole('switch',{name:/اعرض مدة التجهيز للاستلام/}) as HTMLInputElement;
  expect(ready.checked).toBe(true);
  expect(within(sheet).getByText(/جاهز للاستلام خلال 1–3 أيام/)).toBeTruthy();
  fireEvent.click(ready);
  expect(within(sheet).getByText(/هنبلغك لما طلبك يجهز/)).toBeTruthy();
  fireEvent.click(within(sheet).getByRole('button',{name:'احفظ الاستلام'}));
  await waitFor(()=>expect(calls.find(c=>c.path==='/site/delivery/pickup')?.body).toEqual({enabled:true,address:'شارع الجيش',address_en:null,show_ready:false}));
  // Friday off: the delivery dates skip it. Saved in the week's order, Saturday first on screen.
  const days=within(sheet).getByRole('group',{name:'أيام من غير توصيل'});
  expect(within(days).getAllByRole('button').map(b=>b.textContent)).toEqual(['السبت','الأحد','الاتنين','التلات','الأربع','الخميس','الجمعة']);
  fireEvent.click(within(days).getByRole('button',{name:'الجمعة'}));
  fireEvent.click(within(days).getByRole('button',{name:'السبت'}));
  expect(within(days).getByRole('button',{name:'الجمعة'}).getAttribute('aria-pressed')).toBe('true');
  fireEvent.click(within(sheet).getByRole('button',{name:'احفظ الأيام'}));
  await waitFor(()=>expect(calls.find(c=>c.path==='/site/delivery/calendar')?.body).toEqual({closed_days:['sat','fri']}));
  await waitFor(()=>expect(within(sheet).queryByRole('button',{name:'احفظ الأيام'})).toBeNull());
 });
});
