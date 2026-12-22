// @vitest-environment jsdom
import {describe,it,expect,beforeEach,afterEach,vi} from 'vitest';
import {createElement as h} from 'react';
import {render,fireEvent,cleanup,waitFor,screen,within} from '@testing-library/react';
import SimpleStudio from './SimpleStudio';
import {setUILang} from '../studio/uiStrings';
import type {SimpleState} from './simpleApi';
import type {MenuView,TranslationsView} from './menuModel';
import type {PublishState} from './publishModel';
import {VIEW} from './menuFixture';

// Typed mocks of GET/PUT /site/simple/menu and /site/simple/translations (ADR-017 Phase 3).
const built:SimpleState={enabled:true,built:true,kit_version:1,state_token:'a'.repeat(64),live:true,
 answers:{name:{ar:'ريم',en:'Reem'},whatsapp:'01067790350',languages:['ar','en'],activity:'retail',sells:{products:true,services:false,track:true,accounts:false}},
 prefill:{name:'ريم',phone:'01067790350',has_inventory:true,has_helpdesk:false,product_count:6,category_count:2},
 pages:[{id:'1',slug:'home',role:'home',kit_state:'untouched',status:'published',is_home:true,has_draft:false}]};
const publishState:PublishState={live:true,public_url:'https://reem-c.shop.test/site/reem/',published:true,pending:[],chrome:{pending:false,conflict:false},skipped:[],home:null,
 checklist:[{id:'translation',level:'can_wait',ok:false,count:1,count_ar:0,fix:{kind:'simple',screen:'translate'}},
            {id:'menu',level:'can_wait',ok:false,count:3,unlinked:['تتبع الصيانة'],fix:{kind:'simple',screen:'menu'}}],
 blocking:[],audience_version:'mizan.site-audience.connected-data.v1',state_token:'c'.repeat(64)};
const translations:TranslationsView={languages:['ar','en'],token:'d'.repeat(64),live:true,items:[
 {id:'n:1:n_h:en:text',kind:'node',page_id:'1',page:{slug:'home',titles:{ar:'الرئيسية',en:'Home'}},type:'heading',key:'text',from:'ar',to:'en',source:'عرض الأسبوع',html:false,node_id:'n_h'},
]};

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
  'GET /site/simple/translations':()=>({json:translations}),
  'PUT /site/simple/translations':()=>({json:{...translations,items:[],token:'e'.repeat(64),saved:1}}),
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

const puts=()=>calls.filter(c=>c.method==='PUT'&&c.path==='/site/simple/menu');

describe('the menu and page bottom',()=>{
 it('shows the menu on the ready screen; unticking a page saves the draft',async()=>{
  setUILang('ar');
  render(h(SimpleStudio,{apiBase:'/api',initialState:built}));
  const summary=await screen.findByRole('region',{name:'القائمة فوق'});
  expect(within(summary).getByText('التغيير بيظهر للناس لما تنشر.',{exact:false})).toBeTruthy();
  fireEvent.click(within(summary).getByRole('checkbox',{name:'تواصل معنا'}));
  await waitFor(()=>expect(puts().length).toBe(1),{timeout:2000});
  const body=puts()[0].body as {header:{links:{href:string}[]};token:string};
  expect(body.token).toBe('t'.repeat(64));
  expect(body.header.links.map(l=>l.href)).toEqual(['/','/shop']);
 });

 it('arranges the menu: tick a page, move it with the arrows, name it in English, add WhatsApp to the bottom',async()=>{
  setUILang('ar');
  render(h(SimpleStudio,{apiBase:'/api',initialState:built}));
  fireEvent.click(await screen.findByRole('button',{name:'رتّب القائمة وآخر الصفحة'}));
  await screen.findByRole('heading',{name:/^القائمة/});
  const menu=screen.getByRole('list',{name:'القائمة'});
  fireEvent.click(within(menu).getByRole('checkbox',{name:'اعرض «تتبع الصيانة»'}));
  const rows=()=>within(screen.getByRole('list',{name:'القائمة'})).getAllByRole('listitem');
  const track=rows()[3];
  fireEvent.click(within(track).getByRole('button',{name:'لفوق'}));
  fireEvent.change(within(rows()[2]).getByRole('textbox',{name:'الاسم بالإنجليزي'}),{target:{value:'Repair tracking'}});
  await waitFor(()=>expect(puts().length).toBeGreaterThan(0),{timeout:2000});
  const last=()=>puts()[puts().length-1].body as {header:{links:{href:string;labels:{en?:string}}[]};footer:{links:{href:string}[]}};
  await waitFor(()=>expect(last().header.links.map(l=>l.href)).toEqual(['/','/shop','/track','/contact']),{timeout:2000});
  expect(last().header.links[2].labels.en).toBe('Repair tracking');
  await waitFor(()=>expect(screen.getByText('اتحفظت، وهتظهر للناس لما تنشر')).toBeTruthy());
  // The keyboard alternative: the handle moves its row with the arrow keys.
  fireEvent.keyDown(within(rows()[2]).getByRole('button',{name:'اسحب لترتيب، أو استعمل الأسهم'}),{key:'ArrowUp'});
  expect(within(rows()[1]).getByDisplayValue('تتبع الصيانة')).toBeTruthy();
  fireEvent.click(screen.getByRole('tab',{name:'آخر الصفحة'}));
  fireEvent.click(within(screen.getByRole('list',{name:'روابط آخر الصفحة'}).parentElement!).getByRole('button',{name:/أضف رابط/}));
  fireEvent.click(screen.getByRole('button',{name:/^واتساب/}));
  fireEvent.click(screen.getByRole('button',{name:'أضف'}));
  await waitFor(()=>expect(last().footer.links.map(l=>l.href)).toEqual(['/policies','https://wa.me/201067790350']),{timeout:2000});
  fireEvent.click(screen.getByRole('button',{name:'رجوع لموقعك'}));
  await screen.findByRole('region',{name:'القائمة فوق'});
 });

 it('says plainly when the advanced Studio changed the menu under the draft',async()=>{
  setUILang('ar');
  routes['GET /site/simple/menu']=()=>({json:{...VIEW,draft:true,conflict:true}});
  routes['POST /site/simple/menu/discard']=()=>({json:{...VIEW}});
  render(h(SimpleStudio,{apiBase:'/api',initialState:built}));
  fireEvent.click(await screen.findByRole('button',{name:'رتّب القائمة وآخر الصفحة'}));
  const alert=await screen.findByRole('alert');
  expect(alert.textContent).toContain('الوضع المتقدّم');
  fireEvent.click(within(alert).getByRole('button',{name:'ارجع للي منشور'}));
  await waitFor(()=>expect(calls.some(c=>c.method==='POST'&&c.path==='/site/simple/menu/discard')).toBe(true));
 });
});

describe('fixing in place from the checklist',()=>{
 it('translates a text beside its Arabic and comes back to the checklist with a button',async()=>{
  setUILang('ar');
  render(h(SimpleStudio,{apiBase:'/api',initialState:built}));
  fireEvent.click(await screen.findByRole('button',{name:'انشر'}));
  await screen.findByText('نص واحد لسه مش مترجم');
  // Nothing orange is hidden: there is an orange item, so the note shows.
  expect(screen.getByText('الحاجات اللي عليها علامة برتقاني مش بتمنع النشر. تقدر تنشر دلوقتي وتكمّلها وقت ما تحب.')).toBeTruthy();
  expect(screen.getByText('صفحة «تتبع الصيانة» مش في القائمة')).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'ترجم'}));
  await screen.findByText('عرض الأسبوع');
  fireEvent.click(screen.getByRole('button',{name:'انسخ من العربي'}));
  const box=screen.getByRole('textbox',{name:'بالإنجليزي'}) as HTMLTextAreaElement;
  expect(box.value).toBe('عرض الأسبوع');
  fireEvent.change(box,{target:{value:'Offer of the week'}});
  fireEvent.click(screen.getByRole('button',{name:'احفظ'}));
  await screen.findByText('✓ اتحفظت كمسودة');
  const put=calls.find(c=>c.method==='PUT'&&c.path==='/site/simple/translations')!;
  expect(put.body).toEqual({token:'d'.repeat(64),changes:[{id:'n:1:n_h:en:text',value:'Offer of the week'}]});
  fireEvent.click(screen.getByRole('button',{name:'رجوع لقبل ما تنشر'}));
  await screen.findByText('قبل ما تنشر');
 });

 it('hides the orange note when nothing is orange, and opens the menu screen from its item',async()=>{
  setUILang('ar');
  routes['GET /site/simple/publish']=()=>({json:{...publishState,checklist:[{id:'menu',level:'can_wait',ok:true,count:3,fix:{kind:'simple',screen:'menu'}}]}});
  render(h(SimpleStudio,{apiBase:'/api',initialState:built}));
  fireEvent.click(await screen.findByRole('button',{name:'انشر'}));
  await screen.findByText('القائمة فوق: 3 روابط');
  expect(screen.queryByText(/علامة برتقاني/)).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'رتّب'}));
  await screen.findByRole('button',{name:'رجوع لقبل ما تنشر'});
  expect(screen.getByRole('list',{name:'القائمة'})).toBeTruthy();
 });
});
