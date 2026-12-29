// @vitest-environment jsdom
import {describe,it,expect,beforeEach,afterEach,vi} from 'vitest';
import {createElement as h} from 'react';
import {render,fireEvent,cleanup,waitFor,screen} from '@testing-library/react';
import {setUILang} from '../../studio/uiStrings';
import {createSimpleClient} from '../simpleApi';
import {createEditClient} from './editApi';
import ProductsScreen from './Products';
import {createBody,formProblem,priceChanges,updateBody} from './productsModel';

type Call={method:string;path:string;body:unknown};
let calls:Call[]=[];
let routes:Record<string,(body:unknown)=>{status?:number;json:unknown}>={};
const json=(status:number,data:unknown)=>new Response(JSON.stringify(data),{status,headers:{'Content-Type':'application/json'}});
const switches={consent_version:'mizan.inventory-website-cards.experimental.v5',wording:'w',recorded_schema:4,show_prices:true,show_images:true,currency:'EGP',on_site:['p1'],
 counts:{active:2,on_site:1,no_photo:1},limit:200,needs_align:[],public_ready:true};
const rows=[{id:'p1',name:'ماوس لوجيتك M90',name_en:'Logitech M90',price:'295.00',image_url:'/uploads/m90.webp',has_image_record:true,on_site:true,category_id:'c1',subcategory_id:null},
 {id:'p2',name:'فلاشة كينجستون',name_en:null,price:'875.00',image_url:null,has_image_record:false,on_site:false,category_id:null,subcategory_id:null}];
function base(){
 routes={
  'GET /site/module-settings/inventory/simple':()=>({json:switches}),
  'GET /site/module-settings/inventory/simple/products':()=>({json:{items:rows,total:2,page:1,pages:1}}),
  'GET /categories':()=>({json:[{id:'c1',name:'إكسسوارات'},{id:'c2',name:'لابتوبات'}]}),
  'POST /products':()=>({json:{id:'p9',name:'ماوس B100',retail_price:'265',image_url:null}}),
  'PUT /products/p1':b=>({json:{id:'p1',name:'ماوس لوجيتك M90',retail_price:(b as {retail_price?:string}).retail_price??'295',image_url:null}}),
  'POST /products/p9/image':()=>({json:{image_url:'/uploads/b100.webp'}}),
  'POST /products/p2/image':()=>({json:{image_url:'/uploads/duo.webp'}}),
  'PUT /site/module-settings/inventory/simple/products':()=>({json:{on_site_count:2,changed:1,unchanged:0,dropped_inactive:[],categories_added:0}}),
  'PUT /site/module-settings/inventory/simple/display':b=>({json:{...switches,...(b as object)}}),
 };
}
beforeEach(()=>{
 calls=[];base();
 vi.stubGlobal('fetch',vi.fn(async(input:string|URL|Request,init?:RequestInit)=>{
  const url=String(input).replace(/^\/api/,'');
  const method=init?.method??'GET';
  const body=init?.body&&typeof init.body==='string'?JSON.parse(init.body):init?.body instanceof FormData?'form':undefined;
  calls.push({method,path:url,body});
  const r=routes[method+' '+url.split('?')[0]];
  if(!r)return json(404,{detail:'not mocked'});
  const out=r(body);return json(out.status??200,out.json);
 }));
 setUILang('ar');
});
afterEach(()=>{cleanup();vi.unstubAllGlobals();setUILang('en')});

function mount(onChanged=()=>{}){
 return render(h(ProductsScreen,{simple:createSimpleClient({baseUrl:'/api'}),edit:createEditClient({baseUrl:'/api'}),uiLang:'ar',onClose:()=>{},onChanged}));
}
const put=(path:string)=>calls.filter(c=>c.method==='PUT'&&c.path.startsWith(path));

describe('«المنتجات»',()=>{
 it('lists the products with photo, name, price, category and «في الموقع»',async()=>{
  mount();
  expect(await screen.findByText('ماوس لوجيتك M90')).toBeTruthy();
  expect(screen.getByText('295 ج.م · إكسسوارات')).toBeTruthy();
  expect((screen.getByRole('switch',{name:'ماوس لوجيتك M90 في الموقع'}) as HTMLInputElement).checked).toBe(true);
  expect(screen.getByText('1 من 2 منتج ظاهرين')).toBeTruthy();
  // a product with no photo takes one right from the list
  const input=document.querySelector('.pr-img.is-empty input[type=file]') as HTMLInputElement;
  fireEvent.change(input,{target:{files:[new File(['x'],'duo.webp',{type:'image/webp'})]}});
  await waitFor(()=>expect(calls.some(c=>c.method==='POST'&&c.path==='/products/p2/image')).toBe(true));
 });

 it('adds a product with a photo, its names, price and category, on the site',async()=>{
  const changed=vi.fn();
  mount(changed);
  await screen.findByText('ماوس لوجيتك M90');
  fireEvent.click(screen.getByRole('button',{name:'+ ضيف منتج'}));
  const sheet=await screen.findByRole('dialog');
  expect(sheet.querySelector('input[data-camera]')!.getAttribute('capture')).toBe('environment');
  fireEvent.change(sheet.querySelector('input[data-gallery]')!,{target:{files:[new File(['x'],'b100.webp',{type:'image/webp'})]}});
  const [ar,en,price]=[...sheet.querySelectorAll('input.sm-inp')] as HTMLInputElement[];
  fireEvent.click(screen.getByRole('button',{name:'احفظ'}));
  expect(screen.getByRole('alert').textContent).toBe('اكتب اسم المنتج بالعربي.');
  fireEvent.change(ar,{target:{value:'ماوس B100'}});
  fireEvent.change(en,{target:{value:'Logitech B100'}});
  fireEvent.change(price,{target:{value:'٢٦٥'}});
  fireEvent.change(sheet.querySelector('select')!,{target:{value:'c1'}});
  fireEvent.click(screen.getByRole('switch',{name:'يظهر في الموقع'}));
  fireEvent.click(screen.getByRole('button',{name:'احفظ'}));
  await waitFor(()=>expect(screen.queryByRole('dialog')).toBeNull());
  expect(calls.find(c=>c.method==='POST'&&c.path==='/products')!.body).toEqual({name:'ماوس B100',name_en:'Logitech B100',retail_price:'265',category_id:'c1'});
  expect(calls.some(c=>c.method==='POST'&&c.path==='/products/p9/image')).toBe(true);
  expect(put('/site/module-settings/inventory/simple/products')[0].body).toMatchObject({changes:[{product_id:'p9',on_site:true}]});
  expect(changed).toHaveBeenCalled();
 });

 it('puts back a file that is not a picture, whatever its name says, with the reason',async()=>{
  vi.stubGlobal('createImageBitmap',()=>Promise.reject(new Error('not an image')));
  mount();
  await screen.findByText('ماوس لوجيتك M90');
  fireEvent.click(screen.getByRole('button',{name:'+ ضيف منتج'}));
  const sheet=await screen.findByRole('dialog');
  fireEvent.change(sheet.querySelector('input[data-gallery]')!,{target:{files:[new File(['a note'],'photo.jpg',{type:'image/jpeg'})]}});
  expect((await screen.findByRole('alert')).textContent).toContain('الملف ده مش صورة');
  vi.unstubAllGlobals();
 });

 it('changes many prices only on «احفظ الأسعار», shows each saved, and can put the batch back',async()=>{
  routes['PUT /products/p2']=b=>({json:{id:'p2',name:'فلاشة',retail_price:(b as {retail_price:string}).retail_price,image_url:null}});
  mount();
  await screen.findByText('ماوس لوجيتك M90');
  fireEvent.click(screen.getByRole('button',{name:'غيّر أسعار كتير'}));
  const m90=screen.getByRole('textbox',{name:'سعر ماوس لوجيتك M90'});
  fireEvent.change(m90,{target:{value:'310'}});
  fireEvent.blur(m90);
  fireEvent.keyDown(m90,{key:'Enter'});
  // nothing is written while typing or leaving the box: the old price shows beside the new one
  expect(put('/products/').length).toBe(0);
  expect(screen.getByText('كان 295 ج.م')).toBeTruthy();
  fireEvent.change(screen.getByRole('textbox',{name:'سعر فلاشة كينجستون'}),{target:{value:'٩٩٩'}});
  expect(screen.getByRole('button',{name:'احفظ الأسعار (2)'})).toBeTruthy();
  // «إلغاء» drops everything
  fireEvent.click(screen.getByRole('button',{name:'إلغاء'}));
  expect(screen.queryByRole('textbox',{name:'سعر ماوس لوجيتك M90'})).toBeNull();
  expect(put('/products/').length).toBe(0);
  // again, with a word in one box: refused until fixed
  fireEvent.click(screen.getByRole('button',{name:'غيّر أسعار كتير'}));
  fireEvent.change(screen.getByRole('textbox',{name:'سعر ماوس لوجيتك M90'}),{target:{value:'310'}});
  fireEvent.change(screen.getByRole('textbox',{name:'سعر فلاشة كينجستون'}),{target:{value:'غالي'}});
  fireEvent.click(screen.getByRole('button',{name:'احفظ الأسعار (1)'}));
  expect(screen.getByRole('alert').textContent).toContain('مش مكتوب بالأرقام');
  expect(put('/products/').length).toBe(0);
  fireEvent.change(screen.getByRole('textbox',{name:'سعر فلاشة كينجستون'}),{target:{value:'٩٩٩'}});
  fireEvent.click(screen.getByRole('button',{name:'احفظ الأسعار (2)'}));
  await waitFor(()=>expect(put('/products/').length).toBe(2));
  expect(put('/products/p1')[0].body).toEqual({retail_price:'310'});
  expect(put('/products/p2')[0].body).toEqual({retail_price:'999'});
  // each row says it is saved, and the whole batch can go back
  expect(await screen.findAllByText('اتحفظ ✓')).toHaveLength(2);
  expect(screen.getByText('اتحفظت 2 أسعار في المخزن والكاشير والموقع.')).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'رجّع الأسعار اللي قبلها'}));
  await waitFor(()=>expect(put('/products/').length).toBe(4));
  expect(put('/products/p1')[1].body).toEqual({retail_price:'295'});
  expect(put('/products/p2')[1].body).toEqual({retail_price:'875'});
 });

 it('asks before leaving with prices not saved',async()=>{
  const onClose=vi.fn();
  render(h(ProductsScreen,{simple:createSimpleClient({baseUrl:'/api'}),edit:createEditClient({baseUrl:'/api'}),uiLang:'ar',onClose,onChanged:()=>{}}));
  await screen.findByText('ماوس لوجيتك M90');
  fireEvent.click(screen.getByRole('button',{name:'غيّر أسعار كتير'}));
  fireEvent.change(screen.getByRole('textbox',{name:'سعر ماوس لوجيتك M90'}),{target:{value:'310'}});
  fireEvent.click(screen.getByRole('button',{name:'رجوع لموقعك'}));
  expect(onClose).not.toHaveBeenCalled();
  expect(screen.getByRole('alert').textContent).toContain('عندك 1 سعر لسه ما اتحفظش.');
  fireEvent.click(screen.getByRole('button',{name:'احفظ الأسعار'}));
  await waitFor(()=>expect(onClose).toHaveBeenCalled());
  expect(put('/products/p1')[0].body).toEqual({retail_price:'310'});
 });

 it('edits only what changed from the product form',async()=>{
  mount();
  await screen.findByText('ماوس لوجيتك M90');
  fireEvent.click(screen.getByText('ماوس لوجيتك M90'));
  const sheet=await screen.findByRole('dialog');
  const en=sheet.querySelectorAll('input.sm-inp')[1] as HTMLInputElement;
  fireEvent.change(en,{target:{value:'Logitech M90 mouse'}});
  fireEvent.click(screen.getByRole('button',{name:'احفظ'}));
  await waitFor(()=>expect(put('/products/p1').length).toBe(1));
  expect(put('/products/p1')[0].body).toEqual({name_en:'Logitech M90 mouse'});
 });

 it('shows prices and photos on the site from one place',async()=>{
  mount();
  await screen.findByText('ماوس لوجيتك M90');
  fireEvent.click(screen.getByRole('switch',{name:'اعرض الأسعار'}));
  await waitFor(()=>expect(put('/site/module-settings/inventory/simple/display')[0]?.body).toMatchObject({show_prices:false,show_images:true,currency:null}));
 });

 it('tells a helper without the stock permission to ask the owner',async()=>{
  routes['GET /site/module-settings/inventory/simple']=()=>({status:403,json:{detail:'no'}});
  routes['GET /site/module-settings/inventory/simple/products']=()=>({status:403,json:{detail:'no'}});
  mount();
  expect((await screen.findByRole('status')).textContent).toBe('محتاج صلاحية المخزن: اطلب من صاحب المحل.');
  expect(screen.queryByRole('button',{name:'+ ضيف منتج'})).toBeNull();
 });
});

describe('the product form\'s rules',()=>{
 const f={name:'ماوس',name_en:'Mouse',price:'265',category_id:'c1',on_site:true};
 it('needs an Arabic name and a price in numbers',()=>{
  expect(formProblem({...f,name:' '})).toBe('اكتب اسم المنتج بالعربي.');
  expect(formProblem({...f,price:'غالي'})).toContain('بالأرقام');
  expect(formProblem(f)).toBe(null);
  expect(createBody({...f,name_en:' ',category_id:''})).toEqual({name:'ماوس',name_en:null,retail_price:'265'});
 });
 it('writes only real price changes, and names the boxes that are not a price',()=>{
  const e=(id:string,was:string,typed:string)=>({id,was,typed,name:id});
  expect(priceChanges({a:e('a','295','310'),b:e('b','875','875.00'),c:e('c','100','غالي'),d:e('d','5','٦')})).toEqual({
   ready:[{id:'a',was:'295',value:'310',name:'a'},{id:'d',was:'5',value:'6',name:'d'}],bad:['c']});
 });
 it('sends only what changed, and clears with the ERP\'s own words',()=>{
  expect(updateBody(f,f)).toEqual({});
  expect(updateBody({...f,price:'265.00'},f)).toEqual({});
  expect(updateBody({...f,name_en:'',category_id:''},f)).toEqual({name_en:'',clear_category:true});
  expect(updateBody({...f,price:'٣٠٠',category_id:'c2'},f)).toEqual({retail_price:'300',category_id:'c2'});
 });
});

describe('«الضمان والاسترجاع»',()=>{
 afterEach(()=>{cleanup();vi.unstubAllGlobals()});
 it('saves the shop\'s warranty and returns lines, empty as none (sf2 trial gap c)',async()=>{
  setUILang('ar');
  const {PromisesCard}=await import('./Products');
  const {createDeliveryClient}=await import('../deliveryModel');
  const sent:unknown[]=[];
  const fetchImpl=vi.fn(async(_url:string,init?:RequestInit)=>{
   if(init?.method==='PUT'){const b=JSON.parse(String(init.body));sent.push(b);return json(200,b)}
   return json(200,{warranty:null,warranty_en:null,returns:null,returns_en:null});
  });
  render(h(PromisesCard,{client:createDeliveryClient({baseUrl:'',fetchImpl:fetchImpl as never})}));
  const box=await screen.findByLabelText('الضمان');
  const save=screen.getByRole('button',{name:'احفظ'}) as HTMLButtonElement;
  expect(save.disabled).toBe(true);
  fireEvent.change(box,{target:{value:'ضمان سنة من الوكيل'}});
  fireEvent.change(screen.getByLabelText('الاسترجاع بالإنجليزي (اختياري)'),{target:{value:'  '}});
  fireEvent.click(save);
  await waitFor(()=>expect(sent).toEqual([{warranty:'ضمان سنة من الوكيل',warranty_en:null,returns:null,returns_en:null}]));
  expect(await screen.findByText('اتحفظ ✓')).toBeTruthy();
 });
 it('lets every product be sold without stock at once, with how many and one preparation time (sf3 trial)',async()=>{
  routes['GET /site/module-settings/inventory/simple/backorder']=()=>({json:{products:12,allowed:2,tracked:3,with_days:0}});
  routes['PUT /site/module-settings/inventory/simple/backorder']=()=>({json:{products:12,allowed:12,tracked:3,with_days:12,changed:12}});
  mount();
  const button=await screen.findByRole('button',{name:'اسمح بالبيع لو مش متوفر لكل المنتجات (12)'}) as HTMLButtonElement;
  expect(screen.getByText('2 من 12 منتج مسموح بيعهم لو خلصوا من المخزن.')).toBeTruthy();
  const [from,to]=screen.getAllByRole('textbox').filter(x=>(x as HTMLInputElement).inputMode==='numeric');
  fireEvent.change(to,{target:{value:'4'}});
  fireEvent.change(from,{target:{value:'5'}});
  expect(button.disabled).toBe(true);
  expect(screen.getByRole('alert').textContent).toContain('مدة التجهيز');
  fireEvent.change(from,{target:{value:'2'}});
  fireEvent.click(button);
  await waitFor(()=>expect(put('/site/module-settings/inventory/simple/backorder').map(c=>c.body)).toEqual([{days_min:2,days_max:4}]));
  expect(await screen.findByText('اتغيّر 12 منتج ✓')).toBeTruthy();
  expect(screen.getByText('12 من 12 منتج مسموح بيعهم لو خلصوا من المخزن.')).toBeTruthy();
 });
 it('reads the bulk days: empty is none, one number is that many days, out of order is refused',async()=>{
  const {bulkDays}=await import('./BackorderCard');
  expect(bulkDays('','')).toEqual({days_min:null,days_max:null});
  expect(bulkDays('3','')).toEqual({days_min:3,days_max:3});
  expect(bulkDays(' 2','5 ')).toEqual({days_min:2,days_max:5});
  expect(bulkDays('5','2')).toBe('bad');
  expect(bulkDays('91','')).toBe('bad');
  expect(bulkDays('x','')).toBe('bad');
 });
 it('shows the preparation times that are set and keeps them in the boxes (sf6 trial)',async()=>{
  routes['GET /site/module-settings/inventory/simple/backorder']=()=>({json:{products:12,allowed:12,tracked:0,with_days:12,
   lead_days:[{days_min:1,days_max:2,count:7},{days_min:1,days_max:3,count:5}]}});
  routes['PUT /site/module-settings/inventory/simple/backorder']=()=>({json:{products:12,allowed:12,tracked:0,with_days:12,
   lead_days:[{days_min:1,days_max:2,count:12}],changed:5}});
  mount();
  const summary=await screen.findByTestId('lead-summary');
  expect(summary.textContent).toBe('مدة التجهيز دلوقتي: 7 منتجات 1–2 أيام · 5 منتجات 1–3 أيام · 0 من غير مدة');
  const [from,to]=screen.getAllByRole('textbox').filter(x=>(x as HTMLInputElement).inputMode==='numeric') as HTMLInputElement[];
  expect([from.value,to.value]).toEqual(['1','2']);
  expect(screen.getByRole('note').textContent).toContain('حتى الـ 5 اللي مدتهم مختلفة');
  fireEvent.click(screen.getByRole('button',{name:'اسمح بالبيع لو مش متوفر لكل المنتجات (12)'}));
  await waitFor(()=>expect(put('/site/module-settings/inventory/simple/backorder').map(c=>c.body)).toEqual([{days_min:1,days_max:2}]));
  expect(await screen.findByText('اتغيّر 5 منتج ✓')).toBeTruthy();
  expect(screen.getByTestId('lead-summary').textContent).toBe('مدة التجهيز دلوقتي: 12 منتج 1–2 أيام · 0 من غير مدة');
  expect([from.value,to.value]).toEqual(['1','2']);
  expect(screen.queryByRole('note')).toBeNull();
 });
 it('says the breakdown in English',async()=>{
  const {leadSummary}=await import('./BackorderCard');
  expect(leadSummary({products:3,allowed:3,tracked:0,with_days:2,lead_days:[{days_min:2,days_max:2,count:1},{days_min:1,days_max:3,count:1}]},true))
   .toBe('1 product 2 days · 1 product 1–3 days · 1 without a time');
  expect(leadSummary({products:3,allowed:3,tracked:0,with_days:2,lead_days:[{days_min:2,days_max:2,count:2}]},false)).toBe('منتجين يومين · 1 من غير مدة');
 });
});
