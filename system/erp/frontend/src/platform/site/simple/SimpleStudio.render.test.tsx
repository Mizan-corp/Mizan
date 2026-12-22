// @vitest-environment jsdom
import {describe,it,expect,beforeEach,afterEach,vi} from 'vitest';
import {createElement as h} from 'react';
import {render,fireEvent,cleanup,waitFor,screen,act} from '@testing-library/react';
import SimpleStudio from './SimpleStudio';
import StudioEntry from './StudioEntry';
import ProductPicker from './ProductPicker';
import OptInCard from './OptInCard';
import {setUILang} from '../studio/uiStrings';
import {createSimpleClient,type BuildBody,type ProductSwitches,type SimpleState} from './simpleApi';

// Typed mocks of the ADR-017 D4 contract: the wizard is written against these shapes until the
// kit and switches endpoints land, and the same shapes are checked against them end to end.
const wirya:SimpleState={enabled:true,built:false,kit_version:null,answers:null,state_token:'a'.repeat(64),live:false,pages:[],
 prefill:{name:'وريا',phone:'01067790350',logo:null,activity:'retail',has_inventory:true,has_helpdesk:true,product_count:12,category_count:6,service_count:2}};
const switches:ProductSwitches={consent_version:'mizan.inventory-website-cards.experimental.v4',wording:'mizan.simple-studio.products.v1',recorded_schema:null,show_prices:false,show_images:false,currency:null,on_site:[],counts:{active:12,on_site:0,no_photo:3},limit:200,needs_align:[],public_ready:false};
type Call={method:string;path:string;body:unknown};
let calls:Call[]=[];
let routes:Record<string,(body:unknown)=>{status?:number;json:unknown}>={};
const json=(status:number,data:unknown)=>new Response(JSON.stringify(data),{status,headers:{'Content-Type':'application/json'}});
function mockFetch(){
 return vi.fn(async(input:string|URL|Request,init?:RequestInit)=>{
  const url=String(input).replace(/^\/api/,'');
  const method=init?.method??'GET';
  const body=init?.body?JSON.parse(String(init.body)):undefined;
  calls.push({method,path:url,body});
  const key=method+' '+url.split('?')[0];
  const r=routes[key];
  if(!r)return json(404,{detail:'not mocked '+key});
  const out=r(body);return json(out.status??200,out.json);
 });
}
function plan(b:BuildBody){
 const roles=['home',...(b.sells.products?['shop','category','product','cart','checkout']:[]),...(b.sells.services?['services']:[]),'contact','policies'];
 return roles.map(role=>({role,slug:role,action:'create'}));
}
function baseRoutes(){
 routes={
  'GET /site/simple/state':()=>({json:wirya}),
  'GET /auth/me':()=>({json:{permissions:['site.manage','inventory','helpdesk:manage']}}),
  'GET /site/module-settings/inventory/simple':()=>({json:switches}),
  'GET /site/module-settings/inventory/choices':()=>({json:{products:{items:[{id:'p1',name:'ماوس لوجيتك M90',name_en:'Logitech M90',price:'295',image_url:null}]},categories:{items:[{id:'c1',name:'ماوسات'},{id:'c2',name:'شاشات'}]}}}),
  'POST /site/simple/build/preview':b=>({json:{plan:plan(b as BuildBody),pages:[],settings:null}}),
  'POST /site/simple/build':b=>({json:{plan:plan(b as BuildBody).map((x,i)=>({...x,id:'pg'+i})),state_token:'b'.repeat(64),settings:null}}),
 };
}
beforeEach(()=>{
 calls=[];baseRoutes();
 vi.stubGlobal('fetch',mockFetch());
 vi.stubGlobal('matchMedia',(q:string)=>({matches:q.includes('reduce'),media:q,addEventListener(){},removeEventListener(){}}));
 vi.stubGlobal('scrollTo',()=>{});
 try{localStorage.clear()}catch{/* jsdom */}
});
afterEach(()=>{cleanup();vi.unstubAllGlobals();setUILang('en')});

const next=()=>fireEvent.click(screen.getByRole('button',{name:/^(التالي|Next)$/}));

describe('the start wizard',()=>{
 it('walks the five steps in Arabic and builds the site with the ADR body',async()=>{
  setUILang('ar');
  render(h(SimpleStudio,{apiBase:'/api',initialState:wirya}));
  expect(screen.getByRole('heading',{name:'اسم محلك إيه؟'})).toBeTruthy();
  expect((screen.getByDisplayValue('وريا') as HTMLInputElement).lang).toBe('ar');
  expect(screen.getByText('الرقم والاسم جايين من بيانات المحل في ميزان. مش محتاج تكتبهم تاني.')).toBeTruthy();
  fireEvent.change(screen.getByLabelText(/بالإنجليزي/),{target:{value:'Wirya'}});
  next();
  expect(screen.getByRole('heading',{name:'عندك شعار؟'})).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:/حديث/}));
  next();
  expect(screen.getByRole('heading',{name:'اختار ألوان موقعك'})).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:/كحلي ودهبي/}));
  next();
  expect(screen.getByRole('heading',{name:'هتعرض إيه على الموقع؟'})).toBeTruthy();
  await waitFor(()=>expect(screen.getByText(/3 منتج لسه من غير صورة/)).toBeTruthy());
  expect(screen.getByText(/12 منتج في 6 فئات/)).toBeTruthy();
  // v5 is not granted: no "and the ones I add later" switch.
  expect(screen.queryByText(/واللي هضيفه بعدين/)).toBeNull();
  fireEvent.click(screen.getByRole('switch',{name:/حساب للعميل/}));
  next();
  expect(screen.getByRole('heading',{name:'الموقع هيبقى بأنهي لغة؟'})).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'اعمل الموقع'}));
  await waitFor(()=>expect(screen.getByRole('heading',{name:'خلصنا'})).toBeTruthy());
  const build=calls.find(c=>c.path==='/site/simple/build');
  expect(calls.findIndex(c=>c.path==='/site/simple/build/preview')).toBeLessThan(calls.indexOf(build!));
  expect(build!.body).toEqual({
   state_token:'a'.repeat(64),name:{ar:'وريا',en:'Wirya'},whatsapp:'+201067790350',logo:{kind:'name',style:'exo'},
   colors:{primary:'#1D3A6E',dark:'#0E1A30',background:'#FFFFFF',card:'#F6EFD9',foreground:'#0E1A30'},
   languages:['ar','en'],activity:'retail',sells:{products:true,services:true,track:false,accounts:true},
   products:{selection:'all_active',show_prices:true,show_images:true,currency:'EGP',consent_version:'mizan.inventory-website-cards.experimental.v4',wording:'mizan.simple-studio.products.v1'},
   services:{selection:'all_active',show_description:true,show_starting_price:true,consent_version:'mizan.helpdesk-website-services.experimental.v1'},
   existing:'keep',replace:[],
  });
  expect(screen.getByText('موقعك جاهز، ولسه مش منشور')).toBeTruthy();
  expect(screen.getByText('السلة وإتمام الطلب')).toBeTruthy();
  expect(screen.getAllByText('اتعملت').length).toBeGreaterThan(5);
 });

 it('speaks English when the Studio is in English',async()=>{
  setUILang('en');
  render(h(SimpleStudio,{apiBase:'/api',initialState:wirya}));
  expect(screen.getByRole('heading',{name:'What is your shop called?'})).toBeTruthy();
  expect(screen.getByText('Step 1 of 5 · about two minutes')).toBeTruthy();
  next();next();next();
  expect(screen.getByRole('heading',{name:'What goes on the site?'})).toBeTruthy();
  expect(screen.getByText('Shows on the site.')).toBeTruthy();
 });

 it('refuses a WhatsApp number it cannot use, in place',()=>{
  setUILang('ar');
  render(h(SimpleStudio,{apiBase:'/api',initialState:wirya}));
  fireEvent.change(screen.getByDisplayValue('01067790350'),{target:{value:'12ab'}});
  next();
  expect(screen.getByRole('alert').textContent).toContain('رقم الواتساب مش مظبوط');
  expect(screen.getByRole('heading',{name:'اسم محلك إيه؟'})).toBeTruthy();
 });

 it('shows a step the user may not take as "ask the owner"',async()=>{
  setUILang('ar');
  routes['GET /auth/me']=()=>({json:{permissions:['site.manage']}});
  routes['GET /site/module-settings/inventory/simple']=()=>({status:403,json:{detail:'ممنوع'}});
  render(h(SimpleStudio,{apiBase:'/api',initialState:wirya}));
  next();next();next();
  await waitFor(()=>expect(screen.getByText('محتاج صلاحية المخزن: اطلب من صاحب المحل.')).toBeTruthy());
  expect((screen.getByRole('switch',{name:/المنتجات/}) as HTMLInputElement).disabled).toBe(true);
  expect(screen.getByText('محتاج صلاحية الدعم الفني: اطلب من صاحب المحل.')).toBeTruthy();
  expect(screen.queryByRole('alert')).toBeNull();
 });

 it('offers to replace a page the owner made and sends the replace list',async()=>{
  setUILang('ar');
  routes['POST /site/simple/build/preview']=b=>({json:{plan:plan(b as BuildBody).map(x=>x.role==='home'?{...x,action:'keep',reason:'owner_page'}:x),pages:[],settings:null}});
  render(h(SimpleStudio,{apiBase:'/api',initialState:wirya}));
  next();next();next();next();
  fireEvent.click(screen.getByRole('button',{name:'اعمل الموقع'}));
  await waitFor(()=>expect(screen.getByRole('heading',{name:'عندك صفحات عملتها بنفسك'})).toBeTruthy());
  expect(calls.some(c=>c.path==='/site/simple/build')).toBe(false);
  fireEvent.click(screen.getByRole('switch',{name:/الرئيسية/}));
  fireEvent.click(screen.getByRole('button',{name:'اعمل الموقع'}));
  await waitFor(()=>expect(calls.some(c=>c.path==='/site/simple/build')).toBe(true));
  expect((calls.find(c=>c.path==='/site/simple/build')!.body as BuildBody).replace).toEqual(['home']);
 });

 it('says the site changed elsewhere on a 409 and reopens it',async()=>{
  setUILang('ar');
  routes['POST /site/simple/build']=()=>({status:409,json:{detail:'الموقع اتغيّر من مكان تاني. افتح تاني'}});
  render(h(SimpleStudio,{apiBase:'/api',initialState:wirya}));
  next();next();next();next();
  fireEvent.click(screen.getByRole('button',{name:'اعمل الموقع'}));
  await waitFor(()=>expect(screen.getByRole('alert').textContent).toContain('الموقع اتغيّر من مكان تاني'));
  fireEvent.click(screen.getByRole('button',{name:'افتح تاني'}));
  await waitFor(()=>expect(screen.getByRole('heading',{name:'الموقع هيبقى بأنهي لغة؟'})).toBeTruthy());
 });

 it('opens on the ready screen when the kit already built the site',async()=>{
  setUILang('ar');
  const built:SimpleState={...wirya,built:true,answers:{name:{ar:'وريا'},languages:['ar'],activity:'retail',sells:{products:true,services:false,track:false,accounts:false}},
   pages:[{id:'h',slug:'home',role:'home',kit_state:'untouched',status:'draft',is_home:false,has_draft:true},{id:'s',slug:'shop',role:'shop',kit_state:'edited',status:'draft',is_home:false,has_draft:true},{id:'w',slug:'about',role:null,kit_state:'owner',status:'published',is_home:false,has_draft:false}]};
  render(h(SimpleStudio,{apiBase:'/api',initialState:built}));
  expect(screen.getByRole('heading',{name:'موقعك'})).toBeTruthy();
  expect(screen.getByText('مسودة جاهزة')).toBeTruthy();
  expect(screen.getByText('إنت عدّلت فيها')).toBeTruthy();
  expect(screen.getByText('/about')).toBeTruthy();
  expect(screen.getByRole('button',{name:'حدّث من بياناتي'})).toBeTruthy();
 });

 it('re-runs the saved answers without touching which products show or how',async()=>{
  setUILang('ar');
  routes['GET /site/module-settings/inventory/simple']=()=>({json:{...switches,recorded_schema:'mizan.inventory-website-cards.experimental.v4',show_prices:false,show_images:true,currency:null,counts:{active:12,on_site:4,no_photo:0}}});
  const built:SimpleState={...wirya,built:true,answers:{name:{ar:'وريا',en:'Wirya'},whatsapp:'+201067790350',logo:{kind:'name',style:'cairo'},colors:{primary:'#B3412A',dark:'#2B1712',background:'#FFFFFF',card:'#FBEDE8',foreground:'#2B1712'},languages:['ar','en'],activity:'retail',sells:{products:true,services:false,track:false,accounts:false}},
   pages:[{id:'h',slug:'home',role:'home',kit_state:'untouched',status:'draft',is_home:false,has_draft:true}]};
  render(h(SimpleStudio,{apiBase:'/api',initialState:built}));
  await waitFor(()=>expect(calls.some(c=>c.path==='/site/module-settings/inventory/simple')).toBe(true));
  await new Promise(r=>setTimeout(r,0));
  fireEvent.click(screen.getByRole('button',{name:'حدّث من بياناتي'}));
  await waitFor(()=>expect(calls.some(c=>c.path==='/site/simple/build')).toBe(true));
  const body=calls.find(c=>c.path==='/site/simple/build')!.body as BuildBody;
  expect(body.products).toMatchObject({selection:'none',show_prices:false,show_images:true,currency:null});
  expect(body.name).toEqual({ar:'وريا',en:'Wirya'});
  expect(body.services).toBeUndefined();
 });
});

describe('the front door',()=>{
 it('opens the Simple Studio when the server says it is on',async()=>{
  setUILang('ar');
  render(h(StudioEntry,{config:{apiBase:'/api',label:'x'} as never}));
  await waitFor(()=>expect(screen.getByRole('heading',{name:'اسم محلك إيه؟'})).toBeTruthy());
 });
 it('keeps today\'s Studio when the flag is off',async()=>{
  routes['GET /site/simple/state']=()=>({json:{enabled:false}});
  routes['GET /site/pages']=()=>({json:{items:[]}});
  routes['GET /auth/me']=()=>({json:{full_name:'Ammar',permissions:[]}});
  render(h(StudioEntry,{config:{apiBase:'/api',label:'x'} as never}));
  await waitFor(()=>expect(calls.some(c=>c.path==='/site/pages')).toBe(true));
  expect(screen.queryByText('Simple mode')).toBeNull();
 });
 it('keeps today\'s Studio on ?mode=advanced and offers the way back',async()=>{
  history.replaceState(null,'','/studio-preview.html?mode=advanced');
  routes['GET /site/pages']=()=>({json:{items:[]}});
  render(h(StudioEntry,{config:{apiBase:'/api',label:'x'} as never}));
  await waitFor(()=>expect(screen.getByRole('button',{name:'Simple mode'})).toBeTruthy());
  expect(screen.queryByText('What is your shop called?')).toBeNull();
  history.replaceState(null,'','/');
 });
});

describe('the workspace opt-in (beta)',()=>{
 it('shows the card on today\'s Studio only with ?simple=1',async()=>{
  routes['GET /site/simple/state']=()=>({json:{enabled:false}});
  routes['GET /site/pages']=()=>({json:{items:[]}});
  history.replaceState(null,'','/studio-preview.html?simple=1');
  setUILang('ar');
  render(h(StudioEntry,{config:{apiBase:'/api',label:'x'} as never}));
  await waitFor(()=>expect(screen.getByText('جرّب الاستوديو البسيط (تجريبي)')).toBeTruthy());
  expect((screen.getByRole('switch',{name:'جرّب الاستوديو البسيط (تجريبي)'}) as HTMLInputElement).checked).toBe(false);
  cleanup();
  history.replaceState(null,'','/studio-preview.html');
  render(h(StudioEntry,{config:{apiBase:'/api',label:'x'} as never}));
  await waitFor(()=>expect(calls.filter(c=>c.path==='/site/pages').length).toBe(2));
  expect(screen.queryByText('جرّب الاستوديو البسيط (تجريبي)')).toBeNull();
  history.replaceState(null,'','/');
 });
 it('records the opt-in and opens the Simple Studio; off says where the workspace stands',async()=>{
  setUILang('en');
  routes['PUT /site/simple/opt-in']=b=>({json:{opted_in:(b as {enabled:boolean}).enabled,env:false,enabled:(b as {enabled:boolean}).enabled}});
  const opened=vi.fn();
  render(h(OptInCard,{client:createSimpleClient({baseUrl:'/api'}),enabled:false,onOpen:opened}));
  expect(screen.getByText('Try the simple Studio (beta)')).toBeTruthy();
  await act(async()=>{fireEvent.click(screen.getByRole('switch'))});
  expect(calls.find(c=>c.method==='PUT')!.body).toEqual({enabled:true});
  expect(opened).toHaveBeenCalledOnce();
  cleanup();calls=[];
  routes['PUT /site/simple/opt-in']=()=>({json:{opted_in:false,env:true,enabled:true}});
  render(h(OptInCard,{client:createSimpleClient({baseUrl:'/api'}),enabled:true,onOpen:opened}));
  await act(async()=>{fireEvent.click(screen.getByRole('switch'))});
  expect(calls.find(c=>c.method==='PUT')!.body).toEqual({enabled:false});
  await waitFor(()=>expect(screen.getByRole('status').textContent).toContain('server settings'));
  expect((screen.getByRole('switch') as HTMLInputElement).checked).toBe(true);
  expect(opened).toHaveBeenCalledOnce();
 });
});

describe('choosing products by hand',()=>{
 it('writes one switch with the consent wording and says when it could not',async()=>{
  setUILang('ar');
  routes['GET /site/module-settings/inventory/simple/products']=()=>({json:{items:[{id:'p1',name:'ماوس',name_en:null,price:'295',image_url:null,has_image_record:false,on_site:false,category_id:null,subcategory_id:null}],total:1,page:1,pages:1}});
  routes['PUT /site/module-settings/inventory/simple/products']=()=>({json:{on_site_count:1,changed:1,unchanged:0,dropped_inactive:[],categories_added:[]}});
  const client=createSimpleClient({baseUrl:'/api'});
  render(h(ProductPicker,{client,switches,onClose:()=>{}}));
  const sw=await screen.findByRole('switch',{name:'يظهر في الموقع'});
  await act(async()=>{fireEvent.click(sw)});
  const put=calls.find(c=>c.method==='PUT')!;
  expect(put.body).toEqual({consent_version:switches.consent_version,wording:'mizan.simple-studio.products.v1',changes:[{product_id:'p1',on_site:true}]});
  await waitFor(()=>expect((screen.getByRole('switch',{name:'يظهر في الموقع'}) as HTMLInputElement).checked).toBe(true));
  routes['PUT /site/module-settings/inventory/simple/products']=()=>({status:500,json:{}});
  await act(async()=>{fireEvent.click(screen.getByRole('switch',{name:'يظهر في الموقع'}))});
  await waitFor(()=>expect(screen.getByRole('alert').textContent).toBe('المنتج اتساب زي ما هو. جرّب تاني.'));
  expect((screen.getByRole('switch',{name:'يظهر في الموقع'}) as HTMLInputElement).checked).toBe(true);
 });
 it('lists the products of a filter and a search',async()=>{
  routes['GET /site/module-settings/inventory/simple/products']=()=>({json:{items:[],total:0,page:1,pages:1}});
  const client=createSimpleClient({baseUrl:'/api'});
  setUILang('ar');
  render(h(ProductPicker,{client,switches,onClose:()=>{}}));
  await waitFor(()=>expect(calls.some(c=>c.path.startsWith('/site/module-settings/inventory/simple/products?filter=all'))).toBe(true));
  fireEvent.click(screen.getByRole('button',{name:'من غير صورة'}));
  await waitFor(()=>expect(calls.some(c=>c.path.includes('filter=no_photo'))).toBe(true));
 });
});
