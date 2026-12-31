// «+ أضف قسم» (edit.html state 4): the ready sections, each drawn small from the shop's real data,
// then one short step of plain choices (at most five) before it goes into the page.
import {useState} from 'react';
import type {PageNode} from '../../studio/pagetree';
import type {MediaClient} from '../../studio/mediaLibrary';
import {GROUP_NAMES,LINK_NAMES,defaults,money,offered,optionsProblem,productRoom,type Gallery,type GalleryGroup,type SectionKind,type SectionOptions} from './gallery';
import {PicturePicker,Sheet} from './Sheets';
import {t,tf} from './editStrings';
import type {Lang} from './editModel';

function Seg<T extends string|number>({label,value,items,onPick}:{label:string;value:T|undefined;items:[T,string][];onPick:(v:T)=>void}){
 return <div className="ed-field"><span className="ed-field-top"><b>{label}</b></span>
  <span className="sm-seg ed-seg" role="group" aria-label={label}>{items.map(([v,l])=><button key={String(v)} type="button" aria-pressed={value===v} className={value===v?'on':''} onClick={()=>onPick(v)}>{l}</button>)}</span></div>;
}

const ICON=<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d="M20 6 9 17l-5-5"/></svg>;

/** A section drawn small, with the shop's own products, categories, services and number. */
export function Mini({kind,o,g,lang,room=12}:{kind:SectionKind;o:SectionOptions;g:Gallery;lang:Lang;room?:number}){
 const d=g.data;
 const name=(p:{name:string;name_en:string|null})=>(lang==='en'&&p.name_en)||p.name;
 const L=(ar:string,en:string)=>lang==='ar'?ar:en;
 const tiles=(list:typeof d.products)=><div className="gl-cards">{list.slice(0,4).map(p=><span key={p.id} className="gl-card">
  <i>{p.image_url?<img src={p.image_url} alt="" loading="lazy"/>:null}</i><b>{name(p)}</b><small>{money(p.price,lang)}</small></span>)}</div>;
 switch(kind){
  case 'products':{
   // The same rule as the server's: the picked ones, else the newest on the site, as many as fit.
   const list=o.pick?.length?d.products.filter(p=>o.pick!.includes(p.id)):d.products.slice(0,Math.min(o.count??4,room));
   return <div className="gl-mini"><b className="gl-h">{L('منتجات مختارة','Featured products')}</b>{tiles(list)}</div>;
  }
  case 'category':{
   const cat=d.categories.find(c=>c.id===o.category_id)??d.categories[0];
   return <div className="gl-mini"><b className="gl-h">{cat?.name??''}</b>{tiles(d.products.filter(p=>p.category_id===cat?.id).slice(0,Math.min(o.count??4,room)))}</div>;
  }
  case 'categories':return <div className="gl-mini"><b className="gl-h">{L('تسوّق بالفئة','Shop by category')}</b>
   <div className="gl-chips">{d.categories.filter(c=>!o.ids||o.ids.includes(c.id)).slice(0,6).map(c=><span key={c.id}>{c.name}<small>{c.count}</small></span>)}</div></div>;
  case 'services':return <div className="gl-mini gl-soft"><b className="gl-h">{L('خدماتنا','Our services')}</b>
   {d.services.slice(0,2).map((s,i)=><span key={i} className="gl-row"><b>{(lang==='en'&&s.name_en)||s.name}</b><small>{L('يبدأ من','From')} {money(s.price,lang)}</small></span>)}</div>;
  case 'banner':return <div className={'gl-mini gl-banner is-'+(o.background??'brand')} style={o.background==='photo'&&o.photo?{backgroundImage:`linear-gradient(rgba(0,0,0,.55),rgba(0,0,0,.55)),url("${o.photo}")`}:undefined}>
   <b className="gl-h">{L('عروض الأسبوع','This week’s offers')}</b><small>{L('اكتب هنا العرض أو الخبر بكلامك.','Write your offer or news here, in your words.')}</small><i className="gl-btn">{L('شوف المنتجات','See the products')}</i></div>;
  case 'why':return <div className="gl-mini"><b className="gl-h">{L('ليه تشتري مننا','Why buy from us')}</b>{[1,2,3].map(i=><span key={i} className="gl-row gl-check">{ICON}<i/></span>)}</div>;
  case 'reviews':return <div className="gl-mini"><b className="gl-h">{L('قالوا عننا','What customers say')}</b><div className="gl-cards">{Array.from({length:o.count??2},(_,i)=><span key={i} className="gl-card gl-quote">“<i/><i/></span>)}</div></div>;
  case 'faq':return <div className="gl-mini"><b className="gl-h">{L('أسئلة بتتسأل كتير','Common questions')}</b>{Array.from({length:o.count??3},(_,i)=><span key={i} className="gl-row gl-q"><b>?</b><i/></span>)}</div>;
  case 'ask':return <div className="gl-mini gl-soft"><b className="gl-h">{d.ask?.[lang]??L('مش لاقي اللي بتدور عليه؟','Can’t find what you’re looking for?')}</b><small>{L('اكتب اللي بتدور عليه وسيب رقمك.','Write what you are looking for and leave your number.')}</small>
   <span className="gl-fields"><i/><i/><i/></span><i className="gl-btn gl-main">{L('ابعت الطلب','Send the request')}</i></div>;
  case 'hours':return <div className="gl-mini gl-soft"><b className="gl-h">{L('مواعيدنا ومكاننا','Hours and location')}</b><small>{o.address||L('عنوان المحل','The shop’s address')}</small><small>{o.hours||L('مواعيد الشغل','Opening hours')}</small>{o.map?.trim()&&<i className="gl-btn">{L('افتح الخريطة','Open the map')}</i>}</div>;
  case 'whatsapp':return <div className="gl-mini gl-wa"><b className="gl-h">{L('عندك سؤال؟ كلمنا واتساب','A question? Message us on WhatsApp')}</b><small dir="ltr">{o.number||d.whatsapp||''}</small><i className="gl-btn">{L('كلّمنا على واتساب','Chat with us on WhatsApp')}</i></div>;
  default:{const k=g.kinds.find(x=>x.kind===kind);
   return <div className="gl-mini"><b className="gl-h">{k?.name?(lang==='en'&&k.name.en)||k.name.ar:''}</b><div className="gl-cards">{[1,2,3].map(i=><span key={i} className="gl-card"><i/></span>)}</div></div>;}
 }
}

/**
 * The gallery sheet. `onAdd` asks the server for the section and puts it in the page; it answers
 * the server's refusal in plain words, or null when the section is in.
 */
export default function GallerySheet({gallery,tree,lang,uiLang,media,onAdd,onClose}:{gallery:Gallery;tree:PageNode|null;lang:Lang;uiLang:Lang;media:MediaClient;
 onAdd:(kind:SectionKind,o:SectionOptions)=>Promise<string|null>;onClose:()=>void}){
 const [kind,setKind]=useState<SectionKind|null>(null),[o,setO]=useState<SectionOptions>({});
 const [busy,setBusy]=useState(false),[error,setError]=useState('');
 const d=gallery.data;
 const set=(patch:Partial<SectionOptions>)=>{setO(x=>({...x,...patch}));setError('')};
 async function add(){
  if(!kind)return;
  const problem=optionsProblem(kind,o);
  if(problem){setError(t(problem));return}
  setBusy(true);setError('');
  const refused=await onAdd(kind,o);
  setBusy(false);
  if(refused)setError(refused);
 }
 const kinds=offered(gallery,uiLang,t,tree);
 if(!kind){
  const groups:GalleryGroup[]=['yours','about','reach'];
  return <Sheet title={t('أضف قسم')} where={t('هيتحط في المكان اللي اخترته، وتقدر تنقله بعدين.')} onClose={onClose} wide>
   {groups.map(group=><div key={group} className="ed-field"><span className="ed-field-top"><b>{t(GROUP_NAMES[group])}</b></span>
    <div className="gl-grid">{kinds.filter(k=>k.group===group).map(k=>{
     const why=k.why;
     return <button key={k.kind} type="button" className={'gl-item'+(why?' is-off':'')} aria-disabled={!!why} data-kind={k.kind}
      onClick={()=>{if(why){setError(why);return}setKind(k.kind);setO(defaults(k.kind,gallery,tree));setError('')}}>
      <span className="gl-frame" aria-hidden><Mini kind={k.kind} o={defaults(k.kind,gallery,tree)} g={gallery} lang={lang}/></span>
      <b>{k.name}</b><small>{why||k.line}</small>
     </button>;
    })}</div></div>)}
   {error&&<p className="sm-err" role="alert">{error}</p>}
  </Sheet>;
 }
 const meta=kinds.find(k=>k.kind===kind)!;
 const count=(items:number[])=>items.map(n=>[n,String(n)] as [number,string]);
 const productName=(p:{name:string;name_en:string|null})=>(uiLang==='en'&&p.name_en)||p.name;
 const links=d.pages.filter(p=>p in LINK_NAMES&&p!=='/home').map(p=>[p,t(LINK_NAMES[p])] as [string,string]);
 // Only the counts that fit on this page: the server takes no more, so the preview shows no more.
 const room=productRoom(tree,gallery.limits).cards;
 const fitting=gallery.limits.counts.filter(n=>n<=room).length?gallery.limits.counts.filter(n=>n<=room):[Math.max(1,room)];
 return <Sheet title={meta.name} where={t('اختار وبعدين «أضف القسم». الكلام والصور بتغيّرهم بعدين من على الصفحة.')} onClose={onClose}
  foot={<div className="ed-foot-row"><button type="button" className="mz-btn ghost big" onClick={()=>{setKind(null);setError('')}}>{t('رجوع')}</button>
   <button type="button" className="mz-btn primary big ed-done" disabled={busy} aria-busy={busy} onClick={()=>void add()}>{busy&&<span className="sm-spin" aria-hidden/>}{t('أضف القسم')}</button></div>}>
  <span className="gl-frame gl-big" aria-hidden><Mini kind={kind} o={o} g={gallery} lang={lang} room={room}/></span>
  {kind==='products'&&<>
   <Seg label={t('أي منتجات')} value={o.pick?.length?'pick':'new'} items={[['new',t('الأحدث')],['pick',t('أختار بنفسي')]]} onPick={v=>set({pick:v==='pick'?d.products.slice(0,Math.min(4,o.count??4)).map(p=>p.id):[]})}/>
   {o.pick?.length?<div className="ed-field"><span className="ed-field-top"><b>{tf('اختار لحد {n} منتجات',{n:6})}</b></span>
    <div className="gl-picks">{d.products.slice(0,24).map(p=>{const on=!!o.pick?.includes(p.id);return <label key={p.id} className={'gl-pick'+(on?' on':'')}>
     <input type="checkbox" checked={on} disabled={!on&&(o.pick?.length??0)>=6} onChange={e=>set({pick:e.target.checked?[...(o.pick??[]),p.id]:(o.pick??[]).filter(x=>x!==p.id)})}/>
     <i>{p.image_url?<img src={p.image_url} alt="" loading="lazy"/>:null}</i><span>{productName(p)}</span></label>})}</div></div>
   :<><Seg label={t('عدد المنتجات')} value={o.count} items={count(fitting)} onPick={v=>set({count:v})}/>
    <p className="ed-hint">{t('بنحط أحدث منتجاتك اللي في الموقع، هي نفسها اللي فوق. منتج جديد بيظهر في المتجر لوحده، وتقدر تحطه هنا من «أختار بنفسي».')}</p></>}
  </>}
  {kind==='category'&&<>
   <label className="ed-field"><span className="ed-field-top"><b>{t('أي فئة')}</b></span>
    <select className="sm-inp" value={o.category_id} onChange={e=>set({category_id:e.target.value})}>{d.categories.map(c=><option key={c.id} value={c.id}>{c.name} ({c.count})</option>)}</select></label>
   <Seg label={t('عدد المنتجات')} value={o.count} items={count(fitting)} onPick={v=>set({count:v})}/>
   <p className="ed-hint">{t('القسم بياخد منتجات الفئة اللي في الموقع دلوقتي.')}</p>
  </>}
  {kind==='categories'&&<div className="ed-field"><span className="ed-field-top"><b>{t('الفئات اللي تظهر')}</b></span>
   <div className="gl-picks">{d.categories.map(c=>{const on=!!o.ids?.includes(c.id);return <label key={c.id} className={'gl-pick'+(on?' on':'')}>
    <input type="checkbox" checked={on} disabled={!on&&(o.ids?.length??0)>=6} onChange={e=>set({ids:e.target.checked?[...(o.ids??[]),c.id]:(o.ids??[]).filter(x=>x!==c.id)})}/><span>{c.name}</span></label>})}</div>
   <p className="ed-hint">{t('كل فئة ليها زرار بيفتح صفحتها بمنتجاتها.')}</p></div>}
  {kind==='services'&&<>
   <div className="sm-setrow ed-setrow"><label className="sm-setrow-t" htmlFor="gl-svc-btn"><b>{t('زرار «اطلب خدمة»')}</b><small>{t('بيفتح صفحة الخدمات وطلب الخدمة')}</small></label>
    <span className="sm-tgl"><input id="gl-svc-btn" type="checkbox" role="switch" checked={!!o.button} disabled={!d.pages.includes('/services')} onChange={e=>set({button:e.target.checked})}/><span aria-hidden/></span></div>
   <p className="ed-hint">{t('الخدمات وأسعارها بتتعدّل من الدعم الفني، وتظهر هنا لوحدها.')}</p>
  </>}
  {kind==='banner'&&<>
   <Seg label={t('الخلفية')} value={o.background} items={[['photo',t('صورة')],['brand',t('لون المحل')],['dark',t('غامقة')]]} onPick={v=>set({background:v})}/>
   {o.background==='photo'&&<PicturePicker media={media} src={o.photo??''} onPick={url=>set({photo:url})}
    productPhotos={d.products.filter(p=>p.image_url).map(p=>({url:p.image_url!,label:productName(p)}))}/>}
   <label className="ed-field"><span className="ed-field-top"><b>{t('الزرار يودّي على')}</b></span>
    <select className="sm-inp" value={o.link} onChange={e=>set({link:e.target.value})}>{links.map(([v,l])=><option key={v} value={v}>{l}</option>)}</select></label>
  </>}
  {kind==='why'&&<p className="ed-hint">{t('بنحط 3 أسباب من نشاطك، وتغيّرهم بكلامك بلمسة على كل سطر.')}</p>}
  {kind==='reviews'&&<>
   <Seg label={t('كام رأي')} value={o.count} items={count([2,3])} onPick={v=>set({count:v})}/>
   <p className="ed-hint">{t('انقل كلام عملاء حقيقيين (من واتساب أو فيسبوك) واكتب اسمهم الأول. لحد ما تكتبه، عليه علامة «ده كلام مثال».')}</p>
  </>}
  {kind==='faq'&&<Seg label={t('كام سؤال')} value={o.count} items={count([2,3,4])} onPick={v=>set({count:v})}/>}
  {kind==='ask'&&<p className="ed-hint">{t('العميل بيكتب اسمه ورقمه واللي عايزه، وطلبه بيوصلك في «اللي وصلك». الرقم لازم، عشان تعرف ترد عليه.')}</p>}
  {kind==='hours'&&<>
   <label className="ed-field"><span className="ed-field-top"><b>{t('العنوان')}</b></span><input className="sm-inp" value={o.address??''} maxLength={200} placeholder={t('زي: شارع الجيش، السويس')} onChange={e=>set({address:e.target.value})}/></label>
   <label className="ed-field"><span className="ed-field-top"><b>{t('المواعيد')}</b></span><input className="sm-inp" value={o.hours??''} maxLength={200} placeholder={t('زي: كل يوم من 10 الصبح لـ 10 بالليل')} onChange={e=>set({hours:e.target.value})}/></label>
   <label className="ed-field"><span className="ed-field-top"><b>{t('لينك المحل على خرايط جوجل')}</b><small className="ed-hint">{t('اختياري')}</small></span><input className="sm-inp" dir="ltr" inputMode="url" value={o.map??''} maxLength={2000} placeholder="https://maps.app.goo.gl/…" onChange={e=>set({map:e.target.value})}/></label>
   <p className="ed-hint">{t('افتح محلك على خرايط جوجل، دوس «مشاركة» وانسخ اللينك هنا. القسم هيبقى فيه زرار «افتح الخريطة». من غير لينك بنكتب العنوان بالكلام بس.')}</p>
  </>}
  {kind==='whatsapp'&&<>
   <label className="ed-field"><span className="ed-field-top"><b>{t('رقم الواتساب')}</b></span><input className="sm-inp" dir="ltr" inputMode="tel" value={o.number??''} maxLength={40} onChange={e=>set({number:e.target.value})}/></label>
   <p className="ed-hint">{t('القسم فيه زرار «كلّمنا على واتساب» بيفتح المحادثة على الرقم ده، ومعاها رسالة جاهزة إن العميل جاي من موقعك.')}</p>
  </>}
  {kind.startsWith('module:')&&<p className="ed-hint">{t('القسم بيعرض أحدث 3، وبيتحدّث لوحده مع كل جديد.')}</p>}
  {error&&<p className="sm-err" role="alert">{error}</p>}
 </Sheet>;
}
