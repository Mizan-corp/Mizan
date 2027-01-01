import {useCallback,useEffect,useRef,useState} from 'react';
import Shell from './Shell';
import {t,tf} from './simpleStrings';
import {markShared} from './tourModel';
import {PublishError,buttonText,canPublish,fixHref,headline,inOrder,itemView,shareLinks,statusLine,type CheckItem,type Fix,type PublishClient,type PublishResult,type PublishState} from './publishModel';
import {getUILang} from '../studio/uiStrings';
import './publish.css';

const OK=<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d="M20 6 9 17l-5-5"/></svg>;
const WARN=<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" aria-hidden><path d="M12 7v6"/><path d="M12 17h.01"/></svg>;
const SEARCH=<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" aria-hidden><circle cx="11" cy="11" r="6"/><path d="m20 20-4.2-4.2"/></svg>;

/** The publish state for the Simple Studio's status line and its «انشر» button. It reloads when
    the owner comes back to the tab, because a fix usually happens in another tab (stock, Help Desk). */
export function usePublishState(client:PublishClient,enabled=true){
 const [state,setState]=useState<PublishState|null>(null);
 const [error,setError]=useState<PublishError|null>(null);
 const load=useCallback(()=>client.state().then(s=>{setState(s);setError(null);return s}).catch(e=>{setError(e instanceof PublishError?e:new PublishError(0,'',null));return null}),[client]);
 useEffect(()=>{
  if(!enabled)return;
  void load();
  const again=()=>{if(document.visibilityState!=='hidden')void load()};
  window.addEventListener('focus',again);document.addEventListener('visibilitychange',again);
  return()=>{window.removeEventListener('focus',again);document.removeEventListener('visibilitychange',again)};
 },[load,enabled]);
 return {state,error,load,setState};
}

function studioPath(){return typeof location==='undefined'?'':location.pathname}

export type SimpleFix=Extract<Fix,{kind:'simple'}>;
type ActionFix=Extract<Fix,{kind:'action'}>;

function Item({item,onFix,onAction,busy}:{item:CheckItem;onFix:(fix:SimpleFix)=>void;onAction:(fix:ActionFix)=>void;busy:boolean}){
 const v=itemView(item);
 const link=fixHref(item,studioPath());
 const cls='mz-btn '+(item.ok?'ghost':'soft');
 // «يظهر في جوجل» is a choice, so its row holds the switch itself.
 const google=item.fix?.kind==='action'&&item.fix.action==='google';
 const action=google
  ?<span className="sm-tgl"><input type="checkbox" role="switch" aria-label={v.title} checked={!!item.on} disabled={busy} aria-busy={busy}
    onChange={()=>{if(item.fix?.kind==='action')onAction(item.fix)}}/><span/></span>
  :link
  ?<a className={cls} href={link.href} {...(link.newTab?{target:'_blank',rel:'noopener'}:{})}>{v.action}</a>
  :item.fix?.kind==='simple'?<button type="button" className={cls} onClick={()=>{if(item.fix?.kind==='simple')onFix(item.fix)}}>{v.action}</button>
  :item.fix?.kind==='action'?<button type="button" className={cls} disabled={busy} aria-busy={busy} onClick={()=>{if(item.fix?.kind==='action')onAction(item.fix)}}>{v.action}</button>:null;
 // Pages offered the title band (ADR-020 D9): each on its own row, with the title the band prints.
 const bands=item.id==='title_bands'&&(item.pages?.length??0)>1?item.pages!:null;
 const say=(l:Partial<Record<'ar'|'en',string>>)=>{const ui=getUILang()==='en'?'en':'ar';return l[ui]||l[ui==='ar'?'en':'ar']||''};
 return <li className={'sm-ck tone-'+v.tone} data-item={item.id}>
  <i aria-hidden>{google?SEARCH:item.ok?OK:WARN}</i>
  <span><b>{v.title}{v.value?<> <bdi dir="ltr">{v.value}</bdi></>:null}</b>{v.detail&&<small>{v.detail}</small>}
   {bands&&<ul className="sm-ck-pages">{bands.map(p=><li key={p.id}>
    <span><b dir="auto">«{say(p.heading)}»</b><small>{tf('صفحة «{page}»',{page:say(p.titles)})}</small></span>
    <button type="button" className="mz-btn soft" disabled={busy} aria-busy={busy} aria-label={`${t('حطّ شريط العنوان')}: ${say(p.titles)}`}
            onClick={()=>onAction({kind:'action',action:'title_bands',page_id:p.id})}>{t('حطّ شريط العنوان')}</button>
   </li>)}</ul>}
   {item.may_hide&&<button type="button" className="sm-textbtn sm-ck-no" disabled={busy} onClick={()=>onAction({kind:'action',action:'services_off'})}>{t('مش عايز أعرضها')}</button>}
   {item.off&&(item.in_menu||item.taken_out)&&<button type="button" className="sm-textbtn sm-ck-no" disabled={busy} onClick={()=>onAction({kind:'action',action:'services_menu',shown:!item.in_menu})}>{t(item.in_menu?'شيلها من القائمة':'رجّعها للقائمة')}</button>}
  </span>
  {action}
 </li>;
}

export function Done({result,name,onBack,onToday}:{result:PublishResult|PublishState;name:string;onBack:()=>void;onToday?:()=>void}){
 const [copied,setCopied]=useState(false);
 const url=result.public_url;
 const share=url?shareLinks(url,name):null;
 const kept=('pages' in result?result.pages:[]).filter(p=>p.steps.includes('kept_private'));
 return <>
  <div className="sm-done" role="status">
   <h1>{t('موقعك اتنشر')}</h1>
   <p>{t('أي حد معاه اللينك يقدر يطلب. الطلبات بتوصلك في ميزان › الموقع › الطلبات، وطلبات الخدمة في الدعم الفني.')}</p>
   {url?<div className="sm-url" aria-label={t('عنوان موقعك')}><bdi dir="ltr">{url}</bdi><button type="button" className="mz-btn ghost" onClick={()=>{markShared();void navigator.clipboard?.writeText(url).then(()=>setCopied(true),()=>setCopied(false));setCopied(true)}}>{t('انسخ')}</button></div>
    :<p className="sm-hint">{t('النشر للناس مش متاح على السيرفر ده، فالصفحات اتنشرت بس مش مفتوحة لحد')}</p>}
   {copied&&<small className="sm-copied" role="status">{t('اتنسخ اللينك')}</small>}
  </div>
  {share&&<>
   <a className="mz-btn primary big sm-wide" href={share.whatsapp} target="_blank" rel="noopener" onClick={markShared}>{t('ابعته لعملائك على واتساب')}</a>
   <a className="mz-btn ghost big sm-wide" href={share.facebook} target="_blank" rel="noopener" onClick={markShared}>{t('انشره على فيسبوك')}</a>
   <a className="mz-btn ghost big sm-wide" href={url!} target="_blank" rel="noopener">{t('افتحه زي العميل')}</a>
  </>}
  {onToday&&<button type="button" className="mz-btn ghost big sm-wide" onClick={onToday}>{t('شوف الطلبات والرسايل')}</button>}
  {kept.length>0&&<p className="sm-hint">{t('الصفحة دي فضلت مقفولة للناس زي ما انت عاملها')}: {kept.map(p=><bdi key={p.id} dir="ltr">/{p.slug} </bdi>)}</p>}
  <section className="sm-panel sm-after"><b>{t('بعد كده')}</b><p className="sm-hint">{t('السعر والصورة والمنتج الجديد بيظهروا في الموقع على طول من المخزن. أي تعديل في الصفحات أو القائمة بيتحفظ مسودة، ويظهر للعملاء لما تدوس «انشر» تاني.')}</p></section>
  <button type="button" className="sm-textbtn sm-center" onClick={onBack}>{t('ارجع لموقعك')}</button>
 </>;
}

/** The ready screen's box once everything is out: the status line and the address. */
export function LiveBox({state}:{state:PublishState}){
 return <div className="sm-ready" role="status"><b>{t('موقعك منشور')}</b><span>{statusLine(state)}</span>
  {state.public_url&&<a className="sm-live-url" href={state.public_url} target="_blank" rel="noopener"><bdi dir="ltr">{state.public_url}</bdi></a>}</div>;
}

/** «انشر»: the plain checklist first (orange never blocks; red does), then one button that
    publishes every page with changes and approves the data it shows, all or nothing. */
export default function Publish({client,name,onBack,onFix,onPublished,onToday,initial}:{client:PublishClient;name:string;onBack:()=>void;onFix:(fix:SimpleFix)=>void;onPublished:(r:PublishResult)=>void;onToday?:()=>void;initial?:PublishState|null}){
 const {state,error,load,setState}=usePublishState(client);
 const [busy,setBusy]=useState(false);
 const [failure,setFailure]=useState<PublishError|null>(null),[note,setNote]=useState('');
 const [done,setDone]=useState<PublishResult|null>(null);
 const alertRef=useRef<HTMLDivElement|null>(null);
 const s=state??initial??null;
 useEffect(()=>{if(failure)alertRef.current?.scrollIntoView?.({block:'center'})},[failure]);

 async function publish(){
  if(!s||busy)return;
  setBusy(true);setFailure(null);setNote('');
  try{
   const r=await client.publish(s);
   setState(r);setDone(r);onPublished(r);
   try{scrollTo({top:0})}catch{/* jsdom */}
  }catch(e){
   const err=e instanceof PublishError?e:new PublishError(0,'',null);
   if(err.status===409&&!err.page&&(await load())){setNote(t('الموقع اتغيّر من مكان تاني. راجعنا القايمة تاني، انشر لما تكون جاهز.'))}
   else setFailure(err);
  }finally{setBusy(false)}
 }

 async function act(fix:ActionFix){
  if(!s||busy)return;
  setBusy(true);setFailure(null);setNote('');
  try{
   if(fix.action==='contact_phone'){
    setState(await client.contactPhone(s.state_token));
    setNote(t('ضفنا خانة الموبايل لفورم التواصل في المسودة. بتظهر للعملاء لما تنشر.'));
   }else if(fix.action==='services'){
    const line=s.checklist.find(i=>i.id==='services');
    setState(await client.showServices(s.state_token,line?.agree));
    // A site that already shows some reads its list for every visitor: nothing is left to publish.
    setNote(t(line?.left&&s.published?'كل خدماتك بقت على الموقع.':'خدماتك هتظهر للناس لما تنشر.'));
   }else if(fix.action==='services_off'){
    await client.hideServices(s.state_token);
    setState(await client.state());
   }else if(fix.action==='services_menu'){
    await client.servicesInMenu(s.state_token,fix.shown);
    setState(await client.state());
    if(s.published)setNote(t('القائمة اتعدّلت. التعديل بيظهر للناس لما تنشر.'));
   }else if(fix.action==='google'){
    setState(await client.google(s.state_token,!s.checklist.find(i=>i.id==='google')?.on));
   }else if(fix.action==='title_bands'){
    setState(await client.titleBands(s.state_token,fix.page_id));
    setNote(fix.page_id?t('حطّينا شريط العنوان في الصفحة دي في المسودة. بيظهر للناس لما تنشر.')
     :t('حطّينا شريط العنوان مكان كروت العناوين في المسودات. بيظهر للناس لما تنشر، وتقدر ترجّع أي صفحة من المسودات المحفوظة في الوضع المتقدّم.'));
   }else{
    setState(await client.homeTitle(s.state_token,fix.node_id));
    setNote(t('شلنا العنوان المكرر من مسودة الصفحة الرئيسية. بيتشال من الموقع لما تنشر، وتقدر ترجّعه من المسودات المحفوظة في الوضع المتقدّم.'));
   }
  }catch(e){
   const err=e instanceof PublishError?e:new PublishError(0,'',null);
   if(err.status===409&&(await load()))setNote(t('الموقع اتغيّر من مكان تاني. راجعنا القايمة تاني.'));
   else setFailure(err);
  }finally{setBusy(false)}
 }

 if(done)return <Shell title={t('موقعك منشور')} sub={statusLine(done)} progress={null}>
  <div className="sm-publish"><Done result={done} name={name} onBack={onBack} onToday={onToday}/></div>
 </Shell>;

 const blocking=!!s&&s.blocking.length>0;
 return <Shell title={t('قبل ما تنشر')} sub={statusLine(s)} progress={null}>
  <div className="sm-publish">
  {!s&&!error&&<p className="sm-hint" role="status">{t('بنراجع موقعك…')}</p>}
  {!s&&error&&<div className="sm-alert" role="alert"><p>{error.status===403?t('الحساب ده مش من حقه ينشر الموقع. اطلب من صاحب المحل.'):t('مقدرناش نراجع موقعك. جرّب تاني.')}</p>
   <button type="button" className="mz-btn ghost" onClick={()=>void load()}>{t('جرّب تاني')}</button></div>}
  {s&&<>
   <h1>{headline(s)}</h1>
   <ul className="sm-panel sm-checks">{inOrder(s.checklist).map(i=><Item key={i.id} item={i} onFix={onFix} onAction={fix=>void act(fix)} busy={busy}/>)}</ul>
   {blocking?<p className="sm-hint">{t('الحاجة اللي عليها علامة حمرا لازم تتصلّح الأول، وبعدين تنشر.')}</p>
    :s.checklist.some(i=>!i.ok&&i.level==='can_wait')&&<p className="sm-hint">{t('الحاجات اللي عليها علامة برتقاني مش بتمنع النشر. تقدر تنشر دلوقتي وتكمّلها وقت ما تحب.')}</p>}
   {s.checklist.some(i=>!i.ok&&i.fix?.kind==='erp')&&<p className="sm-hint">{t('بيفتح في تاب جديدة. ارجع هنا بعد ما تخلّص والقايمة هتتحدّث.')}</p>}
   {note&&<p className="sm-note" role="status">{note}</p>}
   {failure&&<div className="sm-alert" role="alert" ref={alertRef}>
    <p>{failure.status===403?t('الحساب ده مش من حقه ينشر الموقع. اطلب من صاحب المحل.'):failure.detail||t('مقدرناش ننشر الموقع، فما نشرناش أي صفحة والموقع زي ما هو. جرّب تاني.')}</p>
    {failure.page&&<a className="mz-btn ghost" href={`${studioPath()}?page=${encodeURIComponent(failure.page.id)}`}>{t('صلّح الصفحة')}</a>}
   </div>}
   <div className="sm-pubbar">
    <button type="button" className="mz-btn primary big sm-wide" onClick={()=>void publish()} disabled={busy||!canPublish(s)} aria-busy={busy}>
     {busy?<span className="sm-busy"><i aria-hidden/>{t('بننشر…')}</span>:buttonText(s)}
    </button>
   </div>
   <p className="sm-hint sm-pubnote">{t('لما تنشر، أي حد معاه اللينك يقدر يفتح موقعك ويشوف صفحاته، والمنتجات والخدمات اللي شغّلت لها «يظهر في الموقع»، من غير تسجيل دخول. كل نشر بيتحفظ كنسخة، وتقدر ترجع لأي نسخة قبلها.')}</p>
  </>}
  <button type="button" className="sm-textbtn sm-center" onClick={onBack} disabled={busy}>{t('ارجع لموقعك')}</button>
  </div>
 </Shell>;
}
