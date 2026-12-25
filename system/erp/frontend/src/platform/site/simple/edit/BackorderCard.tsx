/** «البيع لو مش متوفر» on the products screen (sf3 trial): the per-product «السماح بالبيع عند نفاد
    المخزون» for every product at once, with how many it covers, and optionally one preparation time
    for all of them (the site adds it to the delivery days). */
import {useEffect,useState} from 'react';
import {SiteApiError} from '../../studio/sitePages';
import type {BackorderView,SimpleClient} from '../simpleApi';
import {t,tf} from './editStrings';

const DAYS=/^\d{1,2}$/;

/** The days to send, or 'bad' when they are not 0–90 in order; both empty sends none. */
export function bulkDays(lo:string,hi:string):{days_min:number|null;days_max:number|null}|'bad'{
 const a=lo.trim(),b=hi.trim();
 if(!a&&!b)return {days_min:null,days_max:null};
 if((a&&!DAYS.test(a))||(b&&!DAYS.test(b)))return 'bad';
 const min=Number(a||b),max=Number(b||a);
 return min>90||max>90||max<min?'bad':{days_min:min,days_max:max};
}

export default function BackorderCard({simple}:{simple:SimpleClient}){
 const [view,setView]=useState<BackorderView|null>(null),[lo,setLo]=useState(''),[hi,setHi]=useState('');
 const [state,setState]=useState<'idle'|'saving'|'failed'|'denied'>('idle'),[changed,setChanged]=useState<number|null>(null);
 useEffect(()=>{simple.backorder().then(setView).catch(e=>{if(e instanceof SiteApiError&&e.status===403)setState('denied')})},[simple]);
 if(state==='denied'||!view||!view.products)return null;
 const days=bulkDays(lo,hi);
 async function apply(){
  if(days==='bad')return;
  setState('saving');setChanged(null);
  try{const v=await simple.setBackorder(days);setView(v);setChanged(v.changed);setState('idle')}catch{setState('failed')}
 }
 const box='sm-inp';
 return <section className="pr-card" aria-label={t('البيع لو مش متوفر')}>
  <h2>{t('البيع لو مش متوفر')}</h2>
  <p className="ed-hint">{tf('{allowed} من {n} منتج مسموح بيعهم لو خلصوا من المخزن.',{allowed:view.allowed,n:view.products})}</p>
  <p className="ed-hint">{tf('المنتجات اللي مش بتعد مخزونها بتتباع «بالطلب» على طول؛ الإذن ده بيفرق للي بتعد مخزونها ({n}).',{n:view.tracked})}</p>
  <div className="sm-field"><span>{t('مدة التجهيز لو مش متوفر (اختياري)')}</span>
   <div style={{display:'flex',alignItems:'center',gap:8}}>
    <input className={box} style={{width:72}} inputMode="numeric" dir="ltr" maxLength={2} placeholder="2" aria-label={t('مدة التجهيز لو مش متوفر (اختياري)')}
     value={lo} onChange={e=>{setLo(e.target.value);setChanged(null)}}/>
    <span>{t('لـ')}</span>
    <input className={box} style={{width:72}} inputMode="numeric" dir="ltr" maxLength={2} placeholder="4" aria-label={t('لـ')}
     value={hi} onChange={e=>{setHi(e.target.value);setChanged(null)}}/>
    <span>{t('أيام')}</span>
   </div>
  </div>
  <p className="ed-hint">{t('الموقع بيضيفها على أيام التوصيل. لو كتبتها هنا بتتكتب لكل المنتجات؛ فاضية: كل منتج بمدته.')}</p>
  {days==='bad'&&<p className="sm-err" role="alert">{t('مدة التجهيز عدد أيام من 0 لـ 90، و«من» أقل من «إلى» أو زيها.')}</p>}
  <div className="sm-row-btns"><button type="button" className="mz-btn primary" disabled={days==='bad'||state==='saving'} onClick={()=>void apply()}>
   {tf('اسمح بالبيع لو مش متوفر لكل المنتجات ({n})',{n:view.products})}</button>
   {changed!==null&&<span className="sm-hint" role="status">{tf('اتغيّر {n} منتج ✓',{n:changed})}</span>}
   {state==='failed'&&<span className="sm-err" role="alert">{t('ما اتحفظش. جرّب تاني.')}</span>}</div>
 </section>;
}
