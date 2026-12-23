// The editor's sheets (studio-simple/edit.html): text, photo and product. A sheet slides up from
// the bottom on a phone and sits beside the page on a computer, so the page behind it changes
// as the owner types.
import {useEffect,useId,useRef,useState,type ReactNode} from 'react';
import {SiteApiError} from '../../studio/sitePages';
import {fieldLimitNotice} from '../../studio/nativeTree';
import type {MediaClient,MediaItem} from '../../studio/mediaLibrary';
import type {ProductSwitches,SimpleClient} from '../simpleApi';
import {PRODUCTS_CONSENT_VERSION} from '../simpleApi';
import {fieldMax,parsePrice,type Lang,type TextField} from './editModel';
import {pictureProblem,type EditClient,type StockProduct} from './editApi';
import {t} from './editStrings';

const X=<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden><path d="M6 6l12 12M18 6 6 18"/></svg>;
export const CAMERA=<svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round" aria-hidden><path d="M4 8h3l2-3h6l2 3h3v11H4z"/><circle cx="12" cy="13" r="3.5"/></svg>;

export function Sheet({title,where,onClose,children,foot,wide=false}:{title:string;where?:string;onClose:()=>void;children:ReactNode;foot?:ReactNode;wide?:boolean}){
 const id=useId();
 useEffect(()=>{
  const esc=(e:KeyboardEvent)=>{if(e.key==='Escape')onClose()};
  document.addEventListener('keydown',esc);
  return()=>document.removeEventListener('keydown',esc);
 },[onClose]);
 return <div className={'ed-sheet-wrap'+(wide?' is-wide':'')} role="presentation" onClick={e=>{if(e.target===e.currentTarget)onClose()}}>
  <section className="ed-sheet" role="dialog" aria-modal="false" aria-labelledby={id}>
   <i className="ed-grab" aria-hidden/>
   <header className="ed-sheet-head"><div><h2 id={id}>{title}</h2>{where&&<small>{where}</small>}</div><button type="button" className="ed-x" aria-label={t('اقفل')} onClick={onClose}>{X}</button></header>
   <div className="ed-sheet-body">{children}</div>
   {foot&&<footer className="ed-sheet-foot">{foot}</footer>}
  </section>
 </div>;
}

function langLabel(l:Lang){return l==='ar'?t('بالعربي'):t('بالإنجليزي')}

/** One field per language: the one being edited first, the other right under it. */
export function TextSheet({title,where,field,type,langs,current,values,plain,onType,onClose,onAdvanced,note}:{
 title:string;where:string;field:TextField|'item';type:string;langs:Lang[];current:Lang;values:Record<Lang,string>;plain:boolean;
 onType:(lang:Lang,value:string)=>void;onClose:()=>void;onAdvanced:()=>void;note?:string}){
 const order=[current,...langs.filter(l=>l!==current)];
 const multi=field==='html';
 const max=field==='item'?120:fieldMax(type,field);
 const first=useRef<HTMLInputElement&HTMLTextAreaElement|null>(null);
 const [copied,setCopied]=useState(false);
 useEffect(()=>{if(plain&&typeof matchMedia==='function'&&matchMedia('(hover:hover)').matches)first.current?.focus()},[]);
 return <Sheet title={title} where={where} onClose={onClose} foot={<button type="button" className="mz-btn primary big ed-done" onClick={onClose}>{t('تمام')}</button>}>
  {!plain?<div className="ed-note"><p>{t('النص ده فيه تنسيق (روابط أو خط تقيل أو نقط). عدّله من الوضع المتقدّم عشان التنسيق ميضيعش.')}</p>
   <blockquote dir="auto">{values[current]||values[order[1]]}</blockquote>
   <button type="button" className="mz-btn ghost" onClick={onAdvanced}>{t('افتحه في الوضع المتقدّم')}</button></div>
  :order.map((l,i)=>{
   const v=values[l]??'';
   const missing=!v.trim();
   const limit=max>0?fieldLimitNotice(v.length,max,current==='ar'):null;
   const Tag=multi?'textarea':'input';
   return <label key={l} className={'ed-field'+(missing&&i>0?' is-missing':'')}>
    <span className="ed-field-top"><b>{langLabel(l)}</b>{missing&&i>0&&<em className="ed-flag">{t('ناقص')}</em>}
     {l==='en'&&langs.includes('ar')&&missing&&values.ar?.trim()&&<button type="button" className="ed-link" onClick={e=>{e.preventDefault();onType('en',values.ar);setCopied(true)}}>{t('انسخ من العربي')}</button>}</span>
    <Tag ref={i===0?first:undefined} className="sm-inp ed-inp" dir={l==='ar'?'rtl':'ltr'} lang={l} value={v} maxLength={max>0&&!multi?max:undefined}
     rows={multi?Math.min(10,Math.max(3,v.split('\n').length+1)):undefined}
     onChange={e=>onType(l,(e.target as HTMLInputElement).value)}/>
    {limit&&<small className="ed-limit">{limit}</small>}
    {missing&&i>0&&<small className="ed-hint">{l==='en'?t('لسه مكتوبش بالإنجليزي. الصفحة الإنجليزي هتعرض العربي لحد ما تكتبه، ومش هيوقف حاجة.'):t('لسه مكتوبش بالعربي. الصفحة العربي مش هتعرضه لحد ما تكتبه.')}</small>}
   </label>;
  })}
  {copied&&<p className="ed-ok" role="status">{t('اتنسخ العربي. عدّله لإنجليزي لما تقدر.')}</p>}
  {note&&<p className="ed-hint">{note}</p>}
 </Sheet>;
}

function pictureError(e:unknown):string{
 if(e==='type')return t('الصورة لازم تكون PNG أو JPEG أو GIF أو WebP.');
 if(e==='size')return t('الصورة أكبر من 5 ميجا. اختار صورة أصغر.');
 if(e instanceof SiteApiError&&e.status===403)return t('محتاج صلاحية المخزن: اطلب من صاحب المحل.');
 if(e instanceof SiteApiError&&e.detail&&e.status<500)return e.detail;
 return t('مقدرناش نرفع الصورة. جرّب تاني.');
}

/** The site's photos once each: the same picture uploaded twice is one choice. */
export function uniquePhotos(items:MediaItem[]):MediaItem[]{
 const seen=new Set<string>(),out:MediaItem[]=[];
 for(const i of items){
  if(!(i.content_type??'').startsWith('image/'))continue;
  const key=`${i.size}|${i.content_type}|${(i.name??'').trim().toLowerCase()}`;
  if(seen.has(key)||seen.has(i.url))continue;
  seen.add(key);seen.add(i.url);out.push(i);
 }
 return out;
}

export type PhotoChoice={url:string;label:string};

/** Where a picture comes from: the phone, the site's photos, or the products' own photos. */
export function PicturePicker({media,src,onPick,productPhotos=[]}:{media:MediaClient;src:string;onPick:(url:string)=>void;productPhotos?:PhotoChoice[]}){
 const [items,setItems]=useState<MediaItem[]|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const file=useRef<HTMLInputElement|null>(null);
 useEffect(()=>{media.list().then(r=>setItems(uniquePhotos(r.items))).catch(()=>setItems([]))},[media]);
 async function upload(f:File|undefined){
  if(!f)return;
  const problem=pictureProblem(f);
  if(problem){setError(pictureError(problem));return}
  setBusy(true);setError('');
  try{const item=await media.upload(f);setItems(list=>uniquePhotos([item,...(list??[])]));onPick(item.url)}
  catch(e){setError(pictureError(e))}
  finally{setBusy(false);if(file.current)file.current.value=''}
 }
 const products=productPhotos.filter((p,i,a)=>p.url&&a.findIndex(x=>x.url===p.url)===i).slice(0,12);
 return <>
  <input ref={file} type="file" accept="image/png,image/jpeg,image/gif,image/webp" hidden onChange={e=>void upload(e.target.files?.[0])}/>
  <button type="button" className="mz-btn big ed-wide ed-upload" disabled={busy} aria-busy={busy} onClick={()=>file.current?.click()}>{busy?<span className="sm-spin" aria-hidden/>:CAMERA}{busy?t('بنرفع الصورة…'):t('ارفع صورة من موبايلك')}</button>
  {error&&<p className="sm-err" role="alert">{error}</p>}
  <div className="ed-field"><span className="ed-field-top"><b>{t('اختار من صورك')}</b></span>
   {items===null?<p className="ed-hint">…</p>:items.length?<div className="ed-roll">{items.slice(0,24).map(i=><button key={i.id} type="button" aria-pressed={i.url===src} className={i.url===src?'on':''} aria-label={i.name??t('صورة')} onClick={()=>onPick(i.url)}><img src={i.url} alt="" loading="lazy"/></button>)}</div>
    :<p className="ed-hint">{t('لسه مفيش صور مرفوعة.')}</p>}
  </div>
  {products.length>0&&<div className="ed-field"><span className="ed-field-top"><b>{t('من صور منتجاتك')}</b></span>
   <div className="ed-roll is-products">{products.map(p=><button key={p.url} type="button" aria-pressed={p.url===src} className={p.url===src?'on':''} aria-label={p.label} onClick={()=>onPick(p.url)}><img src={p.url} alt="" loading="lazy"/></button>)}</div>
  </div>}
  <p className="ed-hint">{t('أي صورة من موبايلك، لحد 5 ميجا.')}</p>
 </>;
}

/** The picture as it is now. Decorative art (the Studio's sample sculpture) is not a photo, so it
    is never shown as an empty black box. */
export function PhotoNow({src,decorative=false}:{src:string;decorative?:boolean}){
 if(src)return <div className="ed-photo-now"><img src={src} alt=""/></div>;
 return <div className="ed-photo-now is-empty">{CAMERA}<span>{decorative?t('ده رسم زينة مثال، مش صورة من عندك.'):t('مفيش صورة لسه.')}</span></div>;
}

/** A picture on the page: a new one from the phone, the site's photos or the products' photos,
    and what it shows in plain words (its alt text) per language. */
export function PhotoSheet({where,src,background,decorative=false,langs,current,alts,media,productPhotos,onPick,onAlt,onRemove,onClose}:{
 where:string;src:string;background:boolean;decorative?:boolean;langs:Lang[];current:Lang;alts:Record<Lang,string>;media:MediaClient;productPhotos?:PhotoChoice[];
 onPick:(url:string)=>void;onAlt:(lang:Lang,value:string)=>void;onRemove?:()=>void;onClose:()=>void}){
 const order=[current,...langs.filter(l=>l!==current)];
 return <Sheet title={background?t('صورة الخلفية'):t('الصورة')} where={where} onClose={onClose} foot={<button type="button" className="mz-btn primary big ed-done" onClick={onClose}>{t('تمام')}</button>}>
  <PhotoNow src={src} decorative={decorative}/>
  <PicturePicker media={media} src={src} onPick={onPick} productPhotos={productPhotos}/>
  {background?<>
   <p className="ed-hint">{t('الصورة بتظهر ورا كلام القسم، وبنغمّقها شوية عشان الكلام يفضل واضح.')}</p>
   {src&&onRemove&&<button type="button" className="mz-btn ghost" onClick={onRemove}>{t('شيل الصورة')}</button>}
  </>:<div className="ed-field"><span className="ed-field-top"><b>{t('الصورة فيها إيه؟')}</b></span>
   <small className="ed-hint">{t('جملة قصيرة للي مش بيشوفوا الصور ولجوجل، زي «فني بيصلّح لابتوب».')}</small>
   {order.map(l=><input key={l} className="sm-inp ed-inp" dir={l==='ar'?'rtl':'ltr'} lang={l} aria-label={t('الصورة فيها إيه؟')+' · '+langLabel(l)} placeholder={langLabel(l)} value={alts[l]??''} maxLength={fieldMax('image','alt')||500} onChange={e=>onAlt(l,e.target.value)}/>)}
  </div>}
 </Sheet>;
}

function writeError(e:unknown):string{
 if(e instanceof SiteApiError&&e.status===403)return t('محتاج صلاحية المخزن: اطلب من صاحب المحل.');
 if(e instanceof SiteApiError&&e.status===422)return t('اكتب السعر بالأرقام، زي 265 أو 99.50');
 if(e instanceof SiteApiError&&e.detail&&e.status<500)return e.detail;
 return t('مقدرناش نسجّل التغيير. جرّب تاني.');
}

function priceText(v:StockProduct['retail_price']):string{
 if(v===null||v===undefined)return '';
 const n=Number(v);
 return Number.isFinite(n)?String(Math.round(n*100)/100):String(v);
}

/** A product from stock, tapped on the page: its selling price (the till's), its photo and its
    «يظهر في الموقع» switch, written through Inventory's own endpoints and the switches API. */
export function ProductSheet({productId,uiLang,edit,simple,onChanged,onClose}:{productId:string;uiLang:Lang;edit:EditClient;simple:SimpleClient;onChanged:()=>void;onClose:()=>void}){
 const [p,setP]=useState<StockProduct|null>(null),[sw,setSw]=useState<ProductSwitches|null>(null);
 const [price,setPrice]=useState(''),[saved,setSaved]=useState(''),[busy,setBusy]=useState<''|'price'|'photo'|'switch'>(''),[error,setError]=useState('');
 const file=useRef<HTMLInputElement|null>(null);
 const loadedPrice=useRef('');
 useEffect(()=>{
  edit.product(productId).then(r=>{setP(r);const v=priceText(r.retail_price);setPrice(v);loadedPrice.current=v}).catch(e=>setError(writeError(e)));
  simple.switches().then(setSw).catch(()=>setSw(null));
 },[productId]);
 const onSite=!!sw?.on_site.includes(productId);
 async function savePrice():Promise<boolean>{
  const typed=price.trim();
  if(typed===loadedPrice.current)return true;
  const value=parsePrice(typed);
  if(value===null){setError(t('اكتب السعر بالأرقام، زي 265 أو 99.50'));return false}
  setBusy('price');setError('');
  try{const r=await edit.setPrice(productId,value);setP(r);const v=priceText(r.retail_price);loadedPrice.current=v;setPrice(v);setSaved(t('السعر الجديد اتسجّل في المخزن والكاشير'));onChanged();return true}
  catch(e){setError(writeError(e));return false}
  finally{setBusy('')}
 }
 async function photo(f:File|undefined){
  if(!f)return;
  const problem=pictureProblem(f);
  if(problem){setError(pictureError(problem));return}
  setBusy('photo');setError('');
  try{const r=await edit.setProductImage(productId,f);setP(x=>x?{...x,image_url:r.image_url}:x);onChanged()}
  catch(e){setError(pictureError(e))}
  finally{setBusy('');if(file.current)file.current.value=''}
 }
 async function flip(on:boolean){
  setBusy('switch');setError('');
  try{await simple.setProducts(sw?.consent_version??PRODUCTS_CONSENT_VERSION,[{product_id:productId,on_site:on}]);setSw(await simple.switches());onChanged()}
  catch(e){setError(writeError(e))}
  finally{setBusy('')}
 }
 async function done(){if(await savePrice())onClose()}
 const name=p?(uiLang==='en'&&p.name_en?p.name_en:p.name):'…';
 return <Sheet title={name} where={t('منتج من المخزن')} onClose={()=>void done()} foot={<button type="button" className="mz-btn primary big ed-done" disabled={busy==='price'} onClick={()=>void done()}>{t('تمام')}</button>}>
  <div className="ed-prod">
   <input ref={file} type="file" accept="image/png,image/jpeg,image/gif,image/webp" hidden onChange={e=>void photo(e.target.files?.[0])}/>
   <button type="button" className={'ed-prod-img'+(p?.image_url?'':' is-empty')} disabled={!p||busy==='photo'} aria-busy={busy==='photo'} aria-label={p?.image_url?t('غيّر الصورة'):t('+ صورة')} onClick={()=>file.current?.click()}>
    {busy==='photo'?<span className="sm-spin" aria-hidden/>:p?.image_url?<img src={p.image_url} alt=""/>:<span>{CAMERA}<b>{t('+ صورة')}</b></span>}
   </button>
   <label className="ed-field ed-price"><span className="ed-field-top"><b>{t('سعر البيع')}</b></span>
    <span className="ed-price-in"><input className="sm-inp" inputMode="decimal" dir="ltr" disabled={!p} value={price} onChange={e=>{setPrice(e.target.value);setSaved('')}} onBlur={()=>void savePrice()} onKeyDown={e=>{if(e.key==='Enter')void savePrice()}}/><b>{t('ج.م')}</b></span>
   </label>
  </div>
  <p className="ed-hint">{t('ده نفس سعر البيع في المخزن والكاشير. لو غيّرته هنا يتغيّر هناك كمان، ويظهر في الموقع على طول من غير ما تنشر.')}</p>
  {busy==='price'&&<p className="ed-hint" role="status">{t('بنسجّل…')}</p>}
  {saved&&<p className="ed-ok" role="status">{saved}</p>}
  {sw&&!sw.show_prices&&<p className="ed-warn">{t('الأسعار مقفولة في الموقع دلوقتي، فالعميل مش بيشوف السعر لحد ما تشغّل «اعرض الأسعار».')}</p>}
  {error&&<p className="sm-err" role="alert">{error}</p>}
  <p className="ed-hint">{t('الصورة بتتحفظ على المنتج نفسه في المخزن، فتظهر في كل مكان المنتج ظاهر فيه في الموقع.')}</p>
  <div className="sm-setrow ed-setrow">
   <label className="sm-setrow-t" htmlFor={'ed-on-'+productId}><b>{t('يظهر في الموقع')}</b><small>{onSite?t('لو قفلته: يختفي من الموقع بس، ويفضل يتباع في الكاشير.'):t('المنتج ده مش في الموقع دلوقتي.')}</small></label>
   <span className="sm-tgl"><input type="checkbox" role="switch" id={'ed-on-'+productId} checked={onSite} disabled={!sw||busy==='switch'} onChange={e=>void flip(e.target.checked)}/><span aria-hidden/></span>
  </div>
  <a className="mz-btn ghost ed-wide" href="/products" target="_blank" rel="noopener">{t('افتح المنتج في المخزن')}</a>
 </Sheet>;
}

/** Starter content (a sample picture, a placeholder line, the home page printing its own title):
    one tap to put the shop's own in, or to take it off. */
export function StarterSheet({kind,where,said,productPhotos,onWrite,onPhoto,onPickPhoto,onRemove,canRemove,onKeep,onClose}:{
 kind:'image'|'text'|'title';where:string;said:string;productPhotos:PhotoChoice[];
 onWrite:()=>void;onPhoto:()=>void;onPickPhoto:(p:PhotoChoice)=>void;onRemove:()=>void;canRemove:boolean;onKeep:()=>void;onClose:()=>void}){
 const [picking,setPicking]=useState(false);
 const title=kind==='image'?t('ده صورة مثال'):t('ده كلام مثال');
 const note=kind==='image'?t('الصورة دي جت مع التصميم، ومش من محلك. حط صورة من منتجاتك أو من موبايلك، أو شيلها.')
  :kind==='title'?t('ده اسم الصفحة مكتوب عنوان. العميل عارف إنه في الرئيسية، فالأحسن تكتب جملة عن محلك أو تشيله.')
  :t('الكلام ده جه مع التصميم، ومش بكلامك. اكتب كلامك مكانه، أو شيله.');
 const photos=productPhotos.filter((p,i,a)=>p.url&&a.findIndex(x=>x.url===p.url)===i).slice(0,12);
 return <Sheet title={title} where={where} onClose={onClose} foot={<button type="button" className="mz-btn ghost big ed-done" onClick={onKeep}>{t('سيبه دلوقتي')}</button>}>
  <p className="ed-hint">{note}</p>
  {kind==='image'?<PhotoNow src="" decorative/>:said&&<blockquote className="ed-said" dir="auto">{said}</blockquote>}
  {kind==='image'?<>
   <button type="button" className="mz-btn big ed-wide ed-upload" disabled={!photos.length} onClick={()=>setPicking(!picking)}>{t('حط صورة من منتجاتك')}</button>
   {picking&&<div className="ed-roll is-products">{photos.map(p=><button key={p.url} type="button" aria-label={p.label} onClick={()=>onPickPhoto(p)}><img src={p.url} alt="" loading="lazy"/></button>)}</div>}
   {!photos.length&&<p className="ed-hint">{t('مفيش صور منتجات في الموقع لسه.')}</p>}
   <button type="button" className="mz-btn ghost big ed-wide" onClick={onPhoto}>{t('ارفع صورة أو اختار من صورك')}</button>
  </>:<button type="button" className="mz-btn big ed-wide ed-upload" onClick={onWrite}>{t('اكتب كلامك')}</button>}
  <button type="button" className="mz-btn ghost big ed-wide ed-remove" disabled={!canRemove} onClick={onRemove}>{t('شيل')}</button>
  {!canRemove&&<p className="ed-hint">{t('ده آخر حاجة في الصفحة، فمينفعش يتشال.')}</p>}
 </Sheet>;
}
