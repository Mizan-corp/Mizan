// @vitest-environment jsdom
import {describe,it,expect,beforeEach,afterEach,vi} from 'vitest';
import {createElement as h} from 'react';
import {render,fireEvent,cleanup,waitFor,screen,act} from '@testing-library/react';
import SimpleStudio from './SimpleStudio';
import {setUILang} from '../studio/uiStrings';
import {rememberSimpleLang} from './simpleStrings';
import type {SimpleState} from './simpleApi';
import type {CheckItem,PublishState} from './publishModel';

// Typed mocks of GET/POST /site/simple/publish (ADR-017 D5): the same shapes the backend tests pin.
const built:SimpleState={enabled:true,built:true,kit_version:1,state_token:'a'.repeat(64),live:false,
 answers:{name:{ar:'وريا',en:'Wirya'},whatsapp:'01067790350',languages:['ar','en'],activity:'retail',sells:{products:true,services:false,track:false,accounts:false}},
 prefill:{name:'وريا',phone:'01067790350',has_inventory:true,has_helpdesk:false,product_count:6,category_count:2},
 pages:[{id:'h',slug:'home',role:'home',kit_state:'untouched',status:'draft',is_home:false,has_draft:true},
        {id:'s',slug:'shop',role:'shop',kit_state:'untouched',status:'draft',is_home:false,has_draft:true}]};
const ADDRESS='https://wirya-c.allmizan.live/site/wirya/';
const checklist:CheckItem[]=[
 {id:'products',level:'must',ok:true,count:6,categories:2,fix:{kind:'erp',path:'/products'}},
 {id:'prices',level:'can_wait',ok:true,count:null,fix:{kind:'simple',screen:'answers'}},
 {id:'photos',level:'can_wait',ok:false,count:2,fix:{kind:'erp',path:'/products'}},
 {id:'translation',level:'can_wait',ok:false,count:6,count_ar:0,fix:{kind:'simple',screen:'translate'}},
 {id:'phone',level:'can_wait',ok:true,count:null,value:'01067790350',wa:'201067790350',fix:{kind:'simple',screen:'answers'}},
 {id:'pages',level:'can_wait',ok:true,count:2,pending:2,missing:[],home:true,fix:{kind:'simple',screen:'rebuild'}},
 {id:'links',level:'can_wait',ok:true,count:0,fix:{kind:'advanced',page_id:null}},
];
const before:PublishState={live:false,public_url:ADDRESS,published:false,
 pending:[{id:'s',slug:'shop',role:'shop',titles:{ar:'المتجر'},reason:'new',private:false},{id:'h',slug:'home',role:'home',titles:{ar:'الرئيسية'},reason:'new',private:false}],
 skipped:[],home:{id:'h',slug:'home'},checklist,blocking:[],audience_version:'mizan.site-audience.connected-data.v1',state_token:'c'.repeat(64)};
const after:PublishState={...before,live:true,published:true,pending:[],home:null,state_token:'d'.repeat(64)};

type Call={method:string;path:string;body:unknown};
let calls:Call[]=[];
let routes:Record<string,(body:unknown)=>{status?:number;json:unknown}>={};
const json=(status:number,data:unknown)=>new Response(JSON.stringify(data),{status,headers:{'Content-Type':'application/json'}});
beforeEach(()=>{
 calls=[];
 routes={
  'GET /auth/me':()=>({json:{permissions:['site.design','inventory']}}),
  'GET /site/module-settings/inventory/simple':()=>({status:404,json:{}}),
  'GET /site/module-settings/inventory/choices':()=>({json:{products:{items:[]},categories:{items:[]}}}),
  'GET /site/settings':()=>({json:{value:{}}}),
  'GET /site/simple/publish':()=>({json:before}),
  'POST /site/simple/publish':()=>({json:{...after,result:'published',home:{id:'h',slug:'home'},
   pages:[{id:'s',slug:'shop',role:'shop',reason:'new',public:true,steps:['published','connected']},{id:'h',slug:'home',role:'home',reason:'new',public:true,steps:['published','connected']}]}}),
 };
 vi.stubGlobal('fetch',vi.fn(async(input:string|URL|Request,init?:RequestInit)=>{
  const url=String(input).replace(/^\/api/,'');
  const method=init?.method??'GET';
  calls.push({method,path:url,body:init?.body?JSON.parse(String(init.body)):undefined});
  const r=routes[method+' '+url.split('?')[0]];
  if(!r)return json(404,{detail:'not mocked'});
  const out=r(undefined);return json(out.status??200,out.json);
 }));
 vi.stubGlobal('matchMedia',(q:string)=>({matches:q.includes('reduce'),media:q,addEventListener(){},removeEventListener(){}}));
 vi.stubGlobal('scrollTo',()=>{});
 try{localStorage.clear()}catch{/* jsdom */}
});
afterEach(()=>{cleanup();vi.unstubAllGlobals();setUILang('en')});

async function openChecklist(title='كله تمام، وفيه حاجتين تقدر تكمّلها بعدين'){
 render(h(SimpleStudio,{apiBase:'/api',initialState:built}));
 await waitFor(()=>expect(screen.getByText('لسه مش منشور: محدش شايفه غيرك')).toBeTruthy());
 fireEvent.click(screen.getByRole('button',{name:'انشر'}));
 await waitFor(()=>expect(screen.getByRole('heading',{name:title})).toBeTruthy());
}

describe('one-button publish',()=>{
 it('shows the plain checklist with a fix beside each item',async()=>{
  setUILang('ar');
  await openChecklist();
  expect(screen.getByText('قبل ما تنشر')).toBeTruthy();
  expect(screen.getByText('المنتجات ظاهرة: 6 منتجات في فئتين')).toBeTruthy();
  expect(screen.getByText('6 نصوص لسه مش مترجمة')).toBeTruthy();
  expect(screen.getByText('هتظهر بالعربي في الصفحة الإنجليزي')).toBeTruthy();
  // Fixed in place (Phase 3): the Simple Studio's own screen, not the advanced Studio.
  expect(screen.getByRole('button',{name:'ترجم'})).toBeTruthy();
  const photos=screen.getByRole('link',{name:'ضيف صور'}) as HTMLAnchorElement;
  expect([photos.getAttribute('href'),photos.target]).toEqual(['/products','_blank']);
  expect((screen.getByRole('link',{name:'جرّب'}) as HTMLAnchorElement).href).toMatch(/^https:\/\/wa\.me\/201067790350/);
  expect(screen.getByText('الحاجات اللي عليها علامة برتقاني مش بتمنع النشر. تقدر تنشر دلوقتي وتكمّلها وقت ما تحب.')).toBeTruthy();
  expect(screen.getByText(/من غير تسجيل دخول/)).toBeTruthy();
  expect((screen.getByRole('button',{name:'انشر الموقع'}) as HTMLButtonElement).disabled).toBe(false);
 });

 it('publishes with the audience wording, then gives the address to share',async()=>{
  setUILang('ar');
  await openChecklist();
  await act(async()=>{fireEvent.click(screen.getByRole('button',{name:'انشر الموقع'}))});
  const post=calls.find(c=>c.method==='POST'&&c.path==='/site/simple/publish')!;
  expect(post.body).toEqual({audience_version:'mizan.site-audience.connected-data.v1',state_token:'c'.repeat(64)});
  await waitFor(()=>expect(screen.getByRole('heading',{name:'موقعك اتنشر'})).toBeTruthy());
  expect(screen.getByText('كل التعديلات منشورة')).toBeTruthy();
  expect(screen.getByText(ADDRESS)).toBeTruthy();
  const wa=screen.getByRole('link',{name:'ابعته لعملائك على واتساب'}) as HTMLAnchorElement;
  expect(decodeURIComponent(wa.href)).toContain('ده موقع وريا: اطلب أونلاين والدفع عند الاستلام '+ADDRESS);
  expect((screen.getByRole('link',{name:'انشره على فيسبوك'}) as HTMLAnchorElement).href).toContain('facebook.com/sharer');
  expect((screen.getByRole('link',{name:'افتحه زي العميل'}) as HTMLAnchorElement).href).toBe(ADDRESS);
  const writeText=vi.fn(async()=>{});
  Object.assign(navigator,{clipboard:{writeText}});
  fireEvent.click(screen.getByRole('button',{name:'انسخ'}));
  expect(writeText).toHaveBeenCalledWith(ADDRESS);
  routes['GET /site/simple/publish']=()=>({json:after});
  fireEvent.click(screen.getByRole('button',{name:'ارجع لموقعك'}));
  await waitFor(()=>expect(screen.getAllByText('كل التعديلات منشورة').length).toBeGreaterThan(0));
  expect(screen.getByText('موقعك منشور')).toBeTruthy();
 });

 it('says which page stopped it, and that nothing was published',async()=>{
  setUILang('ar');
  routes['POST /site/simple/publish']=()=>({status:422,json:{detail:'مقدرناش ننشر صفحة «المتجر»، فما نشرناش أي صفحة والموقع زي ما هو.',page:{id:'s',slug:'shop'},reason:'x'}});
  await openChecklist();
  await act(async()=>{fireEvent.click(screen.getByRole('button',{name:'انشر الموقع'}))});
  await waitFor(()=>expect(screen.getByRole('alert').textContent).toContain('ما نشرناش أي صفحة'));
  expect((screen.getByRole('link',{name:'صلّح الصفحة'}) as HTMLAnchorElement).getAttribute('href')).toBe('/?page=s');
  expect((screen.getByRole('button',{name:'انشر الموقع'}) as HTMLButtonElement).disabled).toBe(false);
 });

 it('checks again when the site changed somewhere else',async()=>{
  setUILang('ar');
  routes['POST /site/simple/publish']=()=>({status:409,json:{detail:'الموقع اتغيّر من مكان تاني. افتح تاني'}});
  await openChecklist();
  const gets=calls.filter(c=>c.method==='GET'&&c.path==='/site/simple/publish').length;
  await act(async()=>{fireEvent.click(screen.getByRole('button',{name:'انشر الموقع'}))});
  await waitFor(()=>expect(screen.getByText('الموقع اتغيّر من مكان تاني. راجعنا القايمة تاني، انشر لما تكون جاهز.')).toBeTruthy());
  expect(calls.filter(c=>c.method==='GET'&&c.path==='/site/simple/publish').length).toBeGreaterThan(gets);
  expect(screen.queryByRole('alert')).toBeNull();
 });

 it('lets the owner leave his services off the site, and publish',async()=>{
  setUILang('ar');
  const asked:CheckItem={id:'services',level:'must',ok:false,count:0,module:true,catalog:true,existing:2,agree:true,may_hide:true,fix:{kind:'action',action:'services'}};
  const off:CheckItem={...asked,level:'can_wait',ok:true,may_hide:false,off:true,in_menu:true};
  routes['GET /site/simple/publish']=()=>({json:{...before,checklist:[...checklist,asked],blocking:['services']}});
  routes['POST /site/simple/services/off']=()=>{
   routes['GET /site/simple/publish']=()=>({json:{...before,checklist:[...checklist,off]}});
   return {json:{shown:false}};
  };
  await openChecklist('فيه حاجة لازم تتصلّح قبل النشر');
  expect((screen.getByRole('button',{name:'انشر الموقع'}) as HTMLButtonElement).disabled).toBe(true);
  await act(async()=>{fireEvent.click(screen.getByRole('button',{name:'مش عايز أعرضها'}))});
  expect(calls.at(-2)).toMatchObject({method:'POST',path:'/site/simple/services/off',body:{state_token:'c'.repeat(64)}});
  expect(screen.getByText('خدماتك مش هتظهر في الموقع')).toBeTruthy();
  expect(screen.queryByRole('button',{name:'مش عايز أعرضها'})).toBeNull();
  // The page made for them is still in the menu: out of it, and back, from the same line.
  const inMenu=(shown:boolean)=>()=>{
   routes['GET /site/simple/publish']=()=>({json:{...before,checklist:[...checklist,{...off,in_menu:shown,taken_out:!shown}]}});
   return {json:{shown}};
  };
  routes['POST /site/simple/services/menu']=inMenu(false);
  await act(async()=>{fireEvent.click(screen.getByRole('button',{name:'شيلها من القائمة'}))});
  expect(calls.at(-2)).toMatchObject({path:'/site/simple/services/menu',body:{state_token:'c'.repeat(64),shown:false}});
  routes['POST /site/simple/services/menu']=inMenu(true);
  await act(async()=>{fireEvent.click(screen.getByRole('button',{name:'رجّعها للقائمة'}))});
  expect(calls.at(-2)).toMatchObject({body:{shown:true}});
  expect(screen.getByRole('button',{name:'شيلها من القائمة'})).toBeTruthy();
  expect(screen.getByRole('button',{name:'اعرضها في الموقع'})).toBeTruthy();
  expect((screen.getByRole('button',{name:'انشر الموقع'}) as HTMLButtonElement).disabled).toBe(false);
 });

 it('keeps the button off while a red item is open',async()=>{
  setUILang('ar');
  routes['GET /site/simple/publish']=()=>({json:{...before,blocking:['pages'],checklist:[{id:'pages',level:'must',ok:false,count:1,missing:['product'],home:true,fix:{kind:'simple',screen:'rebuild'}}]}});
  render(h(SimpleStudio,{apiBase:'/api',initialState:built}));
  await waitFor(()=>expect(screen.getByText('لسه مش منشور: محدش شايفه غيرك')).toBeTruthy());
  fireEvent.click(screen.getByRole('button',{name:'انشر'}));
  await waitFor(()=>expect(screen.getByRole('heading',{name:'فيه حاجة لازم تتصلّح قبل النشر'})).toBeTruthy());
  expect(screen.getByText('صفحة المنتج ناقصة')).toBeTruthy();
  expect((screen.getByRole('button',{name:'انشر الموقع'}) as HTMLButtonElement).disabled).toBe(true);
  // «صلّح» on a Simple screen opens it: «حدّث من بياناتي» makes the missing page.
  fireEvent.click(screen.getByRole('button',{name:'صلّح'}));
  await waitFor(()=>expect(screen.queryByText('قبل ما تنشر')).toBeNull());
 });

 it('speaks English when the Studio is in English',async()=>{
  setUILang('en');rememberSimpleLang('en');
  routes['GET /site/simple/publish']=()=>({json:{...before,published:true,pending:before.pending}});
  render(h(SimpleStudio,{apiBase:'/api',initialState:built}));
  await waitFor(()=>expect(screen.getByText('Two changes not published yet')).toBeTruthy());
  fireEvent.click(screen.getByRole('button',{name:'Publish'}));
  await waitFor(()=>expect(screen.getByRole('heading',{name:'All good, with two things you can finish later'})).toBeTruthy());
  expect(screen.getByText('6 texts are not translated yet')).toBeTruthy();
  expect(screen.getByRole('button',{name:'Publish the changes (2)'})).toBeTruthy();
 });
});
