// @vitest-environment jsdom
import {describe,it,expect,beforeEach,afterEach,vi} from 'vitest';
import {createElement as h} from 'react';
import {render,fireEvent,cleanup,waitFor,screen,act} from '@testing-library/react';
import SimpleStudio from './SimpleStudio';
import StudioEntry from './StudioEntry';
import ProductPicker from './ProductPicker';
import OptInCard from './OptInCard';
import {setUILang} from '../studio/uiStrings';
import {SIMPLE_LANG_KEY} from './simpleStrings';
import {createSimpleClient,type BuildBody,type ProductSwitches,type SimpleState} from './simpleApi';

// Typed mocks of the ADR-017 D4 contract: the wizard is written against these shapes until the
// kit and switches endpoints land, and the same shapes are checked against them end to end.
const wirya:SimpleState={enabled:true,built:false,kit_version:null,answers:null,state_token:'a'.repeat(64),live:false,pages:[],
 phone_rule:{cc:'20',trunk:'0',length:10,starts:['10','11','12','15'],wrong:{ar:'',en:''}},
 prefill:{name:'وريا',phone:'01067790350',logo:null,activity:'retail',has_inventory:true,has_helpdesk:true,product_count:12,category_count:6,service_count:2}};
const switches:ProductSwitches={consent_version:'mizan.inventory-website-cards.experimental.v5',wording:'mizan.simple-studio.products.v2',recorded_schema:null,show_prices:false,show_images:false,currency:null,on_site:[],counts:{active:12,on_site:0,no_photo:3},limit:200,needs_align:[],public_ready:false};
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
  'GET /site/pages':()=>({json:{items:[]}}),
  'GET /site/settings':()=>({json:{value:{},resolved:{},edit_token:'e'.repeat(64)}}),
  'GET /auth/me':()=>({json:{permissions:['site.design','inventory','helpdesk:manage']}}),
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

/** The screen language for a test: the Studio's, and the Simple Studio's own remembered choice. */
function lang(l:'ar'|'en'){setUILang(l);localStorage.setItem(SIMPLE_LANG_KEY,l)}
const next=()=>fireEvent.click(screen.getByRole('button',{name:/^(التالي|Next)$/}));

describe('the start wizard',()=>{
 it('walks the five steps in Arabic and builds the site with the ADR body',async()=>{
  lang('ar');
  render(h(SimpleStudio,{apiBase:'/api',initialState:wirya}));
  expect(await screen.findByRole('heading',{name:'اسم محلك إيه؟'})).toBeTruthy();
  expect((screen.getByDisplayValue('وريا') as HTMLInputElement).lang).toBe('ar');
  expect(screen.getByText('الرقم والاسم جايين من بيانات المحل في ميزان. مش محتاج تكتبهم تاني.')).toBeTruthy();
  fireEvent.change(screen.getByLabelText(/بالإنجليزي/),{target:{value:'Wirya'}});
  next();
  expect(screen.getByRole('heading',{name:'عندك شعار؟'})).toBeTruthy();
  // One clear default and an upload; no look-alike styles to choose between.
  expect(screen.getByRole('button',{name:/اسم المحل بس، من غير صورة/}).getAttribute('aria-pressed')).toBe('true');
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
   state_token:'a'.repeat(64),name:{ar:'وريا',en:'Wirya'},whatsapp:'+201067790350',logo:{kind:'name',style:'cairo'},
   colors:{primary:'#1D3A6E',dark:'#0E1A30',background:'#FFFFFF',card:'#F6EFD9',foreground:'#0E1A30'},
   languages:['ar','en'],activity:'retail',sells:{products:true,services:true,track:false,accounts:true},
   products:{selection:'all_active',show_prices:true,show_images:true,currency:'EGP',consent_version:'mizan.inventory-website-cards.experimental.v5',wording:'mizan.simple-studio.products.v2'},
   services:{selection:'all_active',show_description:true,show_starting_price:true,consent_version:'mizan.helpdesk-website-services.experimental.v1'},
   existing:'keep',replace:[],
  });
  expect(screen.getByText('موقعك جاهز، ولسه مش منشور')).toBeTruthy();
  // One row per page, each by its own name: no shared «السلة وإتمام الطلب» line.
  expect(screen.getByText('السلة')).toBeTruthy();
  expect(screen.getByText('إتمام الطلب')).toBeTruthy();
  expect(screen.queryByText('السلة وإتمام الطلب')).toBeNull();
  expect(screen.getAllByText('صفحة جديدة').length).toBe(9);
 });

 it('speaks English when the Studio is in English',async()=>{
  lang('en');
  render(h(SimpleStudio,{apiBase:'/api',initialState:wirya}));
  expect(await screen.findByRole('heading',{name:'What is your shop called?'})).toBeTruthy();
  // The AR/EN switch is on the screen itself.
  expect(screen.getByRole('button',{name:'عربي'}).getAttribute('aria-pressed')).toBe('false');
  expect(screen.getByText('Step 1 of 5 · about two minutes')).toBeTruthy();
  next();next();next();
  expect(screen.getByRole('heading',{name:'What goes on the site?'})).toBeTruthy();
  expect(screen.getByText('Shows on the site.')).toBeTruthy();
 });

 it('refuses a WhatsApp number it cannot use, in place',async()=>{
  lang('ar');
  render(h(SimpleStudio,{apiBase:'/api',initialState:wirya}));
  await screen.findByRole('heading',{name:'اسم محلك إيه؟'});
  fireEvent.change(screen.getByDisplayValue('01067790350'),{target:{value:'12ab'}});
  next();
  expect(screen.getByRole('alert').textContent).toContain('رقم الواتساب مش مظبوط');
  expect(screen.getByRole('heading',{name:'اسم محلك إيه؟'})).toBeTruthy();
 });

 it('shows a step the user may not take as "ask the owner"',async()=>{
  lang('ar');
  routes['GET /auth/me']=()=>({json:{permissions:['site.design']}});
  routes['GET /site/module-settings/inventory/simple']=()=>({status:403,json:{detail:'ممنوع'}});
  render(h(SimpleStudio,{apiBase:'/api',initialState:wirya}));
  await screen.findByRole('heading',{name:'اسم محلك إيه؟'});
  next();next();next();
  await waitFor(()=>expect(screen.getByText('محتاج صلاحية المخزن: اطلب من صاحب المحل.')).toBeTruthy());
  expect((screen.getByRole('switch',{name:/المنتجات/}) as HTMLInputElement).disabled).toBe(true);
  expect(screen.getByText('محتاج صلاحية الدعم الفني: اطلب من صاحب المحل.')).toBeTruthy();
  expect(screen.queryByRole('alert')).toBeNull();
 });

 it('offers to replace a page the owner made and sends the replace list',async()=>{
  lang('ar');
  routes['POST /site/simple/build/preview']=b=>({json:{plan:plan(b as BuildBody).map(x=>x.role==='home'||x.role==='cart'||x.role==='checkout'?{...x,action:'keep',reason:'owner_page'}:x),pages:[],settings:null}});
  routes['GET /site/pages']=()=>({json:{items:[{id:'h',slug:'home',titles:{ar:'وريا للكمبيوتر',en:'Wirya computers'}},{id:'c',slug:'cart',titles:{ar:'السلة',en:'Cart'}},{id:'k',slug:'checkout',titles:{ar:'إتمام الطلب',en:'Checkout'}}]}});
  let finish:()=>void=()=>{};
  routes['POST /site/simple/build']=b=>({json:{plan:plan(b as BuildBody),state_token:'b'.repeat(64),settings:null}});
  render(h(SimpleStudio,{apiBase:'/api',initialState:wirya}));
  await screen.findByRole('heading',{name:'اسم محلك إيه؟'});
  next();next();next();next();
  fireEvent.click(screen.getByRole('button',{name:'اعمل الموقع'}));
  await waitFor(()=>expect(screen.getByRole('heading',{name:'عندك صفحات عملتها بنفسك'})).toBeTruthy());
  expect(calls.some(c=>c.path==='/site/simple/build')).toBe(false);
  // The owner's pages by their own names and addresses, one row each.
  expect(screen.getByRole('switch',{name:/وريا للكمبيوتر/})).toBeTruthy();
  expect(screen.getByRole('switch',{name:/^السلة/})).toBeTruthy();
  expect(screen.getByRole('switch',{name:/^إتمام الطلب/})).toBeTruthy();
  expect(screen.getByText('/checkout')).toBeTruthy();
  fireEvent.click(screen.getByRole('switch',{name:/وريا للكمبيوتر/}));
  // The build answers slowly: the button says so at once, and a second click sends nothing.
  const slow=new Promise<void>(r=>{finish=r});
  const fetchNow=globalThis.fetch as unknown as (i:string,init?:RequestInit)=>Promise<Response>;
  vi.stubGlobal('fetch',async(i:string,init?:RequestInit)=>{if(String(i).endsWith('/site/simple/build'))await slow;return fetchNow(i,init)});
  fireEvent.click(screen.getByRole('button',{name:'اعمل الموقع'}));
  expect(await screen.findByText('بنعمل الصفحات وبنحفظها كمسودات…')).toBeTruthy();
  const busy=screen.getByRole('heading',{name:'بنجهّز موقعك…'});
  expect(busy).toBeTruthy();
  finish();
  await waitFor(()=>expect(screen.getByRole('heading',{name:'خلصنا'})).toBeTruthy());
  expect(calls.filter(c=>c.path==='/site/simple/build').length).toBe(1);
  expect((calls.find(c=>c.path==='/site/simple/build')!.body as BuildBody).replace).toEqual(['home']);
 });

 it('says the site changed elsewhere on a 409 and reopens it',async()=>{
  lang('ar');
  routes['POST /site/simple/build']=()=>({status:409,json:{detail:'الموقع اتغيّر من مكان تاني. افتح تاني'}});
  render(h(SimpleStudio,{apiBase:'/api',initialState:wirya}));
  await screen.findByRole('heading',{name:'اسم محلك إيه؟'});
  next();next();next();next();
  fireEvent.click(screen.getByRole('button',{name:'اعمل الموقع'}));
  await waitFor(()=>expect(screen.getByRole('alert').textContent).toContain('الموقع اتغيّر من مكان تاني'));
  fireEvent.click(screen.getByRole('button',{name:'افتح تاني'}));
  await waitFor(()=>expect(screen.getByRole('heading',{name:'الموقع هيبقى بأنهي لغة؟'})).toBeTruthy());
 });

 it('opens on the ready screen when the kit already built the site',async()=>{
  lang('ar');
  const built:SimpleState={...wirya,built:true,answers:{name:{ar:'وريا'},languages:['ar'],activity:'retail',sells:{products:true,services:false,track:false,accounts:false}},
   pages:[{id:'h',slug:'home',role:'home',kit_state:'untouched',status:'draft',is_home:false,has_draft:true},{id:'s',slug:'shop',role:'shop',kit_state:'edited',status:'draft',is_home:false,has_draft:true},{id:'w',slug:'about',role:null,kit_state:'owner',status:'published',is_home:false,has_draft:false}]};
  routes['GET /site/pages']=()=>({json:{items:[{id:'w',slug:'about',titles:{ar:'عن وريا',en:'About Wirya'}},{id:'s',slug:'shop',titles:{ar:'المحل',en:'Store'}}]}});
  render(h(SimpleStudio,{apiBase:'/api',initialState:built}));
  expect(await screen.findByRole('heading',{name:'موقعك'})).toBeTruthy();
  // Every page by its own name and address, and who made it.
  expect(screen.getByText('عن وريا')).toBeTruthy();
  expect(screen.getByText('/about')).toBeTruthy();
  expect(screen.getByText('المحل')).toBeTruthy();
  expect(screen.getByText('صفحة عملتها بنفسك · منشورة')).toBeTruthy();
  expect(screen.getByText('عملها المعالج، وإنت عدّلت فيها · مسودة، لسه مش منشورة')).toBeTruthy();
  expect(screen.getByRole('button',{name:'حدّث من بياناتي'})).toBeTruthy();
 });

 it('re-runs the saved answers without touching which products show or how',async()=>{
  lang('ar');
  routes['GET /site/module-settings/inventory/simple']=()=>({json:{...switches,recorded_schema:'mizan.inventory-website-cards.experimental.v5',show_prices:false,show_images:true,currency:null,counts:{active:12,on_site:4,no_photo:0}}});
  const built:SimpleState={...wirya,built:true,answers:{name:{ar:'وريا',en:'Wirya'},whatsapp:'+201067790350',logo:{kind:'name',style:'cairo'},colors:{primary:'#B3412A',dark:'#2B1712',background:'#FFFFFF',card:'#FBEDE8',foreground:'#2B1712'},languages:['ar','en'],activity:'retail',sells:{products:true,services:false,track:false,accounts:false}},
   pages:[{id:'h',slug:'home',role:'home',kit_state:'untouched',status:'draft',is_home:false,has_draft:true}]};
  render(h(SimpleStudio,{apiBase:'/api',initialState:built}));
  await screen.findByRole('heading',{name:'موقعك'});
  await waitFor(()=>expect(calls.some(c=>c.path==='/site/module-settings/inventory/simple')).toBe(true));
  await new Promise(r=>setTimeout(r,0));
  fireEvent.click(screen.getByRole('button',{name:'حدّث من بياناتي'}));
  await waitFor(()=>expect(calls.some(c=>c.path==='/site/simple/build')).toBe(true));
  const body=calls.find(c=>c.path==='/site/simple/build')!.body as BuildBody;
  expect(body.products).toMatchObject({selection:'none',show_prices:false,show_images:true,currency:null});
  expect(body.name).toEqual({ar:'وريا',en:'Wirya'});
  expect(body.services).toBeUndefined();
 });

 it('asks on a re-run before keeping pages the kit has newer ones for, and never claims drafts it did not make',async()=>{
  // sf2 trial: «حدّث من بياناتي» kept every hand-built page, skipped the choice and still said
  // «صفحاتك الجديدة جاهزة كمسودات».
  lang('ar');
  routes['GET /site/module-settings/inventory/simple']=()=>({json:{...switches,recorded_schema:'mizan.inventory-website-cards.experimental.v5',show_prices:true,show_images:true,currency:'EGP',counts:{active:12,on_site:12,no_photo:0}}});
  const keepAll=(b:BuildBody)=>plan(b).map(x=>x.role==='product'?{...x,action:'keep',reason:'owner_edited',newer:true}:x.role==='cart'?{...x,action:'keep',reason:'owner_page',newer:false}:{...x,action:'keep',reason:'owner_page',newer:true});
  routes['POST /site/simple/build/preview']=b=>({json:{plan:keepAll(b as BuildBody),pages:[],settings:null}});
  routes['POST /site/simple/build']=b=>{const r=(b as BuildBody).replace;return {json:{plan:keepAll(b as BuildBody).map(x=>r.includes(x.role)?{role:x.role,slug:x.slug,action:'replace'}:x),state_token:'b'.repeat(64),settings:null}}};
  const built:SimpleState={...wirya,built:true,live:true,answers:{name:{ar:'وريا',en:'Wirya'},whatsapp:'+201067790350',logo:{kind:'name',style:'cairo'},colors:{primary:'#B3412A',dark:'#2B1712',background:'#FFFFFF',card:'#FBEDE8',foreground:'#2B1712'},languages:['ar','en'],activity:'retail',sells:{products:true,services:false,track:false,accounts:false}},pages:[]};
  render(h(SimpleStudio,{apiBase:'/api',initialState:built}));
  await screen.findByRole('heading',{name:'موقعك'});
  await waitFor(()=>expect(calls.some(c=>c.path==='/site/module-settings/inventory/simple')).toBe(true));
  await new Promise(r=>setTimeout(r,0));
  fireEvent.click(screen.getByRole('button',{name:'حدّث من بياناتي'}));
  expect(await screen.findByRole('heading',{name:'فيه صفحات جديدة مكان صفحات عملتها أو عدّلتها'})).toBeTruthy();
  expect(calls.some(c=>c.path==='/site/simple/build')).toBe(false);
  // The edited product page is offered; the cart, which the kit would not change, is not.
  expect(document.getElementById('sm-rep-product')).toBeTruthy();
  expect(document.getElementById('sm-rep-cart')).toBeNull();
  // Keep them all: nothing was made, so the ready box does not speak of new drafts.
  fireEvent.click(screen.getByRole('button',{name:'اعمل الموقع'}));
  await waitFor(()=>expect(screen.getByRole('heading',{name:'خلصنا'})).toBeTruthy());
  expect((calls.find(c=>c.path==='/site/simple/build')!.body as BuildBody).replace).toEqual([]);
  expect(screen.getByText('مفيش صفحات جديدة')).toBeTruthy();
  expect(screen.queryByText('صفحاتك الجديدة جاهزة كمسودات')).toBeNull();
 });
});

describe('the shop the wizard starts from',()=>{
 const open=(more:Partial<SimpleState>,prefill:object)=>render(h(SimpleStudio,{apiBase:'/api',initialState:{...wirya,...more,prefill:{...wirya.prefill,...prefill}}}));
 it('says a name came from the shop only when one did, and names only what did',async()=>{
  lang('ar');
  open({},{name:{ar:'وريا',en:'Wirya'},phone:null});
  expect(await screen.findByDisplayValue('وريا')).toBeTruthy();
  expect(screen.getByDisplayValue('Wirya')).toBeTruthy();
  expect(screen.getByText('الاسم جاي من بيانات المحل في ميزان. مش محتاج تكتبه تاني.')).toBeTruthy();
  cleanup();
  open({},{name:{ar:'',en:''}});
  await screen.findByRole('heading',{name:'اسم محلك إيه؟'});
  expect(screen.queryByText(/من بيانات المحل/)).toBeNull();
 });
 it('offers the activities open for sign-up, and keeps the shop on its own',async()=>{
  lang('en');
  const options=()=>[...(screen.getByLabelText(/Your activity in Mizan/) as HTMLSelectElement).options].map(o=>o.value);
  const toStep4=async()=>{await screen.findByDisplayValue('وريا');next();next();next()};
  open({activities:['general','pharmacy','retail']},{});
  await toStep4();
  expect(options()).toEqual(['retail','pharmacy','general']);
  cleanup();
  open({activities:['general','healthcare','pharmacy','retail']},{activity:'healthcare'});
  await toStep4();
  expect(options()).toEqual(['retail','healthcare','pharmacy','general']);
 });
});

describe('what the site already has, and the preview',()=>{
 it('starts from the site: its name, «خلّي الشعار الحالي» first, and its colours',async()=>{
  lang('ar');
  routes['GET /site/settings']=()=>({json:{value:{header:{brand:'Wirya',logo:'/uploads/t/w/logo.png'},colors:{light:{primary:'#0B6CF0',dark:'#0A2540'}}},edit_token:'e'.repeat(64)}});
  render(h(SimpleStudio,{apiBase:'/api',initialState:{...wirya,prefill:{...wirya.prefill,name:null}}}));
  expect((await screen.findAllByDisplayValue('Wirya')).length).toBe(2);
  expect(screen.getByText('الاسم جاي من موقعك الحالي، والرقم من بيانات المحل في ميزان. غيّرهم لو محتاج.')).toBeTruthy();
  next();
  const keep=screen.getByRole('button',{name:/خلّي الشعار الحالي/});
  expect(keep.getAttribute('aria-pressed')).toBe('true');
  expect(screen.getAllByRole('button').indexOf(keep)).toBeLessThan(screen.getAllByRole('button').indexOf(screen.getByRole('button',{name:/ارفع شعار جديد/})));
  next();
  expect(screen.getByRole('button',{name:/ألوان موقعك الحالية/}).getAttribute('aria-pressed')).toBe('true');
  expect(screen.getByText('اللون الأول للزراير، والتاني للخلفيات الغامقة، والتالت لخلفية الكروت.')).toBeTruthy();
 });
 it('keeps the full consent wording one tap away and explains the activity in one line',async()=>{
  lang('ar');
  render(h(SimpleStudio,{apiBase:'/api',initialState:wirya}));
  await screen.findByRole('heading',{name:'اسم محلك إيه؟'});
  next();next();next();
  expect(screen.getByText(/بنكتب كلام الموقع/)).toBeTruthy();
  expect(screen.queryByText(/ويفضل يتباع عادي في الكاشير/)).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'اعرف أكتر'}));
  expect(screen.getByText(/ويفضل يتباع عادي في الكاشير/)).toBeTruthy();
 });
 it('previews a page as the server renders it and says whether it is live',async()=>{
  lang('ar');
  routes['POST /site/simple/preview']=b=>({json:{html:'<!doctype html><html><body><a class="mz-link-plain" href="/shop">'+(b as {language:string}).language+'</a></body></html>',status:'published',draft:false}});
  const built:SimpleState={...wirya,built:true,answers:{name:{ar:'وريا'},languages:['ar','en'],activity:'retail',sells:{products:true,services:false,track:false,accounts:false}},
   pages:[{id:'h',slug:'home',role:'home',kit_state:'owner',status:'published',is_home:true,has_draft:false},{id:'s',slug:'shop',role:'shop',kit_state:'untouched',status:'draft',is_home:false,has_draft:true}]};
  routes['GET /site/pages']=()=>({json:{items:[{id:'h',slug:'home',titles:{ar:'وريا',en:'Wirya'}},{id:'s',slug:'shop',titles:{ar:'المتجر',en:'Shop'}}]}});
  render(h(SimpleStudio,{apiBase:'/api',initialState:built}));
  fireEvent.click(await screen.findByRole('button',{name:'اتفرّج على موقعك'}));
  expect(await screen.findByText('منشورة: ده اللي الناس شايفاه')).toBeTruthy();
  expect(screen.getByRole('tab',{name:'وريا'})).toBeTruthy();
  const frame=await screen.findByTitle('معاينة الصفحة') as HTMLIFrameElement;
  expect(frame.getAttribute('sandbox')).toBe('allow-same-origin');
  expect(frame.getAttribute('srcdoc')).toContain('mz-link-plain');
  expect(calls.find(c=>c.path==='/site/simple/preview')!.body).toMatchObject({page_id:'h',language:'ar'});
  fireEvent.click(screen.getByRole('tab',{name:'المتجر'}));
  expect(await screen.findByText('مسودة: محدش يشوفها غيرك')).toBeTruthy();
 });
 it('turns the opt-in off from «المزيد»',async()=>{
  lang('ar');
  routes['PUT /site/simple/opt-in']=()=>({json:{opted_in:false,env:true,enabled:true}});
  render(h(SimpleStudio,{apiBase:'/api',initialState:wirya}));
  await screen.findByRole('heading',{name:'اسم محلك إيه؟'});
  fireEvent.click(screen.getByRole('button',{name:/المزيد: الوضع المتقدّم/}));
  fireEvent.click(screen.getByRole('menuitem',{name:/ارجع للاستوديو العادي/}));
  await waitFor(()=>expect(screen.getByRole('status').textContent).toContain('إعدادات السيرفر'));
  expect(calls.find(c=>c.method==='PUT')!.body).toEqual({enabled:false});
 });
});

describe('the front door',()=>{
 it('opens the Simple Studio when the server says it is on',async()=>{
  lang('ar');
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
  lang('en');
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
  lang('ar');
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
  lang('en');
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
  lang('ar');
  routes['GET /site/module-settings/inventory/simple/products']=()=>({json:{items:[{id:'p1',name:'ماوس',name_en:null,price:'295',image_url:null,has_image_record:false,on_site:false,category_id:null,subcategory_id:null}],total:1,page:1,pages:1}});
  routes['PUT /site/module-settings/inventory/simple/products']=()=>({json:{on_site_count:1,changed:1,unchanged:0,dropped_inactive:[],categories_added:[]}});
  const client=createSimpleClient({baseUrl:'/api'});
  render(h(ProductPicker,{client,switches,onClose:()=>{}}));
  const sw=await screen.findByRole('switch',{name:'يظهر في الموقع'});
  await act(async()=>{fireEvent.click(sw)});
  const put=calls.find(c=>c.method==='PUT')!;
  expect(put.body).toEqual({consent_version:switches.consent_version,wording:'mizan.simple-studio.products.v2',changes:[{product_id:'p1',on_site:true}]});
  await waitFor(()=>expect((screen.getByRole('switch',{name:'يظهر في الموقع'}) as HTMLInputElement).checked).toBe(true));
  routes['PUT /site/module-settings/inventory/simple/products']=()=>({status:500,json:{}});
  await act(async()=>{fireEvent.click(screen.getByRole('switch',{name:'يظهر في الموقع'}))});
  await waitFor(()=>expect(screen.getByRole('alert').textContent).toBe('المنتج اتساب زي ما هو. جرّب تاني.'));
  expect((screen.getByRole('switch',{name:'يظهر في الموقع'}) as HTMLInputElement).checked).toBe(true);
 });
 it('keeps a controlled medicine off the site and says so, and says how a prescription one shows',async()=>{
  const row=(id:string,name:string,medicine:string|null,on_site:boolean)=>({id,name,name_en:null,price:'60',image_url:null,has_image_record:false,on_site,category_id:null,subcategory_id:null,medicine});
  routes['GET /site/module-settings/inventory/simple/products']=()=>({json:{items:[row('p1','ترامادول','controlled',false),row('p2','أوجمنتين','prescription',true),row('p3','بنادول',null,true)],total:3,page:1,pages:1}});
  lang('ar');
  render(h(ProductPicker,{client:createSimpleClient({baseUrl:'/api'}),switches,onClose:()=>{}}));
  expect((await screen.findByText('ترامادول')).closest('li')!.textContent).toContain('دوا مراقب، مش بيظهر في الموقع');
  expect(screen.getByText('أوجمنتين').closest('li')!.textContent).toContain('بروشتة: بيظهر في الموقع من غير طلب');
  expect((screen.getAllByRole('switch') as HTMLInputElement[]).map(b=>[b.checked,b.disabled])).toEqual([[false,true],[true,false],[true,false]]);
 });
 it('lists the products of a filter and a search',async()=>{
  routes['GET /site/module-settings/inventory/simple/products']=()=>({json:{items:[],total:0,page:1,pages:1}});
  const client=createSimpleClient({baseUrl:'/api'});
  lang('ar');
  render(h(ProductPicker,{client,switches,onClose:()=>{}}));
  await waitFor(()=>expect(calls.some(c=>c.path.startsWith('/site/module-settings/inventory/simple/products?filter=all'))).toBe(true));
  fireEvent.click(screen.getByRole('button',{name:'من غير صورة'}));
  await waitFor(()=>expect(calls.some(c=>c.path.includes('filter=no_photo'))).toBe(true));
 });
});
