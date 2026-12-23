import {t} from './uiStrings';
import {useEffect,useRef,useState} from 'react';
import {newPagePayload} from './newPage';
import {slugFromName,SiteApiError,type PageDetail,type SitePagesClient} from './sitePages';

/** Create a page: a title in either or both content languages plus its address. The
    studio opens the new draft straight away; nothing is published and no existing
    page is replaced. */
export default function NewPage({api,onCreated,onCancel}:{api:SitePagesClient;onCreated:(page:PageDetail)=>void;onCancel:()=>void}){
 const [titleAr,setTitleAr]=useState(''),[titleEn,setTitleEn]=useState('');
 const [slug,setSlug]=useState(''),[slugEdited,setSlugEdited]=useState(false);
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[uncertain,setUncertain]=useState(false);
 const titleRef=useRef<HTMLInputElement>(null),pending=useRef(false);
 useEffect(()=>{titleRef.current?.focus()},[]);
 // The address stays a suggestion until the person types their own: a Latin title fills
 // it in, an Arabic-only page asks for the address explicitly.
 useEffect(()=>{if(!slugEdited)setSlug(titleEn.trim()?slugFromName(titleEn):'')},[titleEn,slugEdited]);
 async function submit(e:React.FormEvent){
  e.preventDefault();
  if(pending.current)return;
  setError('');
  let payload;
  try{payload=newPagePayload({titles:{ar:titleAr,en:titleEn},slug},{band:true})}
  catch(err){setError(err instanceof Error?err.message:t('راجع بيانات الصفحة.'));return}
  pending.current=true;setBusy(true);
  try{
   const page=await api.createNativePage(payload);
   if(!page.id||page.slug!==payload.slug||page.status!=='draft'||page.published
    ||JSON.stringify(page.draft_tree)!==JSON.stringify(payload.tree)
    ||JSON.stringify(page.titles)!==JSON.stringify(payload.titles))throw Error('Creation response did not match');
   onCreated(page);
  }catch(err){
   if(!(err instanceof SiteApiError&&[409,403,422].includes(err.status)))setUncertain(true);
   setError(err instanceof SiteApiError&&err.isConflict?t('الرابط ده مستخدم قبل كده. اختار رابط تاني. صفحتك الموجودة زي ما هي.')
    :err instanceof SiteApiError&&err.isForbidden?t('الحساب ده مش من حقه ينشئ صفحات. بياناتك لسه موجودة.')
    :t('مقدرناش نتأكد إن الصفحة اتنشأت. حدّث قائمة الصفحات قبل ما تعيد المحاولة عشان متنشئش صفحة تانية. بياناتك لسه موجودة.'));
  }finally{pending.current=false;setBusy(false)}
 }
 return <section className="entry-new-page" aria-labelledby="new-page-title">
  <h2 id="new-page-title">{t('صفحة جديدة')}</h2>
  <p>{t('هنبدأ بعنوان بسيط، ومن غير أي نشر. ده بيضيف مسودة جديدة، ومبيستبدلش أي صفحة موجودة.')}</p>
  <form onSubmit={submit} aria-busy={busy}>
   <fieldset disabled={busy}>
    <label>{t('العنوان بالعربية')}<input ref={titleRef} dir="rtl" value={titleAr} onChange={e=>setTitleAr(e.target.value)} maxLength={120} autoComplete="off"/></label>
    <label>{t('العنوان بالإنجليزية')}<input dir="ltr" value={titleEn} onChange={e=>setTitleEn(e.target.value)} maxLength={120} autoComplete="off"/></label>
    <label>{t('رابط الصفحة')}<input dir="ltr" value={slug} onChange={e=>{setSlugEdited(true);setSlug(e.target.value)}} maxLength={80} required autoComplete="off" spellCheck={false} placeholder="about-us"/><small>{t('حروف إنجليزية صغيرة وأرقام وشرطات مفردة. اختار رابط حتى لو العنوان بالعربي.')}</small></label>
    <p className="entry-new-hint">{t('اكتب عنوان واحد على الأقل: عربي أو إنجليزي. الصفحة اللي ليها عنوانين بتتعرض باللغتين على الموقع.')}</p>
    {error&&<p className="entry-error" role="alert">{error}</p>}
    <div className="entry-new-actions">
     <button className="entry-primary" type="submit" disabled={uncertain}>{busy?t('بننشئ المسودة…'):t('أنشئ الصفحة')}</button>
     <button type="button" onClick={onCancel}>{uncertain?t('اقفل وحدّث الصفحات'):t('إلغاء')}</button>
    </div>
   </fieldset>
  </form>
 </section>;
}
