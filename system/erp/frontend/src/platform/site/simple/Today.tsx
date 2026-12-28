import {useCallback,useEffect,useMemo,useRef,useState} from 'react';
import {SiteApiError} from '../studio/sitePages';
import {useUILang} from '../studio/uiStrings';
import Shell from './Shell';
import {t,tf} from './simpleStrings';
import {needsWarehouse,orderErrorText,warehouseFix,type StockWarehouseChoice,type WarehouseFix} from './orderWarehouse';
import {deliveryText,ASK_OWNER,ERP_PATH,KIND_LABEL,NEW_BADGE,SECTIONS,SECTION_LABEL,SECTION_OF,afterStep,belowZeroLine,canCancel,countsOf,coverText,linesText,money,newLines,newTotal,nextAction,
 repliesTo,replyLang,sinceText,statusText,statusTone,waLink,waitingLine,waitingLines,whenText,
 type Lang,type SectionName,type ShopName,type Suggestion,type Today as TodayData,type TodayClient,type TodayItem} from './todayModel';
import {messageText} from '../../../components/messageText';
import './today.css';

const WA=<svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor" aria-hidden><path d="M12 2a10 10 0 0 0-8.6 15.1L2 22l5-1.3A10 10 0 1 0 12 2Zm0 18.2a8.2 8.2 0 0 1-4.2-1.1l-.3-.2-3 .8.8-2.9-.2-.3A8.2 8.2 0 1 1 12 20.2Zm4.5-6.1c-.2-.1-1.5-.7-1.7-.8s-.4-.1-.6.1-.7.8-.8 1-.3.2-.5.1a6.7 6.7 0 0 1-3.3-2.9c-.2-.4.2-.4.7-1.3.1-.2 0-.3 0-.4l-.8-1.8c-.2-.5-.4-.4-.6-.4h-.5a1 1 0 0 0-.7.3 3 3 0 0 0-.9 2.2 5.2 5.2 0 0 0 1.1 2.7 11.8 11.8 0 0 0 4.5 4c1.7.7 2.3.8 3.2.6.5-.1 1.5-.6 1.7-1.2s.2-1.1.1-1.2-.2-.2-.4-.3Z"/></svg>;

/** Reload when the owner comes back to the tab: orders usually arrive while they are elsewhere. */
function useOnReturn(run:()=>void,enabled=true){
 useEffect(()=>{
  if(!enabled)return;
  const again=()=>{if(document.visibilityState!=='hidden')run()};
  window.addEventListener('focus',again);document.addEventListener('visibilitychange',again);
  return()=>{window.removeEventListener('focus',again);document.removeEventListener('visibilitychange',again)};
 },[run,enabled]);
}

/** The counts since the last visit, for the ready screen's card and the editor's bar. */
export function useTodayCounts(client:TodayClient,enabled=true){
 const [counts,setCounts]=useState<TodayData|null>(null);
 const load=useCallback(()=>{client.counts().then(setCounts).catch(()=>setCounts(null))},[client]);
 useEffect(()=>{if(enabled)load()},[load,enabled]);
 useOnReturn(load,enabled);
 return {counts,load};
}

/** The ready screen's card: what came in since the owner last looked, one tap from the list. */
export function TodayCard({counts,onOpen}:{counts:TodayData|null;onOpen:()=>void}){
 if(!counts||!SECTIONS.some(s=>counts.sections[s]?.allowed))return null;
 const lines=newLines(counts),waiting=waitingLine(counts),n=newTotal(counts);
 return <section className={'sm-panel td-card'+(n?' has-new':'')} aria-labelledby="td-card-title">
  <div className="td-card-top">
   <span className="td-card-t"><b id="td-card-title">{t('اللي وصلك من موقعك')}</b><small>{sinceText(counts)}</small></span>
   {n>0&&<span className="td-badge" aria-hidden>{n}</span>}
  </div>
  {lines.length?<ul className="td-card-lines">{lines.map(l=><li key={l}>{l}</li>)}</ul>:<p className="sm-hint">{t('مفيش جديد')}</p>}
  {waiting&&<p className="td-card-wait">{waiting}</p>}
  <button type="button" className="mz-btn primary big sm-wide" onClick={onOpen}>{t('افتح الطلبات والرسايل')}</button>
 </section>;
}

/** Pick a ready reply, in the customer's language, then open WhatsApp with it written. */
function ReplySheet({item,shop,arabic,client,onClose}:{item:TodayItem;shop:ShopName;arabic:boolean;client:TodayClient;onClose:()=>void}){
 const [lang,setLang]=useState<Lang>(()=>replyLang(item,arabic));
 const {first,items}=repliesTo(item,shop);
 const [reply,setReply]=useState(first);
 const chosen=items.find(r=>r.id===reply)??items[0];
 const text=chosen?lang==='ar'?chosen.text:chosen.text_en:'';
 const href=waLink(item.wa,text);
 function opened(){if(item.kind==='order'&&chosen)void client.messageOpened(item.id,chosen.id,lang).catch(()=>{});setTimeout(onClose,0)}
 useEffect(()=>{const esc=(e:KeyboardEvent)=>{if(e.key==='Escape')onClose()};document.addEventListener('keydown',esc);return()=>document.removeEventListener('keydown',esc)},[onClose]);
 return <div className="sm-sheet-wrap" role="presentation" onClick={e=>{if(e.target===e.currentTarget)onClose()}}>
  <div className="sm-sheet td-reply" role="dialog" aria-modal="true" aria-labelledby="td-reply-title">
   <div className="sm-sheet-head"><h2 id="td-reply-title">{t('ابعت للعميل على واتساب')}</h2>
    <button type="button" className="sm-link" onClick={onClose}>{t('اقفل')}</button></div>
   <div className="td-reply-lang"><span>{t('لغة الرسالة')}</span>
    <span className="sm-seg" role="group" aria-label={t('لغة الرسالة')}>
     <button type="button" lang="ar" aria-pressed={lang==='ar'} className={lang==='ar'?'on':''} onClick={()=>setLang('ar')}>عربي</button>
     <button type="button" lang="en" aria-pressed={lang==='en'} className={lang==='en'?'on':''} onClick={()=>setLang('en')}>English</button>
    </span>
    {item.lang&&<small>{item.lang==='en'?t('العميل كتب بالإنجليزي'):t('العميل كتب بالعربي')}</small>}
   </div>
   <div className="sm-opts sm-opts-tight" role="radiogroup" aria-label={t('رد جاهز')}>
    {items.map(({id,label})=><button key={id} type="button" role="radio" aria-checked={reply===id} className={'sm-opt'+(reply===id?' on':'')} onClick={()=>setReply(id)}>
     <i className="sm-dot" aria-hidden/><span className="sm-opt-t"><b>{label}</b></span></button>)}
   </div>
   <p className="td-reply-text" dir={lang==='ar'?'rtl':'ltr'} lang={lang} aria-label={t('الرسالة')}>{messageText(text)}</p>
   {item.kind==='order'&&item.messages.consent?.agreed===false&&<small className="sm-hint">{t('مش عايز رسايل على واتساب.')}</small>}
   <small className="sm-hint">{t('تقدر تعدّلها في واتساب قبل ما تبعت.')}</small>
   {href&&<a className="mz-btn td-wa big sm-wide" href={href} target="_blank" rel="noopener" onClick={opened}>{WA}<span>{t('افتح واتساب')}</span></a>}
  </div>
 </div>;
}

/** The order needs a warehouse first: one tap makes the shop's first one, or pick one; then the
    same change goes through. */
function WarehouseStep({fix,busy,onChoose}:{fix:WarehouseFix;busy:boolean;onChoose:(choice:StockWarehouseChoice)=>void}){
 const [picked,setPicked]=useState(fix.kind==='pick'?fix.options[0]?.id??'':'');
 return <div className="td-fix" role="group" aria-label={t('المخزن')}>
  <p>{fix.text}</p>
  {fix.kind==='create'&&<button type="button" className="mz-btn primary sm-wide" disabled={busy} aria-busy={busy} onClick={()=>onChoose({create:true,name:fix.name})}>{busy?t('بنسجّل…'):fix.label}</button>}
  {fix.kind==='pick'&&<div className="td-fix-pick">
   <select aria-label={t('المخزن')} value={picked} onChange={e=>setPicked(e.target.value)}>{fix.options.map(o=><option key={o.id} value={o.id}>{o.name}</option>)}</select>
   <button type="button" className="mz-btn primary" disabled={busy||!picked} aria-busy={busy} onClick={()=>onChoose({warehouse_id:picked})}>{busy?t('بنسجّل…'):t('استخدمه وكمّل')}</button>
  </div>}
 </div>;
}

function Item({item,now,shop,arabic,client,onChange}:{item:TodayItem;now:Date;shop:ShopName;arabic:boolean;client:TodayClient;onChange:(next:TodayItem,note:string)=>void}){
 const lang=useUILang();
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[replying,setReplying]=useState(false);
 const [fix,setFix]=useState<{fix:WarehouseFix;to:string;done:string}|null>(null);
 const [asking,setAsking]=useState(false),[why,setWhy]=useState('');
 const [below,setBelow]=useState('');
 const step=nextAction(item);
 async function move(to:string,done:string,note=''){
  const out=item.kind==='order'?await client.orderStatus(item.id,to,note||undefined):null;
  if(out)setBelow(belowZeroLine(out.below_zero));
  else if(item.kind==='request')await client.requestStatus(item.id,'contacted');
  else if(item.kind==='message')await client.messageRead(item.id);
  setFix(null);setAsking(false);setWhy('');
  onChange(afterStep(item,to,note,out?.messages),done);
 }
 async function run(to:string,done:string,note=''){
  if(busy)return;
  setBusy(true);setError('');
  try{await move(to,done,note.trim())}
  catch(e){
   if(item.kind==='order'&&needsWarehouse(e)){
    try{setFix({fix:warehouseFix(await client.stockWarehouse()),to,done})}
    catch(e2){setError(orderErrorText(e2))}
   }else setError(item.kind==='order'?orderErrorText(e):e instanceof SiteApiError&&e.status===403?t('الحساب ده مش من حقه يغيّر ده. اطلب من صاحب المحل.'):e instanceof SiteApiError&&e.detail&&/[\u0600-\u06FF]/.test(e.detail)&&lang==='ar'?e.detail:t('مقدرناش نغيّر الحالة. جرّب تاني.'));
  }finally{setBusy(false)}
 }
 async function choose(choice:StockWarehouseChoice){
  if(!fix||busy)return;
  setBusy(true);setError('');
  try{await client.setStockWarehouse(choice)}
  catch(e){setError(e instanceof SiteApiError&&e.status!==409?orderErrorText(e):t('مقدرناش نجهّز المخزن. جرّب تاني.'));setBusy(false);return}
  try{await move(fix.to,fix.done)}
  catch(e){setError(orderErrorText(e))}
  finally{setBusy(false)}
 }
 const act=()=>step?run(step.to,step.done):Promise.resolve();
 const title=item.kind==='message'?(item.name||t('رسالة من الموقع')):item.ref;
 const who=item.kind==='message'?'':item.name;
 return <li className={'td-item kind-'+item.kind+(item.new?' is-new':'')} data-kind={item.kind} data-id={item.id}>
  <div className="td-head">
   <span className="td-kind">{t(KIND_LABEL[item.kind])}</span>
   {item.new&&<span className="td-new">{t(NEW_BADGE[item.kind])}</span>}
   <time dateTime={item.at??undefined}>{whenText(item.at,now,lang)}</time>
  </div>
  <div className="td-title">
   {item.kind==='message'?<b dir="auto">{title}</b>:<b><bdi dir="ltr">{title}</bdi></b>}
   {item.kind==='order'&&<span className="td-amount">{money(item.amount,lang)}</span>}
  </div>
  <div className="td-meta">
   <span className={'td-status tone-'+statusTone(item)}>{statusText(item)}</span>
   {item.kind==='order'&&item.payment==='cod'&&<span className="td-pay">{item.paid?t('اتدفع'):t('الدفع عند الاستلام')}</span>}
  </div>
  {(who||item.phone)&&<p className="td-who">{who&&<span dir="auto">{who}</span>}{who&&item.phone?' · ':''}{item.phone&&<bdi dir="ltr">{item.phone}</bdi>}</p>}
  {item.kind==='order'&&<p className="td-what" dir="auto">{linesText(item.lines)}{deliveryText(item,lang)?<><br/><small className="td-zone" dir={lang==='ar'?'rtl':'ltr'}>{deliveryText(item,lang)}</small></>:null}{item.address?<><br/><small>{item.address}</small></>:null}</p>}
  {item.kind==='order'&&item.note&&<p className="td-note-line" dir="auto">{tf('ملاحظة العميل: {note}',{note:item.note})}</p>}
  {item.kind==='order'&&item.stage_note&&<p className="td-note-line is-team" dir="auto">{tf(item.status==='cancelled'?'سبب الإلغاء: {note}':'ملاحظة الفريق: {note}',{note:item.stage_note})}</p>}
  {item.kind==='request'&&<p className="td-what" dir="auto">{item.service&&<b>{item.service}</b>}{item.service&&item.note?<br/>:null}{item.note}</p>}
  {item.kind==='message'&&<p className="td-what td-msg" dir="auto">{item.message}{item.email&&<><br/><small><bdi dir="ltr">{item.email}</bdi></small></>}</p>}
  {item.kind==='tracking'&&<p className="td-what" dir="auto"><b>{item.device}</b><br/><small>{item.times>1?tf('العميل فتح صفحة المتابعة {n} مرات',{n:item.times}):t('العميل فتح صفحة المتابعة')}</small></p>}
  <div className="td-acts">
   {step&&<button type="button" className="mz-btn primary td-step" disabled={busy} aria-busy={busy} onClick={()=>void act()}>{busy?t('بنسجّل…'):step.label}</button>}
   {item.wa?<button type="button" className="mz-btn td-wa" aria-haspopup="dialog" onClick={()=>setReplying(true)}>{WA}<span>{t('كلّم العميل على واتساب')}</span></button>
    :<span className="td-nowa">{item.phone?t('الرقم مش كامل عشان واتساب'):t('العميل ما سابش رقم')}</span>}
   <a className="sm-textbtn td-erp" href={ERP_PATH[item.kind]} target="_blank" rel="noopener">{t('افتح في ميزان')}</a>
   {canCancel(item)&&!asking&&<button type="button" className="sm-textbtn td-cancel" disabled={busy} onClick={()=>{setAsking(true);setError('')}}>{t('الغِ الطلب')}</button>}
  </div>
  {asking&&<div className="td-fix" role="group" aria-label={t('الغِ الطلب')}>
   <p>{t('تلغي الطلب ده؟ لو البضاعة كانت طلعت من المخزن هترجع له.')}</p>
   <label className="td-why">{t('سبب الإلغاء (اختياري)')}<input type="text" maxLength={1000} value={why} disabled={busy} onChange={e=>setWhy(e.target.value)}/></label>
   <div className="sm-row-btns">
    <button type="button" className="mz-btn danger" disabled={busy} aria-busy={busy} onClick={()=>void run('cancelled','اتلغى الطلب',why)}>{busy?t('بنسجّل…'):t('أيوه، الغيه')}</button>
    <button type="button" className="mz-btn ghost" disabled={busy} onClick={()=>{setAsking(false);setWhy('')}}>{t('لأ')}</button>
   </div>
  </div>}
  {fix&&<WarehouseStep fix={fix.fix} busy={busy} onChoose={c=>void choose(c)}/>}
  {below&&<p className="sm-err td-below" role="status" dir="auto">{below}</p>}
  {error&&<p className="sm-err" role="alert">{error}</p>}
  {replying&&<ReplySheet item={item} shop={shop} arabic={arabic} client={client} onClose={()=>setReplying(false)}/>}
 </li>;
}

/** «فورم التواصل مفيهوش خانة موبايل: ضيفها؟»: one tap turns it on in the draft; «انشر» puts it out. */
function PhoneSuggestion({found,client,onPublish,onDone}:{found:Suggestion;client:TodayClient;onPublish?:()=>void;onDone:()=>void}){
 const [busy,setBusy]=useState(false),[error,setError]=useState('');
 if(found.draft)return <div className="sm-panel td-suggest is-done" role="status">
  <b>{t('خانة الموبايل اتضافت لفورم التواصل في المسودة')}</b>
  <p className="sm-hint">{t('بتظهر للعملاء لما تنشر، وبعدها رسايلهم بتيجي برقم تكلمهم عليه واتساب.')}</p>
  {onPublish&&<button type="button" className="mz-btn primary" onClick={onPublish}>{t('انشر')}</button>}
 </div>;
 async function add(){
  setBusy(true);setError('');
  try{await client.contactPhone();onDone()}
  catch(e){setError(e instanceof SiteApiError&&e.status===403?t('الحساب ده مش من حقه يغيّر ده. اطلب من صاحب المحل.'):t('مقدرناش نضيف الخانة. جرّب تاني.'))}
  finally{setBusy(false)}
 }
 return <div className="sm-panel td-suggest">
  <b>{t('فورم التواصل مفيهوش خانة موبايل: ضيفها؟')}</b>
  <p className="sm-hint">{t('العملاء اللي بيبعتوا رسالة مش بيسيبوا رقم، فمتقدرش ترد عليهم على واتساب. الخانة اختيارية للعميل.')}</p>
  <button type="button" className="mz-btn primary" disabled={busy} aria-busy={busy} onClick={()=>void add()}>{busy?t('بنسجّل…'):t('ضيف خانة الموبايل')}</button>
  {error&&<p className="sm-err" role="alert">{error}</p>}
 </div>;
}

/** «اللي وصلك من موقعك»: what the published site brought in over the last days, and what still
    waits on the owner, newest first, with the step to take on each and the customer one tap away
    on WhatsApp. Opening it marks the visit. */
export default function Today({client,shop,arabic,onBack,backLabel,onPublish}:{client:TodayClient;shop:ShopName;arabic:boolean;onBack:()=>void;backLabel?:string;onPublish?:()=>void}){
 const [data,setData]=useState<TodayData|null>(null),[failed,setFailed]=useState<number|null>(null);
 const [filter,setFilter]=useState<SectionName|'all'>('all');
 const [note,setNote]=useState('');
 const [now,setNow]=useState(()=>new Date());
 const seen=useRef(false);
 const load=useCallback(()=>{
  client.today().then(d=>{
   setData(d);setFailed(null);setNow(new Date());
   // The visit counts once the owner has the list in front of them.
   if(!seen.current){seen.current=true;client.seen(d.now).catch(()=>{seen.current=false})}
  }).catch(e=>setFailed(e instanceof SiteApiError?e.status:0));
 },[client]);
 useEffect(()=>{load()},[load]);
 useOnReturn(load);

 const items=useMemo(()=>(data?.items??[]).filter(i=>filter==='all'||SECTION_OF[i.kind]===filter),[data,filter]);
 // The counts as the list stands: they drop as items are dealt with, with no reload.
 const counts=useMemo(()=>data?countsOf(data):null,[data]);
 const shown=SECTIONS.filter(s=>data?.sections[s]?.allowed);
 const hidden=SECTIONS.filter(s=>data&&!data.sections[s]?.allowed&&(s!=='requests'||data.sections[s]?.module!==false));
 const fresh=counts?newLines(counts):[],waiting=counts?waitingLines(counts):[];
 const phone=data?.suggestions?.find(s=>s.id==='contact_phone');
 const change=(next:TodayItem,msg:string)=>{setData(d=>d&&{...d,items:(d.items??[]).map(i=>i.kind===next.kind&&i.id===next.id?next:i)});setNote(msg)};
 const waitingIn=(s:SectionName)=>counts?.sections[s]?.waiting??0;

 return <Shell title={t('اللي وصلك من موقعك')} sub={data?coverText(data):undefined} progress={null}>
  <div className="td">
   <h1>{t('اللي وصلك من موقعك')}</h1>
   {!data&&failed===null&&<p className="sm-hint" role="status">{t('بنجيب اللي وصلك…')}</p>}
   {!data&&failed!==null&&<div className="sm-err-box" role="alert"><p>{failed===403?t('الحساب ده مش من حقه يشوف طلبات الموقع ورسايله. اطلب من صاحب المحل.'):t('مقدرناش نجيب اللي وصلك. جرّب تاني.')}</p>
    <button type="button" className="mz-btn ghost" onClick={load}>{t('جرّب تاني')}</button></div>}
   {data&&counts&&<>
    <div className="td-sum" aria-live="polite">
     <p>{fresh.length?fresh.join(' · '):t('مفيش جديد')}<small> · {sinceText(data)}</small></p>
     {waiting.length>0&&<p className="td-sum-wait">{waiting.join(' · ')}</p>}
    </div>
    {phone&&data.sections.messages?.allowed&&<PhoneSuggestion found={phone} client={client} onPublish={onPublish}
     onDone={()=>{setData(d=>d&&{...d,suggestions:(d.suggestions??[]).map(s=>s.id==='contact_phone'?{...s,draft:true}:s)})}}/>}
    {shown.length>1&&<div className="sm-chips td-chips" role="group" aria-label={t('اعرض')}>
     <button type="button" aria-pressed={filter==='all'} className={filter==='all'?'on':''} onClick={()=>setFilter('all')}>{t('الكل')}{SECTIONS.some(waitingIn)&&<b>{SECTIONS.reduce((n,s)=>n+waitingIn(s),0)}</b>}</button>
     {shown.map(s=>{const n=waitingIn(s);return <button key={s} type="button" aria-pressed={filter===s} className={filter===s?'on':''} onClick={()=>setFilter(s)}>{t(SECTION_LABEL[s])}{n>0&&<b>{n}</b>}</button>})}
    </div>}
    {note&&<p className="sm-note td-note" role="status">{t(note)}</p>}
    {items.length?<ul className="td-list" aria-label={t('اللي وصلك من الموقع')}>
     {items.map(i=><Item key={i.kind+i.id} item={i} now={now} shop={shop} arabic={arabic} client={client} onChange={change}/>)}
    </ul>:<div className="td-empty">
     <b>{filter==='all'?t('لسه مفيش حاجة وصلت'):t('مفيش حاجة هنا دلوقتي')}</b>
     <p className="sm-hint">{t('أول ما حد يطلب أو يبعت رسالة أو يطلب خدمة من موقعك، هتلاقيه هنا على طول. ابعت لينك موقعك لعملائك على واتساب.')}</p>
    </div>}
    <p className="sm-hint">{tf('بنعرض آخر {n} أيام، وأي حاجة لسه مستنياك مهما كان تاريخها.',{n:data.window_days})}</p>
    {hidden.map(s=><p key={s} className="sm-hint td-ask">{t(ASK_OWNER[s])}</p>)}
   </>}
   <div className="sm-row-btns td-foot">
    <button type="button" className="mz-btn ghost" onClick={load}>{t('حدّث')}</button>
    <button type="button" className="sm-textbtn" onClick={onBack}>{backLabel??t('ارجع لموقعك')}</button>
   </div>
  </div>
 </Shell>;
}
