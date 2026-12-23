// @vitest-environment jsdom
import {describe,it,expect,beforeEach,afterEach,vi} from 'vitest';
import {createElement as h} from 'react';
import {render,fireEvent,cleanup,waitFor,screen,act,within} from '@testing-library/react';
import type {PageNode} from '../../studio/pagetree';
import {setUILang} from '../../studio/uiStrings';
import type {SimpleState} from '../simpleApi';
import Editor,{TOAST_UNDO_MS} from './Editor';
import {findNode,readText,sections} from './editModel';
import kit from './kitPages.fixture.json';

const home=(kit as unknown as {home:PageNode}).home;
const title=sections(home)[0].children![0].children![0];
const cardsRow=sections(home)[4];
const state:SimpleState={enabled:true,built:true,kit_version:1,state_token:'a'.repeat(64),live:false,
 answers:{languages:['ar','en'],activity:'retail'} as never,
 pages:[{id:'pg-home',slug:'home',role:'home',kit_state:'untouched',status:'draft',is_home:false,has_draft:true},
  {id:'pg-pol',slug:'policies',role:'policies',kit_state:'untouched',status:'draft',is_home:false,has_draft:true}]};
const names=new Map([['home',{ar:'الرئيسية',en:'Home'}],['policies',{ar:'السياسات',en:'Policies'}]]);

type Call={method:string;path:string;body:unknown};
let calls:Call[]=[];
let routes:Record<string,(body:unknown)=>{status?:number;json:unknown}>={};
const json=(status:number,data:unknown)=>new Response(JSON.stringify(data),{status,headers:{'Content-Type':'application/json'}});
let token=0;
// The server's drawing of a tree: every node as <div id class="mz-node">, a product card for the
// home page's card row (its node id is in `products`).
function draw(tree:PageNode,lang:'ar'|'en'):string{
 const inner=(n:PageNode):string=>{
  const c=(n.content?.[lang]??{}) as Record<string,string>;
  const body=n.type==='heading'?`<h2 class="mz-heading">${c.text??''}</h2>`:n.type==='text'?`<div class="mz-text">${c.html??''}</div>`:n.type==='button'?`<a class="mz-button" href="${c.href??''}">${c.label??''}</a>`:n.type==='image'?`<img class="mz-image" src="${c.src??''}" alt="${c.alt??''}">`
   :n.card?`<div id="n_card_p1" class="mz-node"><h3 class="mz-heading">ماوس</h3><div class="mz-addcart"><button disabled>أضف</button></div></div>`:(n.children??[]).map(inner).join('');
  return `<div id="${n.id}" class="mz-node">${body}</div>`;
 };
 return `<!DOCTYPE html><html><head></head><body><header class="mz-site-header"><a href="/policies">السياسات</a></header>${inner(tree)}</body></html>`;
}
function baseRoutes(){
 token=0;
 routes={
  'GET /site/simple/publish':()=>({json:{live:false,public_url:null,published:false,pending:[],skipped:[],home:null,checklist:[],blocking:[],audience_version:'v',state_token:'s'}}),
  'GET /site/pages/pg-home':()=>({json:{id:'pg-home',slug:'home',titles:{ar:'الرئيسية',en:'Home'},status:'draft',has_draft:true,published:false,draft_tree:home,published_tree:null,edit_token:'t0'}}),
  'GET /site/pages/pg-pol':()=>({json:{id:'pg-pol',slug:'policies',titles:{ar:'السياسات',en:'Policies'},status:'draft',has_draft:true,published:false,draft_tree:home,published_tree:null,edit_token:'p0'}}),
  'POST /site/simple/preview':b=>{const body=b as {tree:PageNode;language:'ar'|'en'};return {json:{html:draw(body.tree,body.language),status:'draft',draft:true,products:{n_card_p1:'p1'}}}},
  'PUT /site/pages/pg-home/draft':b=>({json:{id:'pg-home',slug:'home',titles:{},status:'draft',has_draft:true,published:false,draft_tree:(b as {tree:PageNode}).tree,published_tree:null,edit_token:'t'+(++token)}}),
  'GET /products/p1':()=>({json:{id:'p1',name:'ماوس لوجيتك',name_en:'Logitech mouse',retail_price:'295.00',image_url:null}}),
  'PUT /products/p1':b=>({json:{id:'p1',name:'ماوس لوجيتك',name_en:'Logitech mouse',retail_price:(b as {retail_price:string}).retail_price,image_url:null}}),
  'GET /site/module-settings/inventory/simple':()=>({json:{consent_version:'mizan.inventory-website-cards.experimental.v5',wording:'w',recorded_schema:4,show_prices:true,show_images:true,currency:'EGP',on_site:['p1'],counts:{active:1,on_site:1,no_photo:1},limit:200,needs_align:[],public_ready:true}}),
  'PUT /site/module-settings/inventory/simple/products':()=>({json:{on_site_count:0,changed:1,unchanged:0,dropped_inactive:0,categories_added:0}}),
  'GET /site/simple/sections':()=>({json:{kinds:['products','category','categories','services','banner','why','reviews','faq','hours','whatsapp'].map(kind=>({kind,group:'yours',reason:kind==='services'?'الدعم الفني مش مفعّل في مساحة العمل دي.':null})),
   data:{languages:['ar','en'],products:[{id:'p1',name:'ماوس',name_en:'Mouse',price:'295',image_url:'/uploads/t/x/product_image/m.webp',category_id:'c1'}],categories:[{id:'c1',name:'ماوسات',count:1}],services:[],whatsapp:'01012345678',pages:['/','/shop','/contact']},
   limits:{card_sections:4,fixed_cards:12,counts:[2,4,6]},starter:[]}}),
  'POST /site/simple/sections/why':()=>({json:{kind:'why',rows:[{id:'n_newwhyrow000001',type:'columns',settings:{},content:{},children:[{id:'n_newwhycol000001',type:'column',settings:{},content:{},children:[
   {id:'n_newwhyhead00001',type:'heading',settings:{desktop:{level:2}},content:{ar:{text:'ليه تشتري مننا'},en:{text:'Why buy from us'}}}]}]}]}}),
  'GET /site/media':()=>({json:{items:[{id:'m1',url:'/uploads/hero.jpg',size:10,content_type:'image/jpeg',name:'hero',created_at:null}],total_bytes:10}}),
 };
}
beforeEach(()=>{
 calls=[];baseRoutes();
 vi.stubGlobal('fetch',vi.fn(async(input:string|URL|Request,init?:RequestInit)=>{
  const url=String(input).replace(/^\/api/,'');
  const method=init?.method??'GET';
  const body=init?.body&&typeof init.body==='string'?JSON.parse(init.body):undefined;
  calls.push({method,path:url,body});
  const r=routes[method+' '+url.split('?')[0]];
  if(!r)return json(404,{detail:'not mocked'});
  const out=r(body);return json(out.status??200,out.json);
 }));
 vi.stubGlobal('matchMedia',(q:string)=>({matches:q.includes('reduce'),media:q,addEventListener(){},removeEventListener(){}}));
 vi.stubGlobal('scrollTo',()=>{});vi.stubGlobal('scrollBy',()=>{});
 try{localStorage.clear();sessionStorage.clear()}catch{/* jsdom */}
 setUILang('ar');
});
afterEach(()=>{cleanup();vi.unstubAllGlobals();setUILang('en')});

/** jsdom does not load srcdoc: write the drawn page into the frame and fire its load. */
async function loadFrame(){
 let frame:HTMLIFrameElement|null=null;
 await waitFor(()=>{frame=document.querySelector('iframe.ed-iframe:not(.on)')??document.querySelector('iframe.ed-iframe');expect(frame).toBeTruthy()});
 const f=frame!;
 const doc=f.contentDocument!;
 doc.open();doc.write(f.getAttribute('srcdoc')??'');doc.close();
 await act(async()=>{fireEvent.load(f)});
 return doc;
}
/** The page drawn again after a change: the newest frame, written and loaded. */
async function latestFrame(){
 const before=calls.filter(c=>c.path==='/site/simple/preview').length;
 await waitFor(()=>expect(document.querySelectorAll('iframe.ed-iframe').length+calls.filter(c=>c.path==='/site/simple/preview').length).toBeGreaterThan(before));
 await act(async()=>{await new Promise(r=>setTimeout(r,80))});
 const frames=[...document.querySelectorAll('iframe.ed-iframe')] as HTMLIFrameElement[];
 const f=frames[frames.length-1];
 const doc=f.contentDocument!;
 doc.open();doc.write(f.getAttribute('srcdoc')??'');doc.close();
 await act(async()=>{fireEvent.load(f)});
 return doc;
}
function mount(){return render(h(Editor,{apiBase:'/api',state,names,initialPageId:null,onBack:()=>{},onPublish:()=>{}}))}
const saves=()=>calls.filter(c=>c.method==='PUT'&&c.path==='/site/pages/pg-home/draft');

describe('the on-page editor',()=>{
 it('opens the home page drawn by the server, with the first-run note and the plain status',async()=>{
  mount();
  const doc=await loadFrame();
  expect(doc.getElementById(title.id)).toBeTruthy();
  const drawCall=calls.find(c=>c.path==='/site/simple/preview')!;
  expect(drawCall.body).toMatchObject({page_id:'pg-home',language:'ar',tree:home});
  expect(screen.getByText(/ده موقعك زي ما العميل هيشوفه/)).toBeTruthy();
  await waitFor(()=>expect(screen.getByText('لسه مش منشور: محدش شايفه غيرك')).toBeTruthy());
  expect(screen.getByRole('group',{name:'بتعدّل النسخة'}).textContent).toContain('English');
 });

 it('edits a heading in Arabic with the English beside it, and autosaves the draft with its token',async()=>{
  mount();
  const doc=await loadFrame();
  fireEvent.click(doc.querySelector(`#${title.id} h2`)!);
  const ar=await screen.findByDisplayValue(readText(title,'text','ar'));
  expect(screen.getByDisplayValue(readText(title,'text','en'))).toBeTruthy();
  fireEvent.change(ar,{target:{value:'صيانة اللابتوب في السويس'}});
  expect(doc.querySelector(`#${title.id} h2`)!.textContent).toBe('صيانة اللابتوب في السويس');
  expect(screen.getByText('بيتحفظ…')).toBeTruthy();
  await waitFor(()=>expect(saves().length).toBe(1),{timeout:3000});
  const put=saves()[0].body as {tree:PageNode;expected_token:string};
  expect(put.expected_token).toBe('t0');
  expect(readText(findNode(put.tree,title.id)!,'text','ar')).toBe('صيانة اللابتوب في السويس');
  expect(readText(findNode(put.tree,title.id)!,'text','en')).toBe(readText(title,'text','en'));
  await waitFor(()=>expect(screen.getByText(/^اتحفظ/)).toBeTruthy());
  // the first change also puts the first-run note away
  expect(screen.queryByText(/ده موقعك زي ما العميل هيشوفه/)).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'تمام'}));
  // undo is one step for the whole typing, and is saved too, with the new token
  fireEvent.click(screen.getByRole('button',{name:/تراجع/}));
  await waitFor(()=>expect(saves().length).toBe(2),{timeout:3000});
  const back=saves()[1].body as {tree:PageNode;expected_token:string};
  expect(back.expected_token).toBe('t1');
  expect(readText(findNode(back.tree,title.id)!,'text','ar')).toBe(readText(title,'text','ar'));
 },10000);

 it('says so when the page changed elsewhere, and does not overwrite it',async()=>{
  routes['PUT /site/pages/pg-home/draft']=()=>({status:409,json:{detail:'changed'}});
  mount();
  const doc=await loadFrame();
  fireEvent.click(doc.querySelector(`#${title.id} h2`)!);
  fireEvent.change(await screen.findByDisplayValue(readText(title,'text','ar')),{target:{value:'x'}});
  await waitFor(()=>expect(screen.getByRole('alert').textContent).toContain('اتعدّلت من مكان تاني'),{timeout:3000});
  expect(screen.getByRole('button',{name:'افتحها تاني'})).toBeTruthy();
 },8000);

 it('opens the product sheet from a card: the till price, the photo and «يظهر في الموقع»',async()=>{
  mount();
  const doc=await loadFrame();
  fireEvent.click(doc.querySelector('#n_card_p1 h3')!);
  const price=await screen.findByDisplayValue('295');
  expect(screen.getByText(/ده نفس سعر البيع في المخزن والكاشير/)).toBeTruthy();
  fireEvent.change(price,{target:{value:'٢٦٥'}});
  fireEvent.click(screen.getByRole('button',{name:'تمام'}));
  await waitFor(()=>expect(calls.some(c=>c.method==='PUT'&&c.path==='/products/p1')).toBe(true));
  expect(calls.find(c=>c.method==='PUT'&&c.path==='/products/p1')!.body).toEqual({retail_price:'265'});
  // the page is drawn again so the card shows the new price; no page draft is written
  await waitFor(()=>expect(calls.filter(c=>c.path==='/site/simple/preview').length).toBeGreaterThan(1));
  expect(saves().length).toBe(0);
 });

 it('turns a product off the site through the switches API',async()=>{
  mount();
  const doc=await loadFrame();
  fireEvent.click(doc.querySelector('#n_card_p1')!);
  const sw=await screen.findByRole('switch',{name:/يظهر في الموقع/});
  await waitFor(()=>expect((sw as HTMLInputElement).checked).toBe(true));
  fireEvent.click(sw);
  await waitFor(()=>expect(calls.some(c=>c.method==='PUT'&&c.path==='/site/module-settings/inventory/simple/products')).toBe(true));
  expect(calls.find(c=>c.path==='/site/module-settings/inventory/simple/products'&&c.method==='PUT')!.body).toMatchObject({changes:[{product_id:'p1',on_site:false}],wording:'mizan.simple-studio.products.v2'});
 });

 it('moves and deletes a section, with undo in the note',async()=>{
  mount();
  const doc=await loadFrame();
  const why=sections(home)[6];
  fireEvent.click(doc.getElementById(why.id)!);
  const bar=await screen.findByRole('toolbar');
  fireEvent.click(screen.getByRole('button',{name:'لفوق'}));
  await waitFor(()=>expect(saves().length).toBe(1),{timeout:3000});
  expect(sections((saves()[0].body as {tree:PageNode}).tree)[5].id).toBe(why.id);
  expect(bar).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:/امسح/}));
  expect(screen.getByText('اتمسح القسم')).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'رجّعه'}));
  // back to what is already saved: nothing more to write, and the status says it is saved
  await waitFor(()=>expect(screen.getByText(/^اتحفظ/)).toBeTruthy(),{timeout:3000});
  expect(sections((saves().at(-1)!.body as {tree:PageNode}).tree).some(r=>r.id===why.id)).toBe(true);
 },8000);

 it('keeps the section around a tapped product chosen once its sheet closes',async()=>{
  mount();
  const doc=await loadFrame();
  fireEvent.click(doc.getElementById(cardsRow.id)!.querySelector('h3')!);
  await screen.findByDisplayValue('295');
  fireEvent.click(screen.getAllByRole('button',{name:'اقفل'})[0]);
  expect(await screen.findByRole('toolbar')).toBeTruthy();
  // the home page's few products can go (the shop still lists them all)
  expect(screen.getByRole('button',{name:/امسح/})).toBeTruthy();
 });

 it('puts a photo behind the banner from the site photos',async()=>{
  mount();
  const doc=await loadFrame();
  fireEvent.click(doc.getElementById(sections(home)[0].id)!);
  fireEvent.click(await screen.findByRole('button',{name:/صورة/}));
  fireEvent.click(await screen.findByRole('button',{name:'hero'}));
  await waitFor(()=>expect(saves().length).toBe(1),{timeout:3000});
  const col=(saves()[0].body as {tree:PageNode}).tree.children![0].children![0];
  expect(col.settings.desktop).toMatchObject({background_image:'/uploads/hero.jpg',background_dim:'strong'});
 },8000);

 it('replaces a picture from the site photos and asks what it shows, per language',async()=>{
  const img:PageNode={id:'n_ownerimage00001',type:'image',settings:{},content:{ar:{src:'/uploads/old.png',alt:'صورة'},en:{src:'/uploads/old.png',alt:'Photo'}}};
  const withImage={...home,children:[...home.children!.slice(0,1),{id:'n_ownerrow000001',type:'columns',settings:{},content:{},children:[{id:'n_ownercol000001',type:'column',settings:{},content:{},children:[img]}]},...home.children!.slice(1)]};
  routes['GET /site/pages/pg-home']=()=>({json:{id:'pg-home',slug:'home',titles:{ar:'الرئيسية',en:'Home'},status:'draft',has_draft:true,published:false,draft_tree:withImage,published_tree:null,edit_token:'t0'}});
  mount();
  const doc=await loadFrame();
  fireEvent.click(doc.querySelector('#n_ownerimage00001 img')!);
  expect(await screen.findByText('الصورة فيها إيه؟')).toBeTruthy();
  fireEvent.click(await screen.findByRole('button',{name:'hero'}));
  fireEvent.change(screen.getByDisplayValue('صورة'),{target:{value:'فني بيصلّح لابتوب'}});
  fireEvent.change(screen.getByDisplayValue('Photo'),{target:{value:'A technician repairing a laptop'}});
  await waitFor(()=>expect(saves().length).toBeGreaterThanOrEqual(1),{timeout:3000});
  await waitFor(()=>expect(findNode((saves().at(-1)!.body as {tree:PageNode}).tree,img.id)!.content).toEqual({
   ar:{src:'/uploads/hero.jpg',alt:'فني بيصلّح لابتوب'},en:{src:'/uploads/hero.jpg',alt:'A technician repairing a laptop'}}),{timeout:3000});
 },8000);

 it('adds a ready section from the gallery after the chosen one, and saves it',async()=>{
  mount();
  const doc=await loadFrame();
  const banner=sections(home)[0];
  fireEvent.click(doc.getElementById(banner.id)!);
  // «+ أضف قسم هنا» sits right under the chosen section, inside the page
  await waitFor(()=>expect(doc.querySelector('[data-mzx-add] button')?.textContent).toBe('+ أضف قسم هنا'));
  fireEvent.click(doc.querySelector('[data-mzx-add] button')!);
  await screen.findByText('من منتجاتك وخدماتك');
  // a kind this workspace cannot add says why, and stays out
  fireEvent.click(screen.getByText('الخدمات',{selector:'.gl-item > b'}));
  expect(screen.getByRole('alert').textContent).toContain('الدعم الفني مش مفعّل');
  fireEvent.click(screen.getByText('ليه تشتري مننا',{selector:'.gl-item > b'}));
  fireEvent.click(await screen.findByRole('button',{name:'أضف القسم'}));
  await screen.findByText('اتضاف القسم');
  const post=calls.find(c=>c.path==='/site/simple/sections/why')!;
  expect(post.body).toMatchObject({page_id:'pg-home',at:1,lang:'ar',options:{}});
  await waitFor(()=>expect(saves().length).toBe(1),{timeout:3000});
  const saved=(saves()[0].body as {tree:PageNode}).tree;
  expect(sections(saved)[1].id).toBe('n_newwhyrow000001');
  expect(sections(saved).length).toBe(sections(home).length+1);
  // «رجّعه» takes it out again
  fireEvent.click(screen.getByRole('button',{name:'رجّعه'}));
  await waitFor(()=>expect(saves().length).toBe(2),{timeout:3000});
  expect(sections((saves()[1].body as {tree:PageNode}).tree).length).toBe(sections(home).length);
 },10000);

 it('moves a title band and its cards as one section',async()=>{
  mount();
  const doc=await loadFrame();
  const rows=sections(home);
  fireEvent.click(doc.getElementById(cardsRow.id)!);
  await screen.findByRole('toolbar');
  fireEvent.click(screen.getByRole('button',{name:'لفوق'}));
  await waitFor(()=>expect(saves().length).toBe(1),{timeout:3000});
  const saved=sections((saves()[0].body as {tree:PageNode}).tree).map(r=>r.id);
  const at=saved.indexOf(cardsRow.id);
  expect(saved[at-1]).toBe(rows[3].id);
  expect(saved.length).toBe(rows.length);
 },8000);

 it('keeps «رجّعه» on the screen long enough, and «تراجع» in the bar does the same',async()=>{
  mount();
  const doc=await loadFrame();
  const why=sections(home)[6];
  fireEvent.click(doc.getElementById(why.id)!);
  await screen.findByRole('toolbar');
  fireEvent.click(screen.getByRole('button',{name:/امسح/}));
  expect(screen.getByText('اتمسح القسم')).toBeTruthy();
  // still there after the old 3–5 s
  await act(async()=>{await new Promise(r=>setTimeout(r,3600))});
  expect(screen.getByText('اتمسح القسم')).toBeTruthy();
  expect(TOAST_UNDO_MS).toBeGreaterThanOrEqual(10000);
  // «تراجع» in the bar undoes it too, and puts the note away
  fireEvent.click(screen.getByRole('button',{name:'تراجع'}));
  expect(screen.queryByText('اتمسح القسم')).toBeNull();
  await waitFor(()=>expect(saves().length).toBe(2),{timeout:3000});
  expect(sections((saves()[0].body as {tree:PageNode}).tree).some(r=>r.id===why.id)).toBe(false);
  expect(sections((saves()[1].body as {tree:PageNode}).tree).some(r=>r.id===why.id)).toBe(true);
 },12000);

 it('goes through the examples in turn, skipping the ones kept for now',async()=>{
  const n=(id:string,type:string,content:PageNode['content']={},settings:PageNode['settings']={},children?:PageNode[]):PageNode=>({id,type,settings,content,...(children?{children}:{})});
  const leftovers=n('n_root00000000009','section',{},{},[
   n('n_titlerow0000001','columns',{},{desktop:{columns:1}},[n('n_titlecol0000001','column',{},{desktop:{background:'card'}},[n('n_titlehead000001','heading',{ar:{text:'الرئيسية'}},{desktop:{level:1}})])]),
   n('n_herorow00000001','columns',{},{desktop:{columns:2}},[
    n('n_herotext0000001','column',{},{},[n('n_herop0000000001','text',{en:{html:'<p>Your own words go here. Select any element to make this section yours.</p>'}})]),
    n('n_heroart00000001','column',{},{},[n('n_heroimage000001','image',{en:{alt:'Sculpture'}},{desktop:{art:'sculpture'}})])]),
   n('n_ownrow000000001','columns',{},{desktop:{columns:1}},[n('n_owncol000000001','column',{},{},[n('n_ownline00000001','text',{ar:{html:'<p>فحص مجاني.</p>'}})])])]);
  routes['GET /site/pages/pg-home']=()=>({json:{id:'pg-home',slug:'home',titles:{ar:'الرئيسية',en:'Home'},status:'draft',has_draft:true,published:false,draft_tree:leftovers,published_tree:null,edit_token:'t0'}});
  mount();
  const doc=await loadFrame();
  await waitFor(()=>expect(doc.querySelectorAll('.mzx-starter').length).toBe(3));
  const pill=()=>screen.getByRole('button',{name:/حاجة مثال في الصفحة/});
  const opened=()=>(document.querySelector('.ed-sheet-head small')?.textContent??'')+'|'+(document.querySelector('.ed-sheet .ed-said')?.textContent??'image');
  fireEvent.click(pill());
  const first=opened();
  // «سيبه دلوقتي» keeps it: the pill counts and visits the others only
  fireEvent.click(screen.getByRole('button',{name:'سيبه دلوقتي'}));
  expect(pill().textContent).toBe('فيه 2 حاجة مثال في الصفحة');
  fireEvent.click(pill());
  const second=opened();
  expect(second).not.toBe(first);
  fireEvent.click(screen.getByRole('button',{name:'اقفل'}));
  fireEvent.click(pill());
  const third=opened();
  expect([first,second]).not.toContain(third);
  fireEvent.click(screen.getByRole('button',{name:'اقفل'}));
  // after the last, back to the first one not kept
  fireEvent.click(pill());
  expect(opened()).toBe(second);
 },12000);

 it('marks starter content and replaces or removes it in one tap',async()=>{
  const n=(id:string,type:string,content:PageNode['content']={},settings:PageNode['settings']={},children?:PageNode[]):PageNode=>({id,type,settings,content,...(children?{children}:{})});
  const leftovers=n('n_root00000000009','section',{},{},[
   n('n_titlerow0000001','columns',{},{desktop:{columns:1}},[n('n_titlecol0000001','column',{},{desktop:{background:'card'}},[n('n_titlehead000001','heading',{ar:{text:'الرئيسية'}},{desktop:{level:1}})])]),
   n('n_herorow00000001','columns',{},{desktop:{columns:2}},[
    n('n_herotext0000001','column',{},{},[n('n_herop0000000001','text',{en:{html:'<p>Your own words go here. Select any element to make this section yours.</p>'}})]),
    n('n_heroart00000001','column',{},{},[n('n_heroimage000001','image',{en:{alt:'Sculpture'}},{desktop:{art:'sculpture'}})])]),
   n('n_ownrow000000001','columns',{},{desktop:{columns:1}},[n('n_owncol000000001','column',{},{},[n('n_ownline00000001','text',{ar:{html:'<p>فحص مجاني.</p>'}})])])]);
  routes['GET /site/pages/pg-home']=()=>({json:{id:'pg-home',slug:'home',titles:{ar:'الرئيسية',en:'Home'},status:'draft',has_draft:true,published:false,draft_tree:leftovers,published_tree:null,edit_token:'t0'}});
  mount();
  let doc=await loadFrame();
  await waitFor(()=>expect(doc.querySelectorAll('.mzx-starter').length).toBe(3));
  expect([...doc.querySelectorAll('.mzx-starter-tag')].map(e=>e.textContent).sort()).toEqual(['ده صورة مثال','ده كلام مثال','ده كلام مثال']);
  expect(screen.getByRole('button',{name:'فيه 3 حاجة مثال في الصفحة'})).toBeTruthy();
  // the sample sculpture: a product photo in its place
  fireEvent.click(doc.querySelector('#n_heroimage000001')!);
  expect(await screen.findByText('ده صورة مثال',{selector:'h2'})).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'حط صورة من منتجاتك'}));
  fireEvent.click(screen.getByRole('button',{name:'ماوس'}));
  await waitFor(()=>expect(saves().length).toBe(1),{timeout:3000});
  const img=findNode((saves()[0].body as {tree:PageNode}).tree,'n_heroimage000001')!;
  expect(img.content.ar).toEqual({src:'/uploads/t/x/product_image/m.webp',alt:'ماوس'});
  expect(img.settings.desktop.art).toBeUndefined();
  // the home page printing its own title: off, with the card it sat in
  await waitFor(()=>expect(calls.filter(c=>c.path==='/site/simple/preview').length).toBeGreaterThanOrEqual(2));
  doc=await latestFrame();
  await waitFor(()=>expect(doc.querySelectorAll('.mzx-starter').length).toBe(2));
  fireEvent.click(doc.querySelector('#n_titlehead000001 h2')!);
  fireEvent.click(await screen.findByRole('button',{name:'شيل'}));
  await waitFor(()=>expect(saves().length).toBe(2),{timeout:3000});
  expect(sections((saves()[1].body as {tree:PageNode}).tree).map(r=>r.id)).toEqual(['n_herorow00000001','n_ownrow000000001']);
  // the placeholder line: «اكتب كلامك» opens the text sheet
  await waitFor(()=>expect(calls.filter(c=>c.path==='/site/simple/preview').length).toBeGreaterThanOrEqual(3));
  doc=await latestFrame();
  fireEvent.click(doc.querySelector('#n_herop0000000001 .mz-text')!);
  fireEvent.click(await screen.findByRole('button',{name:'اكتب كلامك'}));
  expect(await screen.findByText('بالعربي')).toBeTruthy();
 },12000);

 it('opens «المنتجات» from the tools and draws the page again on the way back',async()=>{
  routes['GET /site/module-settings/inventory/simple/products']=()=>({json:{items:[],total:0,page:1,pages:1}});
  routes['GET /categories']=()=>({json:[]});
  mount();
  await loadFrame();
  const draws=calls.filter(c=>c.path==='/site/simple/preview').length;
  fireEvent.click(screen.getByRole('button',{name:'المنتجات'}));
  expect(await screen.findByRole('heading',{name:'المنتجات'})).toBeTruthy();
  expect(document.querySelector('iframe')).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'رجوع لموقعك'}));
  await waitFor(()=>expect(calls.filter(c=>c.path==='/site/simple/preview').length).toBeGreaterThan(draws));
  expect(document.querySelector('.ed-bar')).toBeTruthy();
 });

 it('says a tap on the header belongs to every page and offers to open the linked page',async()=>{
  mount();
  const doc=await loadFrame();
  fireEvent.click(doc.querySelector('header a')!);
  expect(screen.getByText(/ده جزء من كل الصفحات/)).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'افتح الصفحة'}));
  await waitFor(()=>expect(calls.some(c=>c.path==='/site/pages/pg-pol')).toBe(true));
 });

 it('speaks English when the owner picks it',async()=>{
  setUILang('en');
  mount();
  await loadFrame();
  expect(screen.getByRole('button',{name:'Publish'})).toBeTruthy();
  expect(screen.getByText(/This is your site as customers see it/)).toBeTruthy();
  expect(screen.getByRole('button',{name:/Undo/})).toBeTruthy();
 });
 it('carries «اللي وصلك» in its bar with what is new, and leaves for it',async()=>{
  const onToday=vi.fn();
  render(h(Editor,{apiBase:'/api',state,names,initialPageId:null,onBack:()=>{},onPublish:()=>{},onToday,todayNew:3}));
  await loadFrame();
  const bar=screen.getByRole('navigation',{name:'عدّل موقعك'});
  const today=within(bar).getByRole('button',{name:'اللي وصلك: 3 جديد'});
  expect(today.textContent).toContain('3');
  fireEvent.click(today);
  await waitFor(()=>expect(onToday).toHaveBeenCalledTimes(1));
 });
 it('has no «اللي وصلك» without a way there',async()=>{
  mount();
  await loadFrame();
  expect(within(screen.getByRole('navigation',{name:'عدّل موقعك'})).queryByRole('button',{name:/اللي وصلك/})).toBeNull();
 });
});
