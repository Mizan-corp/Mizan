/** «البيع لو مش متوفر» on the products screen (sf3 trial): the per-product «السماح بالبيع عند نفاد
    المخزون» for every product at once, with how many it covers, and optionally one preparation time
    for all of them (the site adds it to the delivery days). */
import {useEffect,useState} from 'react';
import {SiteApiError} from '../../studio/sitePages';
import {getUILang} from '../../studio/uiStrings';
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

/** «يومين», «1–2 أيام», «11 يوم» / "2 days", "1–2 days". */
function span(lo:number,hi:number,en:boolean):string{
 if(en)return lo===hi?`${hi} ${hi===1?'day':'days'}`:`${lo}\u2013${hi} days`;
 if(lo!==hi)return `${lo}\u2013${hi} ${hi<=10?'أيام':'يوم'}`;
 return hi===1?'يوم':hi===2?'يومين':`${hi} ${hi>=3&&hi<=10?'أيام':'يوم'}`;
}
/** «منتج واحد», «منتجين», «7 منتجات», «12 منتج» / "1 product", "7 products". */
function products(n:number,en:boolean):string{
 if(en)return `${n} ${n===1?'product':'products'}`;
 return n===1?'منتج واحد':n===2?'منتجين':`${n} ${n>=3&&n<=10?'منتجات':'منتج'}`;
}
/** What is set now (sf6 trial): «7 منتجات 1–2 أيام · 5 منتجات 1–3 أيام · 0 من غير مدة». */
export function leadSummary(v:BackorderView,en=getUILang()==='en'):string{
 const parts=(v.lead_days??[]).map(g=>`${products(g.count,en)} ${span(g.days_min,g.days_max,en)}`);
 const none=Math.max(v.products-v.with_days,0);
 parts.push(en?`${none} without a time`:`${none} من غير مدة`);
 return parts.join(' · ');
}

export default function BackorderCard({simple}:{simple:SimpleClient}){
 const [view,setView]=useState<BackorderView|null>(null),[lo,setLo]=useState(''),[hi,setHi]=useState('');
 const [state,setState]=useState<'idle'|'saving'|'failed'|'denied'>('idle'),[changed,setChanged]=useState<number|null>(null);
 useEffect(()=>{simple.backorder().then(v=>{
  setView(v);
  // The boxes start from what most products take, so they never read as empty when times are set.
  const top=v.lead_days?.[0];
  if(top){setLo(String(top.days_min));setHi(String(top.days_max))}
 }).catch(e=>{if(e instanceof SiteApiError&&e.status===403)setState('denied')})},[simple]);
 if(state==='denied'||!view||!view.products)return null;
 const days=bulkDays(lo,hi);
 // Products whose time is set and differs from the boxes: the button would overwrite them.
 const differ=days==='bad'||days.days_min===null?0:(view.lead_days??[])
  .filter(g=>g.days_min!==days.days_min||g.days_max!==days.days_max).reduce((n,g)=>n+g.count,0);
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
  <p className="pr-counts" data-testid="lead-summary"><b>{t('مدة التجهيز دلوقتي:')}</b> <span>{leadSummary(view)}</span></p>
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
  {differ>0&&days!=='bad'&&days.days_min!==null&&<p className="ed-hint" role="note">{tf('الزرار بيكتب المدة دي على كل المنتجات، حتى الـ {n} اللي مدتهم مختلفة.',{n:differ})}</p>}
  {days==='bad'&&<p className="sm-err" role="alert">{t('مدة التجهيز عدد أيام من 0 لـ 90، و«من» أقل من «إلى» أو زيها.')}</p>}
  <div className="sm-row-btns"><button type="button" className="mz-btn primary" disabled={days==='bad'||state==='saving'} onClick={()=>void apply()}>
   {tf('اسمح بالبيع لو مش متوفر لكل المنتجات ({n})',{n:view.products})}</button>
   {changed!==null&&<span className="sm-hint" role="status">{tf('اتغيّر {n} منتج ✓',{n:changed})}</span>}
   {state==='failed'&&<span className="sm-err" role="alert">{t('ما اتحفظش. جرّب تاني.')}</span>}</div>
 </section>;
}
