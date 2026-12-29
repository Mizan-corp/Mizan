// «التوصيل» on the Simple Studio's ready screen (ADR-020 P2-D4): where the shop delivers, what each
// area costs, and collecting at the shop. The checkout shows exactly these choices and charges the
// fee on the server; a site with none tells the customer that delivery is agreed with the shop.
import {useEffect,useState} from 'react';
import {SiteApiError} from '../studio/sitePages';
import {t,tf} from './simpleStrings';
import {EMPTY_ZONE,WEEK,WEEKDAY_NAMES,daysText,feeText,summaryText,zoneDraft,zoneProblem,type DeliveryClient,type DeliveryView,type Weekday,type ZoneDraft} from './deliveryModel';

function errorText(e:unknown):string{
 return e instanceof SiteApiError&&e.detail?e.detail:t('ما اتحفظتش. جرّب تاني.');
}

export function DeliverySheet({client,view,onChange,onClose}:{client:DeliveryClient;view:DeliveryView;onChange:(v:DeliveryView)=>void;onClose:()=>void}){
 const [editing,setEditing]=useState<{id:string|null;draft:ZoneDraft}|null>(view.zones.length?null:{id:null,draft:EMPTY_ZONE});
 const [pickup,setPickup]=useState(view.pickup);
 const [closed,setClosed]=useState<Weekday[]>(view.closed_days??[]);
 const [busy,setBusy]=useState(false),[error,setError]=useState('');
 const problem=editing?zoneProblem(editing.draft):null;
 async function run(task:()=>Promise<DeliveryView>){
  setBusy(true);setError('');
  try{const v=await task();onChange(v);return true}catch(e){setError(errorText(e));return false}finally{setBusy(false)}
 }
 async function saveZone(){
  if(!editing||problem)return;
  const ok=await run(()=>editing.id?client.updateZone(editing.id,editing.draft):client.addZone(editing.draft));
  if(ok)setEditing(null);
 }
 function move(i:number,by:-1|1){
  const ids=view.zones.map(z=>z.id);const j=i+by;
  if(j<0||j>=ids.length)return;
  [ids[i],ids[j]]=[ids[j],ids[i]];
  void run(()=>client.orderZones(ids));
 }
 const pickupDirty=pickup.enabled!==view.pickup.enabled||(pickup.address??'')!==(view.pickup.address??'')||(pickup.address_en??'')!==(view.pickup.address_en??'')
  ||(pickup.show_ready!==false)!==(view.pickup.show_ready!==false);
 const closedDirty=WEEK.some(d=>closed.includes(d)!==(view.closed_days??[]).includes(d));
 return <div className="sm-sheet-wrap" role="presentation" onClick={e=>{if(e.target===e.currentTarget)onClose()}}>
  <div className="sm-sheet sm-delivery" role="dialog" aria-modal="true" aria-labelledby="sm-delivery-title">
   <div className="sm-sheet-head"><h2 id="sm-delivery-title">{t('التوصيل')}</h2><button type="button" className="mz-btn ghost" onClick={onClose}>{t('خلاص')}</button></div>
   <p className="sm-hint">{t('العميل بيختار منطقته وهو بيطلب، ومصاريفها بتتضاف على الطلب. بنحسبها احنا، مش العميل.')}</p>
   <ul className="sm-zones" aria-label={t('مناطق التوصيل')}>
    {view.zones.map((z,i)=><li key={z.id} className={z.active?'':'off'}>
     <span className="sm-zone-name"><b dir="auto">{z.name}</b><small>{feeText(z)}{daysText(z.days_min,z.days_max)?' · '+daysText(z.days_min,z.days_max):''}{z.active?'':' · '+t('مقفولة')}</small></span>
     <span className="sm-zone-acts">
      <button type="button" className="sm-textbtn" aria-label={tf('«{zone}» لفوق',{zone:z.name})} disabled={busy||i===0} onClick={()=>move(i,-1)}>↑</button>
      <button type="button" className="sm-textbtn" aria-label={tf('«{zone}» لتحت',{zone:z.name})} disabled={busy||i===view.zones.length-1} onClick={()=>move(i,1)}>↓</button>
      <button type="button" className="sm-textbtn" onClick={()=>setEditing({id:z.id,draft:zoneDraft(z)})}>{t('عدّل')}</button>
      <button type="button" className="sm-textbtn sm-danger" disabled={busy} onClick={()=>void run(()=>client.deleteZone(z.id))}>{t('امسح')}</button>
     </span>
    </li>)}
   </ul>
   {editing?<form className="sm-zone-form" onSubmit={e=>{e.preventDefault();void saveZone()}}>
    <label className="sm-field"><span>{t('اسم المنطقة')}</span>
     <input className="sm-inp" dir="rtl" lang="ar" maxLength={128} placeholder={t('مثلًا: السويس')} value={editing.draft.name} onChange={e=>setEditing({...editing,draft:{...editing.draft,name:e.target.value}})}/></label>
    <label className="sm-field"><span>{t('الاسم بالإنجليزي (اختياري)')}</span>
     <input className="sm-inp" dir="ltr" lang="en" maxLength={128} value={editing.draft.name_en} onChange={e=>setEditing({...editing,draft:{...editing.draft,name_en:e.target.value}})}/></label>
    <div className="sm-row-2">
     <label className="sm-field"><span>{t('مصاريف التوصيل (ج.م)')}</span>
      <input className="sm-inp" dir="ltr" inputMode="decimal" placeholder="50" value={editing.draft.fee} onChange={e=>setEditing({...editing,draft:{...editing.draft,fee:e.target.value}})}/></label>
     <label className="sm-field"><span>{t('مجاني من (اختياري)')}</span>
      <input className="sm-inp" dir="ltr" inputMode="decimal" placeholder="1000" value={editing.draft.free_above} onChange={e=>setEditing({...editing,draft:{...editing.draft,free_above:e.target.value}})}/></label>
    </div>
    <div className="sm-row-2">
     <label className="sm-field"><span>{t('بيوصل في (أقل عدد أيام)')}</span>
      <input className="sm-inp" dir="ltr" inputMode="numeric" placeholder="1" value={editing.draft.days_min??''} onChange={e=>setEditing({...editing,draft:{...editing.draft,days_min:e.target.value}})}/></label>
     <label className="sm-field"><span>{t('لحد (أكتر عدد أيام)')}</span>
      <input className="sm-inp" dir="ltr" inputMode="numeric" placeholder="2" value={editing.draft.days_max??''} onChange={e=>setEditing({...editing,draft:{...editing.draft,days_max:e.target.value}})}/></label>
    </div>
    <p className="sm-hint">{t('اختياري: لو كتبته بيظهر للعميل «يصلك خلال 1–2 أيام». 0 يعني في نفس اليوم.')}</p>
    <label className="sm-shop-show"><span className="sm-tgl"><input type="checkbox" role="switch" checked={editing.draft.active} onChange={e=>setEditing({...editing,draft:{...editing.draft,active:e.target.checked}})}/><span/></span>
     <span><b>{t('شغّالة')}</b><small>{editing.draft.active?t('بتظهر للعميل وهو بيطلب.'):t('مقفولة: مش بتظهر للعميل.')}</small></span></label>
    {problem&&(editing.draft.name?<p className="sm-err" role="alert">{problem}</p>:<p className="sm-hint">{problem}</p>)}
    <div className="sm-row-btns">
     <button type="submit" className="mz-btn primary" disabled={busy||!!problem}>{busy?t('بنحفظ…'):t('احفظ المنطقة')}</button>
     {view.zones.length>0&&<button type="button" className="mz-btn ghost" onClick={()=>setEditing(null)}>{t('إلغاء')}</button>}
    </div>
   </form>:<button type="button" className="mz-btn soft" onClick={()=>setEditing({id:null,draft:EMPTY_ZONE})}>{t('ضيف منطقة')}</button>}
   <fieldset className="sm-pickup">
    <legend>{t('الاستلام من المحل')}</legend>
    <label className="sm-shop-show"><span className="sm-tgl"><input type="checkbox" role="switch" checked={pickup.enabled} onChange={e=>setPickup({...pickup,enabled:e.target.checked})}/><span/></span>
     <span><b>{t('العميل يقدر يستلم من المحل')}</b><small>{t('من غير مصاريف توصيل.')}</small></span></label>
    {pickup.enabled&&<label className="sm-field"><span>{t('عنوان المحل')}</span>
     <input className="sm-inp" dir="auto" maxLength={300} value={pickup.address??''} onChange={e=>setPickup({...pickup,address:e.target.value})}/></label>}
    {pickup.enabled&&<label className="sm-field"><span>{t('العنوان بالإنجليزي (اختياري)')}</span>
     <input className="sm-inp" dir="ltr" lang="en" maxLength={300} value={pickup.address_en??''} onChange={e=>setPickup({...pickup,address_en:e.target.value})}/></label>}
    {pickup.enabled&&<label className="sm-shop-show"><span className="sm-tgl"><input type="checkbox" role="switch" checked={pickup.show_ready!==false} onChange={e=>setPickup({...pickup,show_ready:e.target.checked})}/><span/></span>
     <span><b>{t('اعرض مدة التجهيز للاستلام')}</b><small>{pickup.show_ready!==false?t('العميل بيشوف «جاهز للاستلام خلال 1–3 أيام» للمنتجات المتاحة بالطلب.'):t('العميل بيشوف «هنبلغك لما طلبك يجهز» من غير مدة.')}</small></span></label>}
    {pickupDirty&&<button type="button" className="mz-btn primary" disabled={busy||(pickup.enabled&&!(pickup.address??'').trim())} onClick={()=>void run(()=>client.putPickup(pickup))}>{t('احفظ الاستلام')}</button>}
   </fieldset>
   <fieldset className="sm-pickup sm-closed-days">
    <legend>{t('أيام من غير توصيل')}</legend>
    <p className="sm-hint">{t('مواعيد التوصيل اللي بتظهر للعميل بتعدّي الأيام دي.')}</p>
    <div className="sm-chips">{WEEK.map(d=>{const on=closed.includes(d);
     return <button key={d} type="button" className={on?'on':''} aria-pressed={on} disabled={busy||(!on&&closed.length>=6)}
      onClick={()=>setClosed(on?closed.filter(x=>x!==d):[...closed,d])}>{t(WEEKDAY_NAMES[d])}</button>})}</div>
    {closedDirty&&<button type="button" className="mz-btn primary" disabled={busy} onClick={()=>void run(()=>client.putClosedDays(WEEK.filter(d=>closed.includes(d))))}>{t('احفظ الأيام')}</button>}
   </fieldset>
   {error&&<p className="sm-err" role="alert">{error}</p>}
  </div>
 </div>;
}

/** The ready screen's «التوصيل» card: what the checkout offers today, and the way to change it. */
export function DeliverySummary({client}:{client:DeliveryClient}){
 const [view,setView]=useState<DeliveryView|null>(null),[open,setOpen]=useState(false);
 useEffect(()=>{client.get().then(setView).catch(()=>setView(null))},[client]);
 if(!view)return null;
 return <section className="sm-panel sm-deliverysum" aria-labelledby="sm-deliverysum-title">
  <h2 id="sm-deliverysum-title">{t('التوصيل')}</h2>
  <p className="sm-hint">{summaryText(view)}</p>
  <div className="sm-row-btns"><button type="button" className="mz-btn ghost" onClick={()=>setOpen(true)}>{view.zones.length||view.pickup.enabled?t('غيّر التوصيل'):t('ظبّط التوصيل')}</button></div>
  {open&&<DeliverySheet client={client} view={view} onChange={setView} onClose={()=>setOpen(false)}/>}
 </section>;
}
