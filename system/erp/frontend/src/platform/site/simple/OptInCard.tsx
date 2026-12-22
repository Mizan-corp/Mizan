import {useState} from 'react';
import {useUILang} from '../studio/uiStrings';
import {t} from './simpleStrings';
import type {SimpleClient} from './simpleApi';
import './toggle.css';

/** «جرّب الاستوديو البسيط (تجريبي)»: the workspace's own opt-in (ADR-017 D6), shown in today's
    Studio only on `?simple=1`. On: records the opt-in and opens the Simple Studio. Off: records it
    and the workspace keeps today's Studio (unless the server setting lists it). */
export default function OptInCard({client,enabled,onOpen}:{client:SimpleClient;enabled:boolean;onOpen:()=>void}){
 useUILang();
 const [on,setOn]=useState(enabled),[busy,setBusy]=useState(false),[note,setNote]=useState(''),[error,setError]=useState('');
 async function flip(next:boolean){
  setBusy(true);setError('');setNote('');
  try{
   const r=await client.optIn(next);
   setOn(r.enabled);
   if(next){onOpen();return}
   if(r.env)setNote(t('الاستوديو البسيط شغّال لمساحة العمل دي من إعدادات السيرفر، فهيفضل ظاهر.'));
   else setNote(t('رجعنا للاستوديو العادي. صفحاتك زي ما هي.'));
  }catch{setError(t('مقدرناش نغيّر الإعداد ده. جرّب تاني.'))}
  finally{setBusy(false)}
 }
 return <div className="mz-simple-optin" role="group" aria-labelledby="mz-optin-title">
  <div className="mz-simple-optin-t"><b id="mz-optin-title">{t('جرّب الاستوديو البسيط (تجريبي)')}</b><small>{t('خمس أسئلة وموقعك يتعمل من منتجاتك. كل حاجة بتتحفظ مسودة، وتقدر ترجع هنا في أي وقت من «وضع متقدّم».')}</small>{note&&<small role="status">{note}</small>}{error&&<small role="alert" className="is-err">{error}</small>}</div>
  <span className="sm-tgl"><input type="checkbox" role="switch" aria-labelledby="mz-optin-title" checked={on} disabled={busy} onChange={e=>void flip(e.target.checked)}/><span aria-hidden/></span>
 </div>;
}
