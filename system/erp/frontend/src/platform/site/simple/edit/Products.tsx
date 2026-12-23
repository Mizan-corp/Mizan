// «المنتجات» (products.html): the shop's products as the site shows them, with their photo, name,
// price and «يظهر في الموقع», a product form to add or change one, and «غيّر أسعار كتير». Every
// write goes through Inventory's own endpoints and the switches API, with their permissions: an
// owner's helper without the stock permission sees "ask the owner", never an error.
import {useEffect,useRef,useState} from 'react';
import {SiteApiError} from '../../studio/sitePages';
import type {ProductFilter,ProductRow,ProductSwitches,SimpleClient} from '../simpleApi';
import {PRODUCTS_CONSENT_VERSION} from '../simpleApi';
import {pictureProblem,type EditClient} from './editApi';
import {createBody,formProblem,priceInput,priceLabel,updateBody,type ProductForm} from './productsModel';
import {parsePrice,type Lang} from './editModel';
import {CAMERA,Sheet} from './Sheets';
import {t,tf} from './editStrings';

const PER_PAGE=50;
const ASK=()=>t('محتاج صلاحية المخزن: اطلب من صاحب المحل.');

function problem(e:unknown,fallback:string):string{
 if(e instanceof SiteApiError&&e.status===403)return ASK();
 if(e instanceof SiteApiError&&e.status===400&&e.detail)return e.detail;
 if(e instanceof SiteApiError&&e.status===422&&e.detail&&!e.detail.startsWith('['))return e.detail;
 if(e instanceof SiteApiError&&e.status===422)return t('في حاجة مش مظبوطة في البيانات. راجعها وجرّب تاني.');
 return fallback;
}

function Toggle({id,on,disabled,label,onChange}:{id:string;on:boolean;disabled?:boolean;label:string;onChange:(on:boolean)=>void}){
 return <span className="sm-tgl"><input id={id} type="checkbox" role="switch" aria-label={label} checked={on} disabled={disabled} onChange={e=>onChange(e.target.checked)}/><span aria-hidden/></span>;
}

/** The product form (products.html state 2), for a new product or one from the list. */
export function ProductFormSheet({row,categories,edit,switches,simple,onSaved,onClose}:{row:ProductRow|null;categories:{id:string;name:string}[];
 edit:EditClient;switches:ProductSwitches|null;simple:SimpleClient;onSaved:(id:string)=>void;onClose:()=>void}){
 const start:ProductForm=row?{name:row.name,name_en:row.name_en??'',price:priceInput(row.price),category_id:row.category_id??'',on_site:row.on_site}
  :{name:'',name_en:'',price:'',category_id:'',on_site:false};
 const [f,setF]=useState<ProductForm>(start);
 const [file,setFile]=useState<File|null>(null),[preview,setPreview]=useState<string>(row?.image_url&&row.has_image_record?row.image_url:'');
 const [busy,setBusy]=useState(false),[error,setError]=useState('');
 const camera=useRef<HTMLInputElement|null>(null),pick=useRef<HTMLInputElement|null>(null);
 useEffect(()=>()=>{if(preview.startsWith('blob:'))URL.revokeObjectURL(preview)},[preview]);
 const set=(patch:Partial<ProductForm>)=>{setF(x=>({...x,...patch}));setError('')};
 function choose(next:File|undefined){
  if(!next)return;
  const bad=pictureProblem(next);
  if(bad){setError(bad==='type'?t('الصورة لازم تكون PNG أو JPEG أو GIF أو WebP.'):t('الصورة أكبر من 5 ميجا. اختار صورة أصغر.'));return}
  setFile(next);setPreview(typeof URL.createObjectURL==='function'?URL.createObjectURL(next):'');setError('');
 }
 async function save(){
  const bad=formProblem(f);
  if(bad){setError(t(bad));return}
  setBusy(true);setError('');
  let id=row?.id??'';
  try{
   if(!row)id=(await edit.createProduct(createBody(f))).id;
   else{const body=updateBody(f,start);if(Object.keys(body).length)await edit.updateProduct(row.id,body)}
  }catch(e){setBusy(false);setError(problem(e,t('مقدرناش نسجّل المنتج. جرّب تاني.')));return}
  // The product is saved; a photo or the site switch that fails says so and leaves it saved.
  const later:string[]=[];
  if(file){try{await edit.setProductImage(id,file)}catch(e){later.push(problem(e,t('المنتج اتسجّل، بس الصورة ماترفعتش. جرّب ترفعها تاني.')))}}
  if(f.on_site!==(row?.on_site??false)){
   try{await simple.setProducts(switches?.consent_version??PRODUCTS_CONSENT_VERSION,[{product_id:id,on_site:f.on_site}])}
   catch(e){later.push(problem(e,t('المنتج اتسجّل، بس مقدرناش نحطه في الموقع. جرّب تاني.')))}
  }
  setBusy(false);
  onSaved(id);
  if(later.length){setError(later.join(' '));return}
  onClose();
 }
 return <Sheet title={row?t('المنتج'):t('منتج جديد')} where={t('نفس فورم المنتج في المخزن')} onClose={onClose}
  foot={<div className="ed-foot-row"><button type="button" className="mz-btn ghost big" onClick={onClose}>{t('إلغاء')}</button>
   <button type="button" className="mz-btn primary big ed-done" disabled={busy} aria-busy={busy} onClick={()=>void save()}>{busy&&<span className="sm-spin" aria-hidden/>}{t('احفظ')}</button></div>}>
  <div className={'pr-photo'+(preview?'':' is-empty')}>{preview?<img src={preview} alt=""/>:<span>{CAMERA}<b>{t('من غير صورة')}</b></span>}</div>
  <input ref={camera} type="file" accept="image/*" capture="environment" hidden data-camera onChange={e=>choose(e.target.files?.[0])}/>
  <input ref={pick} type="file" accept="image/png,image/jpeg,image/gif,image/webp" hidden data-gallery onChange={e=>choose(e.target.files?.[0])}/>
  <div className="ed-foot-row">
   <button type="button" className="mz-btn big ed-upload" onClick={()=>camera.current?.click()}>{CAMERA}{t('صوّر دلوقتي')}</button>
   <button type="button" className="mz-btn ghost big" onClick={()=>pick.current?.click()}>{t('اختار صورة')}</button>
  </div>
  <label className="ed-field"><span className="ed-field-top"><b>{t('الاسم بالعربي')}</b></span>
   <input className="sm-inp" dir="rtl" lang="ar" value={f.name} maxLength={256} onChange={e=>set({name:e.target.value})}/></label>
  <label className="ed-field"><span className="ed-field-top"><b>{t('الاسم بالإنجليزي')}</b><small className="ed-hint">{t('لصفحة الموقع الإنجليزي')}</small></span>
   <input className="sm-inp" dir="ltr" lang="en" value={f.name_en} maxLength={256} onChange={e=>set({name_en:e.target.value})}/></label>
  <label className="ed-field ed-price"><span className="ed-field-top"><b>{t('سعر البيع')}</b></span>
   <span className="ed-price-in"><input className="sm-inp" inputMode="decimal" dir="ltr" value={f.price} onChange={e=>set({price:e.target.value})}/><b>{t('ج.م')}</b></span></label>
  <p className="ed-hint">{t('ده نفس سعر البيع في المخزن والكاشير.')}</p>
  <label className="ed-field"><span className="ed-field-top"><b>{t('الفئة')}</b></span>
   <select className="sm-inp" value={f.category_id} onChange={e=>set({category_id:e.target.value})}>
    <option value="">{t('من غير فئة')}</option>
    {categories.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}
   </select></label>
  <div className="sm-setrow ed-setrow">
   <label className="sm-setrow-t" htmlFor="pr-on"><b>{t('يظهر في الموقع')}</b><small>{t('لو قفلته: يختفي من الموقع بس، ويفضل يتباع في الكاشير.')}</small></label>
   <Toggle id="pr-on" on={f.on_site} label={t('يظهر في الموقع')} onChange={on=>set({on_site:on})}/>
  </div>
  {error&&<p className="sm-err" role="alert">{error}</p>}
 </Sheet>;
}

/** The «المنتجات» screen. */
export default function ProductsScreen({simple,edit,uiLang,onClose,onChanged}:{simple:SimpleClient;edit:EditClient;uiLang:Lang;onClose:()=>void;onChanged:()=>void}){
 const [sw,setSw]=useState<ProductSwitches|null>(null),[denied,setDenied]=useState(false);
 const [filter,setFilter]=useState<ProductFilter>('all'),[q,setQ]=useState(''),[page,setPage]=useState(1);
 const [items,setItems]=useState<ProductRow[]>([]),[pages,setPages]=useState(1),[total,setTotal]=useState(0),[loading,setLoading]=useState(true);
 const [categories,setCategories]=useState<{id:string;name:string}[]>([]);
 const [form,setForm]=useState<ProductRow|'new'|null>(null);
 const [quick,setQuick]=useState(false),[prices,setPrices]=useState<Record<string,string>>({}),[saved,setSaved]=useState<Record<string,'ok'|'bad'|'busy'>>({});
 const [error,setError]=useState(''),[busy,setBusy]=useState<string|null>(null),[reload,setReload]=useState(0);
 const seq=useRef(0);
 const loadSwitches=()=>simple.switches().then(r=>{setSw(r);setDenied(false)}).catch(e=>{if(e instanceof SiteApiError&&e.status===403)setDenied(true)});
 useEffect(()=>{void loadSwitches();edit.categories().then(setCategories).catch(()=>setCategories([]))},[]);
 useEffect(()=>{
  const mine=++seq.current;setLoading(true);
  const timer=setTimeout(()=>{simple.products({filter,q,page,per_page:PER_PAGE}).then(r=>{if(seq.current!==mine)return;setItems(r.items);setPages(Math.max(1,r.pages));setTotal(r.total)})
   .catch(e=>{if(seq.current!==mine)return;if(e instanceof SiteApiError&&e.status===403)setDenied(true);else setError(t('مقدرناش نحمّل المنتجات. جرّب تاني.'))})
   .finally(()=>{if(seq.current===mine)setLoading(false)})},q?250:0);
  return()=>clearTimeout(timer);
 },[filter,q,page,reload]);
 const name=(r:ProductRow)=>(uiLang==='en'&&r.name_en)||r.name;
 const category=(r:ProductRow)=>categories.find(c=>c.id===r.category_id)?.name??'';
 function changed(){onChanged();void loadSwitches();setReload(n=>n+1)}
 async function flip(r:ProductRow,on:boolean){
  setBusy(r.id);setError('');
  try{
   const out=await simple.setProducts(sw?.consent_version??PRODUCTS_CONSENT_VERSION,[{product_id:r.id,on_site:on}]);
   const dropped=Array.isArray(out.dropped_inactive)&&out.dropped_inactive.includes(r.id);
   setItems(list=>list.map(x=>x.id===r.id?{...x,on_site:dropped?false:on}:x));
   if(dropped)setError(t('المنتج ده مش نشط في المخزن، فمش هيظهر في الموقع.'));
   onChanged();void loadSwitches();
  }catch(e){setError(problem(e,t('المنتج اتساب زي ما هو. جرّب تاني.')))}
  finally{setBusy(null)}
 }
 async function display(patch:{show_prices?:boolean;show_images?:boolean}){
  if(!sw)return;
  setBusy('display');setError('');
  try{
   const next={show_prices:patch.show_prices??sw.show_prices,show_images:patch.show_images??sw.show_images};
   setSw(await simple.setDisplay(sw.consent_version??PRODUCTS_CONSENT_VERSION,{...next,currency:next.show_prices?(sw.currency??'EGP'):null}));
   onChanged();
  }catch(e){setError(problem(e,t('مقدرناش نغيّر الإعداد ده. جرّب تاني.')))}
  finally{setBusy(null)}
 }
 async function photo(r:ProductRow,f:File|undefined){
  if(!f)return;
  const bad=pictureProblem(f);
  if(bad){setError(bad==='type'?t('الصورة لازم تكون PNG أو JPEG أو GIF أو WebP.'):t('الصورة أكبر من 5 ميجا. اختار صورة أصغر.'));return}
  setBusy(r.id);setError('');
  try{const out=await edit.setProductImage(r.id,f);setItems(list=>list.map(x=>x.id===r.id?{...x,image_url:out.image_url,has_image_record:true}:x));changed()}
  catch(e){setError(problem(e,t('مقدرناش نرفع الصورة. جرّب تاني.')))}
  finally{setBusy(null)}
 }
 async function savePrice(r:ProductRow){
  const typed=prices[r.id];
  if(typed===undefined||typed===priceInput(r.price))return;
  const value=parsePrice(typed);
  if(value===null){setSaved(s=>({...s,[r.id]:'bad'}));return}
  setSaved(s=>({...s,[r.id]:'busy'}));
  try{await edit.setPrice(r.id,value);setItems(list=>list.map(x=>x.id===r.id?{...x,price:value}:x));setSaved(s=>({...s,[r.id]:'ok'}));onChanged()}
  catch(e){setSaved(s=>({...s,[r.id]:'bad'}));setError(problem(e,t('مقدرناش نسجّل السعر. جرّب تاني.')))}
 }
 const counts=sw?.counts;
 if(denied)return <div className="pr-screen">
  <header className="pr-head"><h1>{t('المنتجات')}</h1><button type="button" className="mz-btn ghost" onClick={onClose}>{t('رجوع لموقعك')}</button></header>
  <div className="sm-known pr-ask" role="status">{ASK()}</div>
 </div>;
 return <div className="pr-screen">
  <header className="pr-head">
   <h1>{t('المنتجات')}</h1>
   <span className="pr-head-btns">
    <button type="button" className={'mz-btn '+(quick?'primary':'soft pr-soft')} onClick={()=>{setQuick(!quick);setPrices({});setSaved({})}}>{quick?t('خلصت الأسعار'):t('غيّر أسعار كتير')}</button>
    <button type="button" className="mz-btn ghost" onClick={onClose}>{t('رجوع لموقعك')}</button>
   </span>
  </header>
  <section className="pr-card" aria-label={t('على الموقع')}>
   <h2>{t('على الموقع')}</h2>
   <div className="sm-setrow"><label className="sm-setrow-t" htmlFor="pr-prices"><b>{t('اعرض الأسعار')}</b><small>{t('لو قفلته، العميل مش هيشوف السعر')}</small></label>
    <Toggle id="pr-prices" on={!!sw?.show_prices} disabled={!sw||busy==='display'} label={t('اعرض الأسعار')} onChange={on=>void display({show_prices:on})}/></div>
   <div className="sm-setrow"><label className="sm-setrow-t" htmlFor="pr-images"><b>{t('اعرض الصور')}</b><small>{t('صور المنتجات اللي رفعتها في المخزن')}</small></label>
    <Toggle id="pr-images" on={!!sw?.show_images} disabled={!sw||busy==='display'} label={t('اعرض الصور')} onChange={on=>void display({show_images:on})}/></div>
   {counts&&<p className="pr-counts"><b>{tf('{n} من {m} منتج ظاهرين',{n:counts.on_site,m:counts.active})}</b>{counts.no_photo>0&&<span>{tf('{n} من غير صورة',{n:counts.no_photo})}</span>}</p>}
  </section>
  <button type="button" className="mz-btn primary big ed-wide pr-add" onClick={()=>setForm('new')}>{t('+ ضيف منتج')}</button>
  <input className="sm-inp" type="search" value={q} placeholder={t('دوّر على منتج')} aria-label={t('دوّر على منتج')} onChange={e=>{setQ(e.target.value);setPage(1)}}/>
  <div className="sm-chips pr-chips" role="group" aria-label={t('اعرض')}>{([['all',t('الكل'),counts?.active],['no_photo',t('من غير صورة'),counts?.no_photo],['off',t('مش في الموقع'),counts?counts.active-counts.on_site:undefined]] as [ProductFilter,string,number|undefined][]).map(([k,label,n])=>
   <button key={k} type="button" aria-pressed={filter===k} className={filter===k?'on':''} onClick={()=>{setFilter(k);setPage(1)}}>{label}{n!==undefined&&<b> {n}</b>}</button>)}</div>
  {quick&&<p className="ed-hint">{t('اكتب السعر الجديد وكمّل على اللي بعده. كل سعر بيتحفظ لوحده ويظهر في الكاشير والموقع.')}</p>}
  {error&&<p className="sm-err" role="alert">{error}</p>}
  <ul className="pr-list" aria-busy={loading}>
   {items.map(r=><li key={r.id} className={busy===r.id?'is-busy':''}>
    {r.image_url&&r.has_image_record?<button type="button" className="pr-img" aria-label={tf('صورة {name}',{name:name(r)})} onClick={()=>setForm(r)}><img src={r.image_url} alt="" loading="lazy"/></button>
     :<label className="pr-img is-empty"><input type="file" accept="image/*" hidden onChange={e=>void photo(r,e.target.files?.[0])}/>{CAMERA}<b>{t('صورة')}</b></label>}
    <button type="button" className="pr-t" onClick={()=>setForm(r)}><b>{name(r)}</b><small>{[priceLabel(r.price,uiLang),category(r)].filter(Boolean).join(' · ')}</small></button>
    {quick?<span className="pr-quick"><input className="sm-inp" inputMode="decimal" dir="ltr" aria-label={tf('سعر {name}',{name:name(r)})} value={prices[r.id]??priceInput(r.price)}
      onChange={e=>{const v=e.target.value;setPrices(p=>({...p,[r.id]:v}));setSaved(s=>{const n={...s};delete n[r.id];return n})}} onBlur={()=>void savePrice(r)} onKeyDown={e=>{if(e.key==='Enter')void savePrice(r)}}/>
      <i className={'pr-mark is-'+(saved[r.id]??'')} aria-live="polite">{saved[r.id]==='ok'?'✓':saved[r.id]==='bad'?'!':''}</i></span>
     :<span className="pr-on"><Toggle id={'pr-on-'+r.id} on={r.on_site} disabled={busy===r.id} label={tf('{name} في الموقع',{name:name(r)})} onChange={on=>void flip(r,on)}/><small>{t('في الموقع')}</small></span>}
   </li>)}
   {!loading&&!items.length&&<li className="pr-empty">{t('مفيش منتجات هنا.')}</li>}
  </ul>
  {pages>1&&<div className="sm-row-btns pr-pages"><button type="button" className="mz-btn ghost" disabled={page<=1} onClick={()=>setPage(page-1)}>{t('السابق')}</button>
   <span className="sm-hint">{tf('صفحة {n} من {m} · {total} منتج',{n:page,m:pages,total})}</span>
   <button type="button" className="mz-btn ghost" disabled={page>=pages} onClick={()=>setPage(page+1)}>{t('اللي بعده')}</button></div>}
  {form&&<ProductFormSheet row={form==='new'?null:form} categories={categories} edit={edit} switches={sw} simple={simple}
   onSaved={()=>changed()} onClose={()=>setForm(null)}/>}
 </div>;
}
