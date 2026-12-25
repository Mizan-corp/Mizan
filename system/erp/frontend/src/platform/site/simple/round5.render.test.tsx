// @vitest-environment jsdom
// Owner trial round 5 in the Simple Studio: «المحل» (name per language and logo, the preview
// drawn by the public header's rule), «زي القائمة» on the page bottom, the counter that says what
// it counts, and «احذف العنوان المكرر» for a home page with two main headings.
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
 checklist:[{id:'home_title',level:'can_wait',ok:false,count:2,title:{ar:'الرئيسية',en:'Home'},hero:{ar:'صيانة اللابتوب في السويس'},page:'home',
             fix:{kind:'action',action:'home_title',node_id:'n_title1'}}],
 blocking:[],audience_version:'mizan.site-audience.connected-data.v1',state_token:'c'.repeat(64)};

type Call={method:string;path:string;body:unknown};
let calls:Call[]=[];
let routes:Record<string,(body:unknown)=>{status?:number;json:unknown}>={};
const json=(status:number,data:unknown)=>new Response(JSON.stringify(data),{status,headers:{'Content-Type':'application/json'}});
beforeEach(()=>{
 calls=[];
 let view:MenuView={...VIEW};
 routes={
  'GET /auth/me':()=>({json:{permissions:['site.manage','inventory']}}),
  'GET /site/module-settings/inventory/simple':()=>({status:404,json:{}}),
  'GET /site/module-settings/inventory/choices':()=>({json:{products:{items:[]},categories:{items:[]}}}),
  'GET /site/settings':()=>({json:{value:{header:{brand:'ريم'}}}}),
  'GET /site/pages':()=>({json:{items:[]}}),
  'GET /site/simple/publish':()=>({json:publishState}),
  'GET /site/simple/menu':()=>({json:view}),
  'PUT /site/simple/menu':b=>{const body=b as {header:MenuView['header'];footer:MenuView['footer']};view={...view,header:body.header,footer:body.footer,draft:true,token:'u'.repeat(64)};return {json:{...view,outcome:'draft'}}},
  'PUT /site/simple/shop':b=>{const body=b as {name:{ar?:string;en?:string};logo:string|null;show_name:boolean};view={...view,shop:{name:body.name,logo:body.logo,show_name:body.show_name},draft:true,token:'s'.repeat(64)};return {json:{...view,outcome:'draft'}}},
  'POST /site/simple/home-title':()=>({json:{...publishState,checklist:[],pending:[{id:'1',slug:'home',role:'home',titles:{ar:'الرئيسية'},reason:'changed',private:false}]}}),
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

describe('«المحل»',()=>{
 it('shows the header as visitors get it, and saves the name per language, the logo and the name beside it',async()=>{
  setUILang('ar');
  render(h(SimpleStudio,{apiBase:'/api',initialState:built}));
  const card=await screen.findByRole('region',{name:'المحل'});
  // The logo alone, as the public header draws it: the name is its alt text, not a second line.
  expect(within(card).getAllByRole('img').map(i=>i.getAttribute('alt'))).toEqual(['ريم','Reem']);
  expect(within(card).queryByText('Reem')).toBeNull();
  fireEvent.click(within(card).getByRole('button',{name:'غيّر الاسم أو الشعار'}));
  const sheet=await screen.findByRole('dialog',{name:'المحل'});
  fireEvent.change(within(sheet).getByRole('textbox',{name:'اسم المحل بالإنجليزي'}),{target:{value:'Reem Electronics'}});
  fireEvent.click(within(sheet).getByRole('switch',{name:/اعرض الاسم جنب الشعار/}));
  // The sheet's own preview follows the choice before anything is saved.
  expect(within(sheet).getByText('Reem Electronics')).toBeTruthy();
  expect(within(sheet).getByText('التعديل ده بيظهر للناس لما تدوس «انشر».')).toBeTruthy();
  fireEvent.click(within(sheet).getByRole('button',{name:'احفظ'}));
  await waitFor(()=>expect(last('PUT','/site/simple/shop')).toBeTruthy());
  expect(last('PUT','/site/simple/shop')!.body).toEqual({token:'t'.repeat(64),name:{ar:'ريم',en:'Reem Electronics'},logo:'/uploads/reem-logo.png',show_name:true,storefront:false,google:false});
  await waitFor(()=>expect(screen.queryByRole('dialog',{name:'المحل'})).toBeNull());
  expect(within(card).getByText('Reem Electronics')).toBeTruthy();
  expect(within(card).getByText('اتحفظت، وهتظهر للناس لما تنشر')).toBeTruthy();
 });

 it('opens from the menu screen too, from its preview and its own row',async()=>{
  setUILang('ar');
  render(h(SimpleStudio,{apiBase:'/api',initialState:built}));
  fireEvent.click(await screen.findByRole('button',{name:'رتّب القائمة وآخر الصفحة'}));
  await screen.findByRole('heading',{name:/^القائمة/});
  // The menu counts what shows, and says so.
  expect(screen.getByText('ظاهر في الموقع: 3 من 8')).toBeTruthy();
  const preview=screen.getByLabelText('معاينة');
  fireEvent.click(within(preview).getByRole('button',{name:'غيّر الاسم أو الشعار'}));
  const sheet=await screen.findByRole('dialog',{name:'المحل'});
  fireEvent.click(within(sheet).getByRole('button',{name:'شيل الشعار'}));
  expect(within(sheet).queryByRole('switch',{name:/اعرض الاسم جنب الشعار/})).toBeNull();
  fireEvent.click(within(sheet).getByRole('button',{name:'احفظ'}));
  await waitFor(()=>expect(last('PUT','/site/simple/shop')?.body).toMatchObject({logo:null,show_name:false}));
  await waitFor(()=>expect(within(screen.getByLabelText('معاينة')).getByText('ريم')).toBeTruthy());
 });
});

describe('«زي القائمة»',()=>{
 it('turns the page bottom into the menu plus its own links and saves only its own',async()=>{
  setUILang('ar');
  render(h(SimpleStudio,{apiBase:'/api',initialState:built}));
  fireEvent.click(await screen.findByRole('button',{name:'رتّب القائمة وآخر الصفحة'}));
  await screen.findByRole('heading',{name:/^القائمة/});
  fireEvent.click(screen.getByRole('tab',{name:'آخر الصفحة'}));
  expect(screen.getByText('ظاهر في الموقع: 1 من 8')).toBeTruthy();
  fireEvent.click(screen.getByRole('switch',{name:/زي القائمة/}));
  expect(screen.getByText('ظاهر في الموقع: 4 من 8')).toBeTruthy();
  expect(screen.getByText(/من القائمة فوق:/).textContent).toContain('الرئيسية، المتجر، تواصل معنا');
  await waitFor(()=>expect(last('PUT','/site/simple/menu')).toBeTruthy(),{timeout:2000});
  const body=last('PUT','/site/simple/menu')!.body as {footer:{follows:boolean;links:{href:string}[]}};
  expect(body.footer.follows).toBe(true);
  expect(body.footer.links.map(l=>l.href)).toEqual(['/policies']);
  // The page bottom's preview lists the menu first.
  const nav=screen.getByLabelText('معاينة').querySelector('nav')!;
  expect([...nav.querySelectorAll('span')].map(s=>s.textContent)).toEqual(['الرئيسية','المتجر','تواصل معنا','السياسات']);
 });
});

describe('two main headings on the home page',()=>{
 it('takes the title card out from the checklist and says when it leaves the site',async()=>{
  setUILang('ar');
  render(h(SimpleStudio,{apiBase:'/api',initialState:built}));
  fireEvent.click(await screen.findByRole('button',{name:'انشر'}));
  await screen.findByText('الصفحة الرئيسية فيها عنوانين رئيسيين: «الرئيسية» و«صيانة اللابتوب في السويس»');
  fireEvent.click(screen.getByRole('button',{name:'احذف العنوان المكرر'}));
  await screen.findByText(/شلنا العنوان المكرر من مسودة الصفحة الرئيسية/);
  expect(last('POST','/site/simple/home-title')!.body).toEqual({state_token:'c'.repeat(64),node_id:'n_title1'});
  expect(screen.queryByText(/عنوانين رئيسيين/)).toBeNull();
 });
});
