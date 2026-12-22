import {useState} from 'react';
import {LangSwitch} from './Shell';
import {rememberSimpleLang,simpleDefaultLang,tIn} from './simpleStrings';
import type {SimpleClient} from './simpleApi';
import './toggle.css';

/** «جرّب الاستوديو البسيط (تجريبي)»: the workspace's own opt-in (ADR-017 D6), shown in today's
    Studio on `?simple=1`. It speaks the Simple Studio's language (Arabic for an Arabic owner or
    browser) whatever today's Studio is set to, and carries its own AR/EN switch. On: records the
    opt-in and opens the Simple Studio. Off: records it and the workspace keeps today's Studio
    (unless the server setting lists it). */
export default function OptInCard({client,enabled,onOpen}:{client:SimpleClient;enabled:boolean;onOpen:()=>void}){
 const [lang,setLang]=useState<'ar'|'en'>(()=>simpleDefaultLang());
 const t=(k:string)=>tIn(lang,k);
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
 return <div className="mz-simple-optin" role="group" aria-labelledby="mz-optin-title" dir={lang==='ar'?'rtl':'ltr'} lang={lang}>
  <div className="mz-simple-optin-t">
   <b id="mz-optin-title">{t('جرّب الاستوديو البسيط (تجريبي)')}</b>
   <small>{t('خمس أسئلة وموقعك يتعمل من منتجاتك. كل حاجة بتتحفظ مسودة، وتقدر ترجع هنا في أي وقت من «وضع متقدّم».')}</small>
   {note&&<small role="status">{note}</small>}{error&&<small role="alert" className="is-err">{error}</small>}
   <LangSwitch lang={lang} onPick={l=>{rememberSimpleLang(l);setLang(l)}} className="mz-optin-lang"/>
  </div>
  <span className="sm-tgl"><input type="checkbox" role="switch" aria-labelledby="mz-optin-title" checked={on} disabled={busy} onChange={e=>void flip(e.target.checked)}/><span aria-hidden/></span>
 </div>;
}
