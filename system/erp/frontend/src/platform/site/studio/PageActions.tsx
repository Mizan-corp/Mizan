import {useEffect,useState} from 'react';
import {t} from './uiStrings';
import {pageTitlesKey} from './pageTitles';
import {SiteApiError,type PageDetail,type PageSummary,type SitePagesClient} from './sitePages';
import {confirmAction} from './confirmDialog';

/** Rename, archive and reopen one page, from either page list (the Studio home and the
    editor's Pages panel). Rename writes the draft titles only: the address and both
    trees stay, and a published page keeps its public title until the next publish.
    Archive keeps the draft, the published tree and every revision - the public site
    simply stops serving it - so reopening restores the page exactly as it was. */
export default function PageActions({api,page,onRenamed,onChanged,onNotice}:{
 api:SitePagesClient;page:PageSummary;onRenamed?:(page:PageDetail)=>void;onChanged:()=>void;onNotice?:(message:string)=>void;
}){
 const [renaming,setRenaming]=useState(false),[titleAr,setTitleAr]=useState(''),[titleEn,setTitleEn]=useState('');
 const [busy,setBusy]=useState(false),[error,setError]=useState('');
 const archived=page.status==='archived';
 const [access,setAccess]=useState<boolean|null>(null);
 useEffect(()=>{if(page.status!=='published'){setAccess(null);return}let cancelled=false;api.getPublicAccess(page.id).then(a=>{if(!cancelled)setAccess(a.enabled)}).catch(()=>{if(!cancelled)setAccess(null)});return()=>{cancelled=true}},[page.id,page.status]);
 async function toggleAccess(){
  if(busy||access===null)return;
  setBusy(true);
  try{
   const out=await api.setPublicAccess(page.id,!access);
   setAccess(out.enabled);
   onNotice?.(out.enabled?t('الصفحة بقت متاحة للناس على عنوانها العام.'):t('الصفحة بقت خاصة. العنوان العام مش بيفتح لحد ما تسمح بالإتاحة تاني.'));
  }catch{onNotice?.(t('مقدرناش نغيّر الإتاحة. مفيش حاجة اتغيرت.'))}
  finally{setBusy(false)}
 }
 const name=page.titles.ar||page.titles.en||page.slug;
 function startRename(){setTitleAr(page.titles.ar??'');setTitleEn(page.titles.en??'');setError('');setRenaming(true)}
 async function rename(e:React.FormEvent){
  e.preventDefault();
  if(busy)return;
  const titles:Record<string,string>={};
  if(titleAr.trim())titles.ar=titleAr.trim();
  if(titleEn.trim())titles.en=titleEn.trim();
  if(!Object.keys(titles).length){setError(t('اكتب اسم واحد على الأقل، عربي أو إنجليزي.'));return}
  if(Object.values(titles).some(v=>v.length>120)){setError(t('الاسم أطول من ١٢٠ حرف.'));return}
  setBusy(true);setError('');
  try{
   const detail=await api.renamePage(page.id,titles);
   if(detail.id!==page.id||pageTitlesKey(detail.titles)!==pageTitlesKey(titles))throw Error('Rename response did not match');
   setRenaming(false);onRenamed?.(detail);
   onNotice?.(page.published?t('الاسم اتغير في المسودة. الصفحة المنشورة هتفضل بعنوانها الحالي لحد ما تنشر تاني.'):t('الاسم اتغير.'));
  }catch(err){
   setError(err instanceof SiteApiError&&err.isConflict?t('مقدرناش نغيّر الاسم: الصفحة مؤرشفة أو اتغيرت من مكان تاني.')
    :err instanceof SiteApiError&&err.isForbidden?t('الحساب ده مش من حقه يعدّل الصفحة دي.')
    :t('مقدرناش نغيّر الاسم. حاول تاني.'));
  }finally{setBusy(false)}
 }
 async function discardDraft(){
  if(busy||!page.published)return;
  if(!await confirmAction(t('تتجاهل مسودة «')+name+t('»؟ المسودة هتترجع لمحتوى الصفحة المنشورة، وأي تعديل لسه ما اتنشرش هيضيع. المسودة اللي هتتجاهلها بتتحفظ كنسخة تقدر ترجعها من جوه الصفحة.')))return;
  setBusy(true);
  try{
   const detail=await api.discardDraft(page.id);
   if(detail.id!==page.id)throw Error('Discard response did not match');
   onChanged();onNotice?.(t('المسودة رجعت لمحتوى الصفحة المنشورة. الصفحة العامة زي ما هي.'));
  }catch{onNotice?.(t('مقدرناش نتجاهل المسودة. مفيش حاجة اتغيرت. حاول تاني.'))}
  finally{setBusy(false)}
 }
 async function toggleHome(){
  if(busy)return;
  const making=!page.is_home;
  if(making&&!await confirmAction(t('تخلي «')+name+t('» الصفحة الرئيسية للموقع؟ الصفحة دي هتفتح على عنوان الموقع نفسه، وأي صفحة كانت رئيسية قبل كده هتفضل على عنوانها زي ما هي.')))return;
  if(!making&&!await confirmAction(t('تشيل «')+name+t('» من إنها الصفحة الرئيسية؟ عنوان الموقع مش هيفتح صفحة لحد ما تحدد واحدة تانية.')))return;
  setBusy(true);
  try{
   const detail=making?await api.setHome(page.id):await api.clearHome(page.id);
   if(detail.id!==page.id||Boolean(detail.is_home)!==making)throw Error('Home response did not match');
   onChanged();onNotice?.(making?t('الصفحة دي بقت الصفحة الرئيسية. عنوان الموقع هيفتحها.'):t('الصفحة دي مش الصفحة الرئيسية خلاص.'));
  }catch{onNotice?.(t('مقدرناش نغيّر الصفحة الرئيسية. مفيش حاجة اتغيرت. حاول تاني.'))}
  finally{setBusy(false)}
 }
 async function archive(){
  if(busy)return;
  if(!await confirmAction(t('تأرشف صفحة «')+name+t('»؟ الصفحة هتختفي من الموقع العام، والمسودة والنسخة المنشورة وكل النسخ القديمة بتفضل محفوظة. تقدر ترجّعها في أي وقت.')))return;
  setBusy(true);
  try{
   const summary=await api.archive(page.id);
   if(summary.id!==page.id||summary.status!=='archived')throw Error('Archive response did not match');
   onChanged();onNotice?.(t('الصفحة اتأرشفت. بياناتها محفوظة ومش بتتعرض للزوار.'));
  }catch{onNotice?.(t('مقدرناش نأرشف الصفحة. مفيش حاجة اتغيرت. حاول تاني.'))}
  finally{setBusy(false)}
 }
 async function reopen(){
  if(busy)return;
  setBusy(true);
  try{
   const summary=await api.reopen(page.id);
   if(summary.id!==page.id||summary.status==='archived')throw Error('Reopen response did not match');
   onChanged();onNotice?.(t('الصفحة رجعت زي ما كانت.'));
  }catch{onNotice?.(t('مقدرناش نرجّع الصفحة. حاول تاني.'))}
  finally{setBusy(false)}
 }
 if(renaming)return <form className="page-rename" onSubmit={rename} aria-busy={busy}>
  <label>{t('الاسم بالعربية')}<input dir="rtl" value={titleAr} maxLength={120} onChange={e=>{setTitleAr(e.target.value);setError('')}} autoFocus/></label>
  <label>{t('الاسم بالإنجليزية')}<input dir="ltr" value={titleEn} maxLength={120} onChange={e=>{setTitleEn(e.target.value);setError('')}}/></label>
  {error&&<p role="alert">{error}</p>}
  <div className="page-rename-actions">
   <button type="submit" className="entry-primary" disabled={busy}>{busy?t('بنحفظ…'):t('احفظ الاسم')}</button>
   <button type="button" onClick={()=>setRenaming(false)} disabled={busy}>{t('إلغاء')}</button>
  </div>
 </form>;
 return <div className="page-actions">
  {page.status==='published'&&access!==null&&<span className={`mz-status ${access?'pub':'draft'}`}>{access?t('متاحة للناس'):t('خاصة')}</span>}
  <button type="button" disabled={busy||archived} onClick={startRename}>{t('إعادة تسمية')}</button>
  {page.is_home&&<span className="mz-status pub">{t('الصفحة الرئيسية')}</span>}
  {page.published&&!archived&&<button type="button" disabled={busy} onClick={()=>void toggleHome()}>{page.is_home?t('شيلها من الرئيسية'):t('اجعلها الصفحة الرئيسية')}</button>}
  {page.published&&!archived&&<button type="button" disabled={busy} onClick={()=>void discardDraft()}>{t('تجاهل المسودة')}</button>}
  {!page.published&&!archived&&<span className="hint">{t('لسه ما اتنشرتش، فمفيش نسخة منشورة تتجاهل المسودة ليه.')}</span>}
  {archived?<button type="button" disabled={busy} onClick={()=>void reopen()}>{t('رجّع الصفحة')}</button>
   :<button type="button" disabled={busy} onClick={()=>void archive()}>{t('أرشفة')}</button>}
  {page.status==='published'&&access!==null&&<button type="button" disabled={busy} onClick={()=>void toggleAccess()}>{access?t('وقّف الإتاحة'):t('خلّيها متاحة للناس')}</button>}
 </div>;
}

