// @vitest-environment jsdom
// «يظهر في جوجل»: the owner's switch for search engines, off by default. It is a row with a
// switch in the publish list (never a warning) and a switch in «المحل»; on a live site both
// wait for «انشر» like the menu (backend: tests/test_simple_google.py).
import {describe,it,expect,beforeEach,afterEach,vi} from 'vitest';
import {createElement as h} from 'react';
import {render,fireEvent,cleanup,waitFor,screen,within} from '@testing-library/react';
import SimpleStudio from './SimpleStudio';
import {setUILang} from '../studio/uiStrings';
import {chromeProblems} from '../studio/sharedChrome';
import {mergeSiteSettings} from '../studio/sitePages';
import type {SimpleState} from './simpleApi';
import type {MenuView} from './menuModel';
import {headline,itemView,type CheckItem,type PublishState} from './publishModel';
import {VIEW} from './menuFixture';

const built:SimpleState={enabled:true,built:true,kit_version:1,state_token:'a'.repeat(64),live:true,
 answers:{name:{ar:'ريم',en:'Reem'},whatsapp:'01067790350',languages:['ar','en'],activity:'retail',sells:{products:true,services:false,track:true,accounts:false}},
 prefill:{name:'ريم',phone:'01067790350',has_inventory:true,has_helpdesk:false,product_count:6,category_count:2},
 pages:[{id:'1',slug:'home',role:'home',kit_state:'untouched',status:'published',is_home:true,has_draft:false}]};
const google=(on:boolean,draft=false):CheckItem=>({id:'google',level:'can_wait',ok:true,count:null,on,draft,fix:{kind:'action',action:'google'}});
const state=(item:CheckItem,pending=false):PublishState=>({live:true,public_url:'https://reem-c.shop.test/site/reem/',published:true,pending:[],
 chrome:{pending,conflict:false},skipped:[],home:null,checklist:[item],blocking:[],audience_version:'mizan.site-audience.connected-data.v1',
 state_token:(pending?'d':'c').repeat(64)});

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
  'GET /site/simple/publish':()=>({json:state(google(false))}),
  'GET /site/simple/menu':()=>({json:view}),
  'PUT /site/simple/google':b=>({json:state(google((b as {on:boolean}).on,true),true)}),
  'PUT /site/simple/shop':b=>{const body=b as {name:{ar?:string;en?:string};logo:string|null;show_name:boolean;google?:boolean};
   view={...view,shop:{name:body.name,logo:body.logo,show_name:body.show_name,google:body.google},draft:true,token:'s'.repeat(64)};return {json:{...view,outcome:'draft'}}},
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

describe('«يظهر في جوجل» in the publish list',()=>{
 it('is a switch, off by default, and never counts as something to fix',async()=>{
  setUILang('ar');
  render(h(SimpleStudio,{apiBase:'/api',initialState:built}));
  fireEvent.click(await screen.findByRole('button',{name:'انشر'}));
  const toggle=await screen.findByRole('switch',{name:'يظهر في جوجل'}) as HTMLInputElement;
  expect(toggle.checked).toBe(false);
  expect(screen.getByText('لو شغّلته، جوجل يقدر يلاقي موقعك. وهو مقفول، اللي معاه اللينك بس اللي بيوصل له.')).toBeTruthy();
  expect(screen.getByRole('heading',{name:'كله تمام'})).toBeTruthy();
  fireEvent.click(toggle);
  await waitFor(()=>expect(last('PUT','/site/simple/google')?.body).toEqual({state_token:'c'.repeat(64),on:true}));
  await waitFor(()=>expect((screen.getByRole('switch',{name:'يظهر في جوجل'}) as HTMLInputElement).checked).toBe(true));
  expect(screen.getByText('هيبدأ لما تنشر. جوجل بياخد وقت عشان يلاقي الموقع.')).toBeTruthy();
 });

 it('reads plainly in both languages whichever way it is set',()=>{
  setUILang('ar');
  expect(itemView(google(true)).detail).toBe('جوجل يقدر يلاقي موقعك ويعرضه في نتايج البحث.');
  expect(itemView(google(false,true)).detail).toBe('هيتقفل لما تنشر، وجوجل بيشيل الموقع لما يرجع يزوره.');
  setUILang('en');
  expect(itemView(google(false)).title).toBe('Show on Google');
  expect(itemView(google(false)).detail).toBe('Turn it on and Google can find your site. While it is off, only people with the link get to it.');
  expect(itemView(google(true,true)).detail).toBe('It starts when you publish. Google takes a while to find the site.');
  expect(headline(state(google(false)))).toBe('All good');
 });
});

describe('«يظهر في جوجل» in «المحل»',()=>{
 it('is off for a site without it and saves with the shop card as a draft',async()=>{
  setUILang('ar');
  render(h(SimpleStudio,{apiBase:'/api',initialState:built}));
  const card=await screen.findByRole('region',{name:'المحل'});
  fireEvent.click(within(card).getByRole('button',{name:'غيّر الاسم أو الشعار'}));
  const sheet=await screen.findByRole('dialog',{name:'المحل'});
  const toggle=within(sheet).getByRole('switch',{name:/يظهر في جوجل/}) as HTMLInputElement;
  expect(toggle.checked).toBe(false);
  expect(within(sheet).getByText('لو شغّلته، جوجل يقدر يلاقي موقعك.')).toBeTruthy();
  fireEvent.click(toggle);
  expect(within(sheet).getByText('جوجل يقدر يلاقي موقعك ويعرضه في نتايج البحث.')).toBeTruthy();
  fireEvent.click(within(sheet).getByRole('button',{name:'احفظ'}));
  await waitFor(()=>expect(last('PUT','/site/simple/shop')?.body).toMatchObject({google:true}));
  await waitFor(()=>expect(screen.queryByRole('dialog',{name:'المحل'})).toBeNull());
  // Opened again it shows the saved draft; closing without a change writes nothing.
  const writes=calls.filter(c=>c.method==='PUT').length;
  fireEvent.click(within(card).getByRole('button',{name:'غيّر الاسم أو الشعار'}));
  const again=await screen.findByRole('dialog',{name:'المحل'});
  expect((within(again).getByRole('switch',{name:/يظهر في جوجل/}) as HTMLInputElement).checked).toBe(true);
  fireEvent.click(within(again).getByRole('button',{name:'احفظ'}));
  await waitFor(()=>expect(screen.queryByRole('dialog',{name:'المحل'})).toBeNull());
  expect(calls.filter(c=>c.method==='PUT').length).toBe(writes);
 });
});

describe('the advanced Studio keeps the switch',()=>{
 it('round-trips seo.index losslessly and refuses any other shape',()=>{
  const value={header:{brand:'ريم',links:[],actions:[]},seo:{index:true as const}};
  expect(chromeProblems(value)).toEqual([]);
  for(const seo of [{index:false},{},{index:'yes'},{index:true,follow:false},true]){
   expect(chromeProblems({...value,seo:seo as never}).length,JSON.stringify(seo)).toBeGreaterThan(0);
  }
  expect(mergeSiteSettings({header:{brand:'base'}},{seo:{index:true}}).seo).toEqual({index:true});
 });
});
