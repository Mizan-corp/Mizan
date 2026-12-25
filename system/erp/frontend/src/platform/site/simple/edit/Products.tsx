// «المنتجات» (products.html): the shop's products as the site shows them, with their photo, name,
// price and «يظهر في الموقع», a product form to add or change one, and «غيّر أسعار كتير». Every
// write goes through Inventory's own endpoints and the switches API, with their permissions: an
// owner's helper without the stock permission sees "ask the owner", never an error.
import {useEffect,useRef,useState} from 'react';
import {SiteApiError} from '../../studio/sitePages';
import type {ProductFilter,ProductRow,ProductSwitches,SimpleClient} from '../simpleApi';
import {PRODUCTS_CONSENT_VERSION} from '../simpleApi';
import {pictureProblem,type EditClient} from './editApi';
import {createBody,formProblem,priceChanges,priceInput,priceLabel,updateBody,type PriceChange,type PriceEdit,type ProductForm} from './productsModel';
import {parsePrice,type Lang} from './editModel';
import {CAMERA,Sheet} from './Sheets';
import {PROMISE_MAX,type DeliveryClient,type Promises} from '../deliveryModel';
import {t,tf} from './editStrings';
import BackorderCard from './BackorderCard';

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
const NO_PROMISES:Promises={warranty:null,warranty_en:null,returns:null,returns_en:null};

/** «الضمان والاسترجاع» (sf2 trial gap c): one line each, under every product's delivery box on
    the site, with a link to the policies page. Empty lines are not shown; a product's own warranty
    (the ERP product form) wins over the shop's. */
export function PromisesCard({client}:{client:DeliveryClient}){
 const [was,setWas]=useState<Promises|null>(null),[p,setP]=useState<Promises>(NO_PROMISES);
 const [state,setState]=useState<'idle'|'saving'|'saved'|'failed'|'denied'>('idle');
 useEffect(()=>{client.promises().then(v=>{setWas(v);setP(v)}).catch(e=>{if(e instanceof SiteApiError&&e.status===403)setState('denied')})},[client]);
 if(state==='denied'||!was)return null;
 const dirty=(Object.keys(NO_PROMISES) as (keyof Promises)[]).some(k=>(p[k]??'').trim()!==(was[k]??''));
 const field=(k:keyof Promises,label:string,hint:string,en:boolean)=><label className="sm-field">
  <span>{label}</span><input className="sm-inp" dir={en?'ltr':'auto'} lang={en?'en':undefined} maxLength={PROMISE_MAX} placeholder={hint}
   value={p[k]??''} onChange={e=>{setP({...p,[k]:e.target.value});setState('idle')}}/></label>;
 async function save(){
  setState('saving');
  try{const v=await client.putPromises(p);setWas(v);setP(v);setState('saved')}catch{setState('failed')}
 }
 return <section className="pr-card" aria-label={t('الضمان والاسترجاع')}>
  <h2>{t('الضمان والاسترجاع')}</h2>
  <p className="ed-hint">{t('سطر واحد لكل واحد، بيظهر في صفحة كل منتج. سيبه فاضي لو مش عايزه يظهر.')}</p>
  {field('warranty',t('الضمان'),t('مثلاً: ضمان سنة من الوكيل'),false)}
  {field('warranty_en',t('الضمان بالإنجليزي (اختياري)'),'1-year warranty',true)}
  {field('returns',t('الاسترجاع'),t('مثلاً: استرجاع خلال 14 يوم'),false)}
  {field('returns_en',t('الاسترجاع بالإنجليزي (اختياري)'),'Returns within 14 days',true)}
  <div className="sm-row-btns"><button type="button" className="mz-btn primary" disabled={!dirty||state==='saving'} onClick={()=>void save()}>{t('احفظ')}</button>
   {state==='saved'&&<span className="sm-hint" role="status">{t('اتحفظ ✓')}</span>}
   {state==='failed'&&<span className="sm-err" role="alert">{t('ما اتحفظش. جرّب تاني.')}</span>}</div>
 </section>;
}

export default function ProductsScreen({simple,edit,uiLang,onClose,onChanged,delivery}:{simple:SimpleClient;edit:EditClient;uiLang:Lang;onClose:()=>void;onChanged:()=>void;delivery?:DeliveryClient}){
 const [sw,setSw]=useState<ProductSwitches|null>(null),[denied,setDenied]=useState(false);
 const [filter,setFilter]=useState<ProductFilter>('all'),[q,setQ]=useState(''),[page,setPage]=useState(1);
 const [items,setItems]=useState<ProductRow[]>([]),[pages,setPages]=useState(1),[total,setTotal]=useState(0),[loading,setLoading]=useState(true);
 const [categories,setCategories]=useState<{id:string;name:string}[]>([]);
 const [form,setForm]=useState<ProductRow|'new'|null>(null);
 // «غيّر أسعار كتير» writes nothing while typing: «احفظ الأسعار» writes the typed prices together,
 // «إلغاء» drops them, and the last batch saved can be put back. A mistyped price (2650 for 265)
 // never reaches the till or the live site just because the finger left the box, the owner sees
 // every change beside its old price before it counts, and one tap takes a wrong batch back.
 const [quick,setQuick]=useState(false),[edits,setEdits]=useState<Record<string,PriceEdit>>({});
 const [rowState,setRowState]=useState<Record<string,'saved'|'failed'>>({}),[lastBatch,setLastBatch]=useState<PriceChange[]|null>(null);
 const [saving,setSaving]=useState(false),[leaving,setLeaving]=useState(false),[badRows,setBadRows]=useState<string[]>([]);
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
 const pending=priceChanges(edits);
 async function writePrices(list:PriceChange[],to:'value'|'was'):Promise<{ok:PriceChange[];failed:PriceChange[]}>{
  const ok:PriceChange[]=[],failed:PriceChange[]=[];
  for(const c of list){
   const value=to==='value'?c.value:(parsePrice(c.was)??c.was);
   try{await edit.setPrice(c.id,value);ok.push(c);setItems(rows=>rows.map(x=>x.id===c.id?{...x,price:value}:x))}
   catch{failed.push(c)}
  }
  return {ok,failed};
 }
 async function savePrices(){
  const {ready,bad}=priceChanges(edits);
  setBadRows(bad);setError('');
  if(bad.length){setError(t('في سعر مش مكتوب بالأرقام. صلّحه أو امسحه، وبعدين احفظ.'));return false}
  if(!ready.length){closeQuick();return true}
  setSaving(true);
  const {ok,failed}=await writePrices(ready,'value');
  setSaving(false);
  setRowState(Object.fromEntries([...ok.map(c=>[c.id,'saved']),...failed.map(c=>[c.id,'failed'])]));
  setLastBatch(ok.length?ok:null);
  if(ok.length)onChanged();
  if(failed.length){
   setError(tf('{n} سعر ما اتحفظش. جرّب تاني.',{n:failed.length}));
   setEdits(e=>Object.fromEntries(Object.entries(e).filter(([id])=>failed.some(c=>c.id===id))));
   return false;
  }
  closeQuick();
  return true;
 }
 async function undoBatch(){
  if(!lastBatch)return;
  setSaving(true);setError('');
  const {failed}=await writePrices(lastBatch,'was');
  setSaving(false);
  setRowState({});setLastBatch(null);onChanged();
  if(failed.length)setError(tf('{n} سعر ما رجعش. جرّب تاني.',{n:failed.length}));
 }
 function closeQuick(){setQuick(false);setEdits({});setBadRows([]);setLeaving(false)}
 function back(){if(quick&&(pending.ready.length||pending.bad.length)){setLeaving(true);return}onClose()}
 const counts=sw?.counts;
 if(denied)return <div className="pr-screen">
  <header className="pr-head"><h1>{t('المنتجات')}</h1><button type="button" className="mz-btn ghost" onClick={onClose}>{t('رجوع لموقعك')}</button></header>
  <div className="sm-known pr-ask" role="status">{ASK()}</div>
 </div>;
 return <div className="pr-screen">
  <header className="pr-head">
   <h1>{t('المنتجات')}</h1>
   <span className="pr-head-btns">
    {!quick&&<button type="button" className="mz-btn soft pr-soft" onClick={()=>{setQuick(true);setEdits({});setRowState({});setError('')}}>{t('غيّر أسعار كتير')}</button>}
    <button type="button" className="mz-btn ghost" onClick={back}>{t('رجوع لموقعك')}</button>
   </span>
  </header>
  <section className="pr-card" aria-label={t('على الموقع')}>
   <h2>{t('على الموقع')}</h2>
   <div className="sm-setrow"><label className="sm-setrow-t" htmlFor="pr-prices"><b>{t('اعرض الأسعار')}</b><small>{t('لو قفلته، العميل مش هيشوف السعر')}</small></label>
    <Toggle id="pr-prices" on={!!sw?.show_prices} disabled={!sw||busy==='display'} label={t('اعرض الأسعار')} onChange={on=>void display({show_prices:on})}/></div>
   <div className="sm-setrow"><label className="sm-setrow-t" htmlFor="pr-images"><b>{t('اعرض الصور')}</b><small>{t('صور المنتجات اللي رفعتها في المخزن')}</small></label>
    <Toggle id="pr-images" on={!!sw?.show_images} disabled={!sw||busy==='display'} label={t('اعرض الصور')} onChange={on=>void display({show_images:on})}/></div>
   <p className="ed-hint pr-stock">{t('المنتج اللي كميته مش متسجّلة في المخزن بيظهر «متاح بالطلب»، والعميل يقدر يطلبه وإنت تأكّد معاه. لو سجّلت الكمية بيظهر «متوفر»، ولما تخلص بيظهر «غير متوفر حاليًا» إلا لو سمحت ببيعه وهو خلصان.')}</p>
   {counts&&<p className="pr-counts"><b>{tf('{n} من {m} منتج ظاهرين',{n:counts.on_site,m:counts.active})}</b>{counts.no_photo>0&&<span>{tf('{n} من غير صورة',{n:counts.no_photo})}</span>}</p>}
  </section>
  {delivery&&<PromisesCard client={delivery}/>}
  {sw&&<BackorderCard simple={simple}/>}
  <button type="button" className="mz-btn primary big ed-wide pr-add" onClick={()=>setForm('new')}>{t('+ ضيف منتج')}</button>
  <input className="sm-inp" type="search" value={q} placeholder={t('دوّر على منتج')} aria-label={t('دوّر على منتج')} onChange={e=>{setQ(e.target.value);setPage(1)}}/>
  <div className="sm-chips pr-chips" role="group" aria-label={t('اعرض')}>{([['all',t('الكل'),counts?.active],['no_photo',t('من غير صورة'),counts?.no_photo],['off',t('مش في الموقع'),counts?counts.active-counts.on_site:undefined]] as [ProductFilter,string,number|undefined][]).map(([k,label,n])=>
   <button key={k} type="button" aria-pressed={filter===k} className={filter===k?'on':''} onClick={()=>{setFilter(k);setPage(1)}}>{label}{n!==undefined&&<b> {n}</b>}</button>)}</div>
  {quick&&<p className="ed-hint">{t('اكتب الأسعار الجديدة. مفيش حاجة بتتغيّر في الكاشير والموقع غير لما تدوس «احفظ الأسعار».')}</p>}
  {leaving&&<div className="sm-err-box pr-leaving" role="alert"><p>{tf('عندك {n} سعر لسه ما اتحفظش.',{n:pending.ready.length+pending.bad.length})}</p>
   <div className="sm-row-btns"><button type="button" className="mz-btn primary" disabled={saving} onClick={()=>void savePrices().then(ok=>{if(ok)onClose()})}>{t('احفظ الأسعار')}</button>
    <button type="button" className="mz-btn ghost" onClick={()=>{closeQuick();onClose()}}>{t('اخرج من غير حفظ')}</button></div></div>}
  {lastBatch&&!quick&&<div className="sm-known pr-batch" role="status"><span>{lastBatch.length===1?t('اتحفظ سعر واحد في المخزن والكاشير والموقع.'):tf('اتحفظت {n} أسعار في المخزن والكاشير والموقع.',{n:lastBatch.length})}</span>
   <button type="button" className="mz-btn ghost" disabled={saving} onClick={()=>void undoBatch()}>{t('رجّع الأسعار اللي قبلها')}</button></div>}
  {error&&<p className="sm-err" role="alert">{error}</p>}
  <ul className="pr-list" aria-busy={loading}>
   {items.map(r=><li key={r.id} className={busy===r.id?'is-busy':''}>
    {r.image_url&&r.has_image_record?<button type="button" className="pr-img" aria-label={tf('صورة {name}',{name:name(r)})} onClick={()=>setForm(r)}><img src={r.image_url} alt="" loading="lazy"/></button>
     :<label className="pr-img is-empty"><input type="file" accept="image/*" hidden onChange={e=>void photo(r,e.target.files?.[0])}/>{CAMERA}<b>{t('صورة')}</b></label>}
    <button type="button" className="pr-t" onClick={()=>setForm(r)}><b>{name(r)}</b><small>{[priceLabel(r.price,uiLang),category(r)].filter(Boolean).join(' · ')}</small>
     {rowState[r.id]&&<span className={'pr-rowstate is-'+rowState[r.id]} aria-live="polite">{rowState[r.id]==='saved'?t('اتحفظ ✓'):t('ما اتحفظش')}</span>}</button>
    {quick?<span className={'pr-quick'+(pending.ready.some(c=>c.id===r.id)?' is-changed':'')+(badRows.includes(r.id)?' is-bad':'')}>
      <input className="sm-inp" inputMode="decimal" dir="ltr" aria-label={tf('سعر {name}',{name:name(r)})} value={edits[r.id]?.typed??priceInput(r.price)}
       onChange={e=>{const typed=e.target.value;setEdits(x=>({...x,[r.id]:{id:r.id,was:x[r.id]?.was??priceInput(r.price),typed,name:name(r)}}));setBadRows(b=>b.filter(id=>id!==r.id))}}/>
      {pending.ready.some(c=>c.id===r.id)&&<small>{tf('كان {price}',{price:priceLabel(edits[r.id].was,uiLang)})}</small>}
      {badRows.includes(r.id)&&<small className="pr-bad">{t('اكتب رقم')}</small>}</span>
     :<span className="pr-on"><Toggle id={'pr-on-'+r.id} on={r.on_site} disabled={busy===r.id} label={tf('{name} في الموقع',{name:name(r)})} onChange={on=>void flip(r,on)}/><small>{t('في الموقع')}</small></span>}
   </li>)}
   {!loading&&!items.length&&<li className="pr-empty">{t('مفيش منتجات هنا.')}</li>}
  </ul>
  {quick&&<div className="pr-savebar" role="group" aria-label={t('غيّر أسعار كتير')}>
   <button type="button" className="mz-btn primary big" disabled={saving} aria-busy={saving} onClick={()=>void savePrices()}>{saving&&<span className="sm-spin" aria-hidden/>}{pending.ready.length?tf('احفظ الأسعار ({n})',{n:pending.ready.length}):t('احفظ الأسعار')}</button>
   <button type="button" className="mz-btn ghost big" disabled={saving} onClick={closeQuick}>{t('إلغاء')}</button>
  </div>}
  {pages>1&&<div className="sm-row-btns pr-pages"><button type="button" className="mz-btn ghost" disabled={page<=1} onClick={()=>setPage(page-1)}>{t('السابق')}</button>
   <span className="sm-hint">{tf('صفحة {n} من {m} · {total} منتج',{n:page,m:pages,total})}</span>
   <button type="button" className="mz-btn ghost" disabled={page>=pages} onClick={()=>setPage(page+1)}>{t('اللي بعده')}</button></div>}
  {form&&<ProductFormSheet row={form==='new'?null:form} categories={categories} edit={edit} switches={sw} simple={simple}
   onSaved={()=>changed()} onClose={()=>setForm(null)}/>}
 </div>;
}
