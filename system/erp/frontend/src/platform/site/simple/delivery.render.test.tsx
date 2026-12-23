// @vitest-environment jsdom
// «التوصيل» (ADR-020 P2-D4) in the Simple Studio and the shared model: the zones and pickup the
// checkout offers, in plain words, and the order's zone and fee in «اللي وصلك».
import {afterEach,describe,expect,it,vi} from 'vitest';
import {createElement as h} from 'react';
import {cleanup,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {setUILang} from '../studio/uiStrings';
import {DeliverySummary} from './Delivery';
import {createDeliveryClient,feeText,summaryText,zoneBody,zoneProblem,type DeliveryView} from './deliveryModel';
import {deliveryText} from './todayModel';

const SUEZ={id:'z1',name:'السويس',name_en:'Suez',fee:'50.00',free_above:'1000.00',active:true,position:1};
const json=(status:number,data:unknown)=>new Response(JSON.stringify(data),{status,headers:{'Content-Type':'application/json'}});
afterEach(()=>{cleanup();vi.unstubAllGlobals();setUILang('en')});

describe('the delivery model',()=>{
 it('checks a zone the way the server does and sends it as the API wants',()=>{
  setUILang('ar');
  expect(zoneProblem({name:'',name_en:'',fee:'50',free_above:'',active:true})).toBe('اكتب اسم المنطقة.');
  expect(zoneProblem({name:'x',name_en:'',fee:'1.234',free_above:'',active:true})).toMatch(/قرشين/);
  expect(zoneProblem({name:'x',name_en:'',fee:'',free_above:'0',active:true})).toMatch(/مجاني من/);
  expect(zoneProblem({name:'x',name_en:'',fee:'',free_above:'',active:true})).toBeNull();
  expect(zoneBody({name:' السويس ',name_en:'',fee:'',free_above:'',active:true})).toEqual({name:'السويس',name_en:null,fee:'0',free_above:null,active:true});
 });
 it('says what the checkout offers',()=>{
  setUILang('ar');
  expect(feeText(SUEZ)).toBe('50 ج.م · مجاني من 1000 ج.م');
  expect(feeText({fee:'0.00',free_above:null})).toBe('التوصيل مجاني');
  const none:DeliveryView={zones:[],pickup:{enabled:false,address:null,address_en:null}};
  expect(summaryText(none)).toMatch(/من غير مصاريف توصيل/);
  expect(summaryText({zones:[SUEZ],pickup:{enabled:true,address:'x',address_en:null}})).toBe('التوصيل لـ «السويس» · الاستلام من المحل');
 });
 it('names the zone and its fee on an order in «اللي وصلك»',()=>{
  setUILang('ar');
  const base={kind:'order' as const,id:'o',ref:'ORD',at:null,new:true,status:'pending',next:null,waiting:true,amount:250,payment:'cod',paid:false,name:'',phone:'',wa:null,address:null,note:null,lines:[]};
  expect(deliveryText({...base,zone:'السويس',fee:50},'ar')).toBe('التوصيل لـ «السويس»: 50 ج.م');
  expect(deliveryText({...base,delivery:'pickup'},'ar')).toBe('استلام من المحل');
  expect(deliveryText(base,'ar')).toBe('');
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
  expect(within(card).getByText(/من غير مصاريف توصيل/)).toBeTruthy();
  fireEvent.click(within(card).getByRole('button',{name:'ظبّط التوصيل'}));
  const sheet=await screen.findByRole('dialog',{name:'التوصيل'});
  fireEvent.change(within(sheet).getByLabelText('اسم المنطقة'),{target:{value:'السويس'}});
  fireEvent.change(within(sheet).getByLabelText('مصاريف التوصيل (ج.م)'),{target:{value:'50'}});
  fireEvent.click(within(sheet).getByRole('button',{name:'احفظ المنطقة'}));
  await waitFor(()=>expect(calls.find(c=>c.method==='POST')?.body).toEqual({name:'السويس',name_en:null,fee:'50',free_above:null,active:true}));
  await within(sheet).findByText('السويس');
  fireEvent.click(within(sheet).getByRole('switch',{name:/العميل يقدر يستلم من المحل/}));
  fireEvent.change(within(sheet).getByLabelText('عنوان المحل'),{target:{value:'شارع الجيش'}});
  fireEvent.click(within(sheet).getByRole('button',{name:'احفظ الاستلام'}));
  await waitFor(()=>expect(calls.find(c=>c.path==='/site/delivery/pickup')?.body).toEqual({enabled:true,address:'شارع الجيش',address_en:null}));
  fireEvent.click(within(sheet).getByRole('button',{name:'خلاص'}));
  expect(await within(card).findByText('التوصيل لـ «السويس» · الاستلام من المحل')).toBeTruthy();
 });
});
