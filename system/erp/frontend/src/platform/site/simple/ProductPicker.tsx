import {useEffect,useRef,useState} from 'react';
import {SiteApiError} from '../studio/sitePages';
import {getUILang,useUILang} from '../studio/uiStrings';
import {t,tf} from './simpleStrings';
import type {ProductFilter,ProductRow,ProductSwitches,SimpleClient} from './simpleApi';

/** «اختار بنفسك»: the shop's products with one «يظهر في الموقع» switch each (ADR-017 D3/D4).
    Every switch is written at once; nothing waits for the build. */
export default function ProductPicker({client,switches,onClose,initialFilter='all',closeLabel}:{client:SimpleClient;switches:ProductSwitches;onClose:()=>void;initialFilter?:ProductFilter;closeLabel?:string}){
 const lang=useUILang();
 const [filter,setFilter]=useState<ProductFilter>(initialFilter),[q,setQ]=useState(''),[page,setPage]=useState(1);
 const [items,setItems]=useState<ProductRow[]>([]),[pages,setPages]=useState(1),[total,setTotal]=useState(0);
 const [loading,setLoading]=useState(true),[error,setError]=useState(''),[busy,setBusy]=useState<string|null>(null);
 const [count,setCount]=useState(switches.counts.on_site);
 const seq=useRef(0);
 useEffect(()=>{
  const mine=++seq.current;setLoading(true);setError('');
  const timer=setTimeout(()=>{client.products({filter,q,page,per_page:50}).then(r=>{if(seq.current!==mine)return;setItems(r.items);setPages(Math.max(1,r.pages));setTotal(r.total)}).catch(()=>{if(seq.current===mine)setError(t('مقدرناش نحمّل المنتجات. جرّب تاني.'))}).finally(()=>{if(seq.current===mine)setLoading(false)})},q?250:0);
  return()=>clearTimeout(timer);
 },[filter,q,page]);
 async function flip(row:ProductRow,on:boolean){
  setBusy(row.id);setError('');
  try{
   const r=await client.setProducts(switches.consent_version,[{product_id:row.id,on_site:on}]);
   setCount(r.on_site_count);
   const dropped=Array.isArray(r.dropped_inactive)?r.dropped_inactive.includes(row.id):false;
   setItems(list=>list.map(x=>x.id===row.id?{...x,on_site:dropped?false:on}:x));
   if(dropped)setError(t('المنتج ده مش نشط في المخزن، فمش هيظهر في الموقع.'));
  }catch(e){
   if(e instanceof SiteApiError&&e.status===409)setError(t('الموقع اتغيّر من مكان تاني. افتح الاستوديو تاني.'));
   else if(e instanceof SiteApiError&&e.status===422&&e.detail)setError(e.detail);
   else setError(t('المنتج اتساب زي ما هو. جرّب تاني.'));
  }finally{setBusy(null)}
 }
 const name=(r:ProductRow)=>(lang==='en'&&r.name_en)||r.name;
 const price=(r:ProductRow)=>{const n=Number(r.price);return r.price===null||!Number.isFinite(n)?'':(getUILang()==='ar'?`${n.toLocaleString('en-US')} ج.م`:`EGP ${n.toLocaleString('en-US')}`)};
 return <div className="sm-sheet-wrap" role="presentation" onClick={e=>{if(e.target===e.currentTarget)onClose()}}>
  <div className="sm-sheet sm-picker" role="dialog" aria-modal="true" aria-labelledby="sm-pick-title">
   <div className="sm-sheet-head"><h2 id="sm-pick-title">{t('المنتجات اللي في الموقع')}</h2><button type="button" className="mz-btn ghost" onClick={onClose}>{closeLabel??t('تمام')}</button></div>
   <p className="sm-hint">{tf('{n} من {m} منتج في الموقع. الموقع بيعرض لحد {limit} منتج.',{n:count,m:switches.counts.active,limit:switches.limit})}</p>
   <input className="sm-inp" type="search" value={q} placeholder={t('دوّر على منتج')} aria-label={t('دوّر على منتج')} onChange={e=>{setQ(e.target.value);setPage(1)}}/>
   <div className="sm-chips" role="group" aria-label={t('اعرض')}>{([['all',t('الكل')],['no_photo',t('من غير صورة')],['off',t('مش في الموقع')]] as [ProductFilter,string][]).map(([k,label])=><button key={k} type="button" aria-pressed={filter===k} className={filter===k?'on':''} onClick={()=>{setFilter(k);setPage(1)}}>{label}</button>)}</div>
   {filter==='no_photo'&&<p className="sm-hint">{t('ضيف الصور من صفحة كل منتج في المخزن')} <a className="sm-textbtn" href="/products" target="_blank" rel="noopener">{t('افتح المخزن')}</a></p>}
   {error&&<p className="sm-err" role="alert">{error}</p>}
   <ul className="sm-plist" aria-busy={loading}>
    {items.map(r=><li key={r.id}>
     <span className="sm-pimg">{r.image_url&&r.has_image_record?<img src={r.image_url} alt="" loading="lazy"/>:<small>{t('من غير صورة')}</small>}</span>
     <label htmlFor={'sm-p-'+r.id}><b>{name(r)}</b><small>{price(r)}</small>{r.medicine&&<small>{r.medicine==='controlled'?t('دوا مراقب، مش بيظهر في الموقع'):t('بروشتة: بيظهر في الموقع من غير طلب')}</small>}</label>
     <span className="sm-tgl"><input type="checkbox" role="switch" id={'sm-p-'+r.id} aria-label={t('يظهر في الموقع')} checked={r.on_site} disabled={busy===r.id||r.medicine==='controlled'} onChange={e=>void flip(r,e.target.checked)}/><span aria-hidden/></span>
    </li>)}
    {!loading&&!items.length&&<li className="sm-empty">{t('مفيش منتجات هنا.')}</li>}
   </ul>
   {pages>1&&<div className="sm-row-btns"><button type="button" className="mz-btn ghost" disabled={page<=1} onClick={()=>setPage(page-1)}>{t('السابق')}</button><span className="sm-hint">{tf('صفحة {n} من {m} · {total} منتج',{n:page,m:pages,total})}</span><button type="button" className="mz-btn ghost" disabled={page>=pages} onClick={()=>setPage(page+1)}>{t('اللي بعده')}</button></div>}
  </div>
 </div>;
}
