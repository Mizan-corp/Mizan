import {useEffect,useRef,useState,type KeyboardEvent,type PointerEvent,type ReactNode} from 'react';
import {themeStyle,type ThemeSpec} from '../studio/treerender';
import {SiteApiError} from '../studio/sitePages';
import Shell from './Shell';
import {t,tf} from './simpleStrings';
import {useUILang} from '../studio/uiStrings';
import {canonical,derivable,footerLinks,fromView,move,nameLabels,ownRows,problems,stopFollowing,toBody,toggle,type Labels,type ListName,type MenuClient,type MenuModel,type MenuView,type Row} from './menuModel';
import type {MediaClient} from '../studio/mediaLibrary';
import {BrandPreview,BrandRow,ShopSheet} from './Shop';
import './menu.css';

const GRIP=<svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor" aria-hidden><circle cx="9" cy="6" r="1.6"/><circle cx="15" cy="6" r="1.6"/><circle cx="9" cy="12" r="1.6"/><circle cx="15" cy="12" r="1.6"/><circle cx="9" cy="18" r="1.6"/><circle cx="15" cy="18" r="1.6"/></svg>;

function what(r:Row,pages:MenuView['pages']):ReactNode{
 if(r.kind==='home')return t('الصفحة الرئيسية');
 if(r.kind==='category')return t('فئة من المخزن');
 if(r.kind==='whatsapp')return t('واتساب');
 if(r.kind==='page'){
  const p=pages.find(x=>'/'+x.slug===r.href.split(/[?#]/)[0]);
  const [before,after]=(p?t('صفحة: {page}'):t('صفحة مش موجودة: {page}')).split('{page}');
  return <>{before}<bdi dir="ltr">{p?'/'+p.slug:r.href}</bdi>{after}</>;
 }
 return <bdi dir="ltr">{r.href.replace(/^https?:\/\/(www\.)?/,'').slice(0,40)}</bdi>;
}

/** One list of the screen: tick to show, drag by the handle (or ↑↓ from the keyboard), the
    name in Arabic and English side by side. Rows that are not one of the site's own pages or
    categories can be taken out altogether. */
export function RowList({rows,onChange,langs,limit,pages,label,fixed}:{rows:Row[];onChange:(rows:Row[])=>void;langs:('ar'|'en')[];limit:number;pages:MenuView['pages'];label:string;fixed?:boolean}){
 const box=useRef<HTMLUListElement|null>(null);
 const drag=useRef<{from:number;to:number}|null>(null);
 const [dragging,setDragging]=useState<number|null>(null);
 const shown=rows.filter(r=>r.on).length;
 function edit(i:number,lang:'ar'|'en',value:string){onChange(rows.map((r,j)=>j===i?{...r,labels:{...r.labels,[lang]:value}}:r))}
 function down(e:PointerEvent<HTMLButtonElement>,i:number){
  e.preventDefault();drag.current={from:i,to:i};setDragging(i);
  try{e.currentTarget.setPointerCapture(e.pointerId)}catch{/* jsdom */}
 }
 function over(e:PointerEvent<HTMLButtonElement>){
  if(!drag.current||!box.current)return;
  const items=[...box.current.querySelectorAll<HTMLLIElement>(':scope>li')];
  let to=items.length-1;
  for(let i=0;i<items.length;i++){const b=items[i].getBoundingClientRect();if(e.clientY<b.top+b.height/2){to=i;break}}
  drag.current.to=to;
  box.current.style.setProperty('--sm-drop',String(to));
 }
 function up(){
  const d=drag.current;drag.current=null;setDragging(null);
  if(d&&d.from!==d.to)onChange(move(rows,d.from,d.to));
 }
 function key(e:KeyboardEvent<HTMLButtonElement>,i:number){
  if(e.key==='ArrowUp'&&i>0){e.preventDefault();onChange(move(rows,i,i-1))}
  if(e.key==='ArrowDown'&&i<rows.length-1){e.preventDefault();onChange(move(rows,i,i+1))}
 }
 return <ul className="sm-mrows" ref={box} aria-label={label}>
  {rows.map((r,i)=><li key={r.key} className={'sm-mrow'+(r.on?'':' off')+(dragging===i?' drag':'')}>
   <button type="button" className="sm-grip" aria-label={t('اسحب لترتيب، أو استعمل الأسهم')} onPointerDown={e=>down(e,i)} onPointerMove={over} onPointerUp={up} onPointerCancel={up} onKeyDown={e=>key(e,i)}>{GRIP}</button>
   <label className="sm-mck"><input type="checkbox" checked={r.on} disabled={!r.on&&shown>=limit} aria-label={tf('اعرض «{name}»',{name:r.labels.ar||r.labels.en||r.href})} onChange={e=>onChange(toggle(rows,i,e.target.checked))}/></label>
   <div className={'sm-mlabels n'+langs.length}>
    {langs.map(lang=><input key={lang} className={'sm-inp'+(r.on&&!(r.labels.ar||r.labels.en)?' bad':'')+(lang==='en'&&r.on&&!r.labels.en&&langs.length>1?' miss':'')} lang={lang} dir={lang==='ar'?'rtl':'ltr'} value={r.labels[lang]??''} maxLength={40}
     placeholder={lang==='ar'?t('بالعربي'):t('بالإنجليزي')} aria-label={lang==='ar'?t('الاسم بالعربي'):t('الاسم بالإنجليزي')} onChange={e=>edit(i,lang,e.target.value)}/>)}
   </div>
   <div className="sm-mwhat">
    <span>{what(r,pages)}</span>
    <span className="sm-mmove">
     <button type="button" className="sm-textbtn" disabled={i===0} aria-label={t('لفوق')} onClick={()=>onChange(move(rows,i,i-1))}>↑</button>
     <button type="button" className="sm-textbtn" disabled={i===rows.length-1} aria-label={t('لتحت')} onClick={()=>onChange(move(rows,i,i+1))}>↓</button>
     {!fixed&&!r.derived&&r.kind!=='page'&&r.kind!=='home'&&r.kind!=='category'&&<button type="button" className="sm-textbtn" onClick={()=>onChange(rows.filter((_,j)=>j!==i))}>{t('شيل')}</button>}
    </span>
   </div>
  </li>)}
 </ul>;
}

type Target=ListName|`group:${string}`;

/** A page-bottom line shows whole: as many rows as its words need on a phone (two to five). */
export function lineRows(text?:string):number{return Math.min(5,Math.max(2,Math.ceil((text??'').length/24)))}

/** The menu or the page bottom as it will read, in the site's colours and in one language: the
    names, the order and what shows, at a glance (the full page is in «اتفرّج على موقعك»). */
function MenuPreview({model,view,theme,tab,lang,onShop}:{model:MenuModel;view:MenuView;theme?:ThemeSpec;tab:'top'|'bottom';lang:'ar'|'en';onShop?:()=>void}){
 const name=(l:Labels)=>l[lang]||l.ar||l.en||'';
 return <div className="sm-mpv" aria-label={t('معاينة')} dir={lang==='ar'?'rtl':'ltr'} lang={lang} style={themeStyle(theme)}>
  {tab==='top'?<div className="sm-mpv-head">
   <button type="button" className="sm-mpv-brand" aria-label={t('غيّر الاسم أو الشعار')} onClick={onShop}><BrandPreview shop={view.shop} lang={lang}/></button>
   <nav>{model.top.filter(r=>r.on).map(r=><span key={r.key}>{name(r.labels)}</span>)}</nav>
   {model.bar.some(r=>r.on)&&<nav className="sm-mpv-bar">{model.bar.filter(r=>r.on).map(r=><span key={r.key}>{name(r.labels)}</span>)}</nav>}
  </div>:<div className="sm-mpv-foot">
   {model.lines.filter(l=>name(l)).map((l,i)=><p key={i}>{name(l)}</p>)}
   <nav>{footerLinks(model).map(r=><span key={r.key}>{name(r.labels)}</span>)}</nav>
   {model.groups.length>0&&<div className="sm-mpv-cols">{model.groups.map(g=><div key={g.key}><b>{name(g.title)}</b>{g.rows.filter(r=>r.on).map(r=><span key={r.key}>{name(r.labels)}</span>)}</div>)}</div>}
  </div>}
 </div>;
}

function AddLink({view,langs,onAdd,onClose}:{view:MenuView;langs:('ar'|'en')[];onAdd:(row:Row)=>void;onClose:()=>void}){
 const [kind,setKind]=useState<'page'|'category'|'whatsapp'|'link'|null>(null);
 const [page,setPage]=useState(view.pages[0]?.slug??''),[cat,setCat]=useState(view.categories[0]?.id??'');
 const [url,setUrl]=useState(''),[ar,setAr]=useState(''),[en,setEn]=useState('');
 const kinds:[typeof kind,string,string][]=[
  ['page',t('صفحة من موقعك'),t('أي صفحة، حتى لو مستخبية في القائمة')],
  ...(view.categories.length?[['category',t('فئة من المخزن'),t('مثلًا: لابتوبات')] as [typeof kind,string,string]]:[]),
  ...(view.whatsapp?[['whatsapp',t('واتساب'),t('العميل يكلمك برسالة')] as [typeof kind,string,string]]:[]),
  ['link',t('رابط تاني'),t('فيسبوك، إنستجرام، أو أي موقع')],
 ];
 const urlOk=/^https:\/\/[^\s/]+\.[^\s]+$/.test(url.trim())||/^[^\s/]+\.[^\s]+$/.test(url.trim());
 const ready=kind==='page'?!!page:kind==='category'?!!cat:kind==='whatsapp'?true:kind==='link'?urlOk&&!!(ar.trim()||en.trim()):false;
 function add(){
  let row:Row|null=null;
  const k='x'+Date.now();
  if(kind==='page'){const p=view.pages.find(x=>x.slug===page);if(p)row={key:k,href:p.is_home?'/':'/'+p.slug,labels:{...(p.titles.ar?{ar:p.titles.ar.slice(0,40)}:{}),...(p.titles.en?{en:p.titles.en.slice(0,40)}:{})},on:true,kind:p.is_home?'home':'page'}}
  if(kind==='category'){const c=view.categories.find(x=>x.id===cat);if(c)row={key:k,href:'/category/c/'+c.id,labels:nameLabels(c.name.slice(0,40)),on:true,kind:'category'}}
  if(kind==='whatsapp')row={key:k,href:'https://wa.me/'+view.whatsapp,labels:{ar:'واتساب',en:'WhatsApp'},on:true,kind:'whatsapp'};
  if(kind==='link'){const u=url.trim();row={key:k,href:u.startsWith('https://')?u:'https://'+u,labels:{...(ar.trim()?{ar:ar.trim()}:{}),...(en.trim()?{en:en.trim()}:{})},on:true,kind:'link'}}
  if(row)onAdd(row);
 }
 return <div className="sm-sheet-wrap" role="presentation" onClick={e=>{if(e.target===e.currentTarget)onClose()}}>
  <div className="sm-sheet" role="dialog" aria-modal="true" aria-labelledby="sm-add-title">
   <div className="sm-sheet-head"><h2 id="sm-add-title">{t('أضف رابط')}</h2><button type="button" className="mz-btn ghost" onClick={onClose}>{t('إلغاء')}</button></div>
   <div className="sm-opts sm-opts-tight">{kinds.map(([k,title,desc])=><button key={k} type="button" className={'sm-opt'+(kind===k?' on':'')} aria-pressed={kind===k} onClick={()=>setKind(k)}><span className="sm-dot" aria-hidden/><span className="sm-opt-t"><b>{title}</b><small>{desc}</small></span></button>)}</div>
   {kind==='page'&&<label className="sm-field"><span>{t('أنهي صفحة')}</span><select className="sm-inp" value={page} onChange={e=>setPage(e.target.value)}>{view.pages.map(p=><option key={p.id} value={p.slug}>{(p.titles.ar||p.titles.en||p.slug)+' · /'+p.slug}</option>)}</select></label>}
   {kind==='category'&&<label className="sm-field"><span>{t('أنهي فئة')}</span><select className="sm-inp" value={cat} onChange={e=>setCat(e.target.value)}>{view.categories.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}</select></label>}
   {kind==='whatsapp'&&<p className="sm-hint">{t('هيفتح واتساب على')} <bdi dir="ltr">+{view.whatsapp}</bdi></p>}
   {kind==='link'&&<>
    <label className="sm-field"><span>{t('الرابط')}</span><input className="sm-inp" dir="ltr" inputMode="url" placeholder="facebook.com/…" value={url} onChange={e=>setUrl(e.target.value)}/></label>
    {url.trim()&&!urlOk&&<p className="sm-err" role="alert">{t('اكتب عنوان كامل زي facebook.com/mypage')}</p>}
    <div className={'sm-mlabels n'+langs.length}>{langs.map(lang=><label key={lang} className="sm-field"><span>{lang==='ar'?t('الاسم بالعربي'):t('الاسم بالإنجليزي')}</span><input className="sm-inp" lang={lang} dir={lang==='ar'?'rtl':'ltr'} maxLength={40} value={lang==='ar'?ar:en} onChange={e=>lang==='ar'?setAr(e.target.value):setEn(e.target.value)}/></label>)}</div>
   </>}
   <button type="button" className="mz-btn primary big sm-wide" disabled={!ready} onClick={add}>{t('أضف')}</button>
  </div>
 </div>;
}

function useMenu(client:MenuClient){
 const [view,setView]=useState<MenuView|null>(null);
 const [model,setModel]=useState<MenuModel|null>(null);
 const [status,setStatus]=useState<''|'saving'|'saved'|'error'|'blocked'>('');
 const [note,setNote]=useState(''),[loadError,setLoadError]=useState('');
 const saved=useRef(''),token=useRef(''),known=useRef<Set<string>>(new Set()),inflight=useRef<Promise<void>|null>(null);
 function adopt(v:MenuView,reset:boolean){
  setView(v);token.current=v.token;known.current=derivable(v);
  if(reset){const m=fromView(v);setModel(m);saved.current=canonical(m,known.current)}
 }
 function load(){return client.get().then(v=>{adopt(v,true);setLoadError('')}).catch(e=>setLoadError(e instanceof SiteApiError&&e.detail?e.detail:t('مقدرناش نفتح القائمة. جرّب تاني.')))}
 useEffect(()=>{void load()},[]);
 async function save(m:MenuModel){
  if(!view)return;
  if(problems(m,view.limits).length){setStatus('blocked');return}
  const body=toBody(m,token.current,known.current);
  const sig=canonical(m,known.current);
  if(sig===saved.current)return;
  setStatus('saving');
  try{
   const v=await client.put(body);
   adopt(v,false);saved.current=sig;setStatus('saved');
  }catch(e){
   if(e instanceof SiteApiError&&e.status===409){setNote(t('القائمة اتغيّرت من مكان تاني، فجبنا آخر نسخة.'));await load();setStatus('')}
   else setStatus('error');
  }
 }
 // Saves as the owner goes: a short pause after the last change, one save at a time.
 useEffect(()=>{
  if(!model||!view)return;
  const timer=setTimeout(()=>{inflight.current=(inflight.current??Promise.resolve()).then(()=>save(model))},650);
  return()=>clearTimeout(timer);
 },[model]);
 return {view,model,setModel,status,note,loadError,load,adopt,setStatus,save};
}

/** «القائمة وآخر الصفحة» (ADR-017 Phase 3, mockup menu.html): the site's pages in order with a tick
    each, names in Arabic and English side by side, «أضف رابط» for anything else, the category bar,
    and the page bottom's lines, links and columns. On a live site the edits wait for «انشر». */
export default function Menu({client,media,theme,onBack,backLabel}:{client:MenuClient;media:MediaClient;theme?:ThemeSpec;onBack:()=>void;backLabel:string}){
 const m=useMenu(client);
 const [tab,setTab]=useState<'top'|'bottom'>('top');
 const [shop,setShop]=useState(false);
 const uiEn=useUILang()==='en';
 const [adding,setAdding]=useState<Target|null>(null);
 const [lang,setLang]=useState<'ar'|'en'>('ar');
 const {view,model}=m;
 const langs=view?.languages?.length?view.languages:(['ar'] as ('ar'|'en')[]);
 const shownLang=langs.includes(lang)?lang:langs[0];
 function set(list:Target,rows:Row[]){
  if(!model)return;
  if(list.startsWith('group:')){const k=list.slice(6);m.setModel({...model,groups:model.groups.map(g=>g.key===k?{...g,rows}:g)});return}
  m.setModel({...model,[list as ListName]:rows});
 }
 function rowsOf(list:Target):Row[]{
  if(!model)return [];
  if(list.startsWith('group:'))return model.groups.find(g=>g.key===list.slice(6))?.rows??[];
  return model[list as ListName];
 }
 async function discard(){
  try{const v=await client.discard();m.adopt(v,true);m.setStatus('')}catch{m.setStatus('error')}
 }
 async function keepMine(){
  if(!model)return;
  try{await client.discard();const v=await client.get();m.adopt(v,false);await m.save(model)}catch{m.setStatus('error')}
 }
 const sub=m.status==='saving'?t('بنحفظ…'):m.status==='saved'?(view?.live?t('اتحفظت، وهتظهر للناس لما تنشر'):t('اتحفظت')):m.status==='error'?t('ما اتحفظتش. جرّب تاني.'):m.status==='blocked'?t('في حاجة ناقصة، فما حفظناش'):view?.live&&view.draft?t('فيها تعديلات لسه متنشرتش'):'';
 const issues=view&&model?problems(model,view.limits):[];
 const back=<button type="button" className="mz-btn ghost sm-back" onClick={onBack}>{backLabel}</button>;
 if(!view||!model)return <Shell title={t('القائمة وآخر الصفحة')} progress={null}>
  {back}
  {m.loadError?<div className="sm-alert" role="alert"><p>{m.loadError}</p><button type="button" className="mz-btn ghost" onClick={()=>void m.load()}>{t('جرّب تاني')}</button></div>:<p className="sm-hint" role="status">{t('بنجهّز…')}</p>}
 </Shell>;
 const top=model.top.filter(r=>r.on).length,bottom=footerLinks(model).length;
 const own=ownRows(model);
 return <Shell title={t('القائمة وآخر الصفحة')} sub={sub} progress={null}>
  <div className="sm-menu-screen">
  {back}
  {m.note&&<p className="sm-note" role="status">{m.note}</p>}
  {view.conflict&&<div className="sm-alert" role="alert">
   <p>{t('القائمة اتعدّلت من الوضع المتقدّم بعد ما بدأت تعديلاتك هنا. لو نشرت دلوقتي، تعديل الوضع المتقدّم هيضيع.')}</p>
   <div className="sm-row-btns"><button type="button" className="mz-btn primary" onClick={()=>void keepMine()}>{t('كمّل بتعديلاتي')}</button><button type="button" className="mz-btn ghost" onClick={()=>void discard()}>{t('ارجع للي منشور')}</button></div>
  </div>}
  {!view.conflict&&view.live&&view.draft&&<div className="sm-mdraft"><span>{t('التعديلات دي بتظهر للناس لما تدوس «انشر».')}</span><button type="button" className="sm-textbtn" onClick={()=>void discard()}>{t('ارجع للي منشور')}</button></div>}
  {!view.live&&<p className="sm-hint">{t('بتتحفظ لوحدها وانت بتعدّل.')}</p>}
  <div className="sm-row-btns sm-mtabs">
   <span className="sm-seg" role="tablist" aria-label={t('القائمة وآخر الصفحة')}>
    <button type="button" role="tab" aria-selected={tab==='top'} className={tab==='top'?'on':''} onClick={()=>setTab('top')}>{t('القائمة فوق')}</button>
    <button type="button" role="tab" aria-selected={tab==='bottom'} className={tab==='bottom'?'on':''} onClick={()=>setTab('bottom')}>{t('آخر الصفحة')}</button>
   </span>
   {langs.length>1&&<span className="sm-seg" role="group" aria-label={t('لغة المعاينة')}>{langs.map(l=><button key={l} type="button" aria-pressed={shownLang===l} className={shownLang===l?'on':''} onClick={()=>setLang(l)}>{l==='ar'?'عربي':'English'}</button>)}</span>}
  </div>
  {model&&<MenuPreview model={model} view={view} theme={theme} tab={tab} lang={shownLang} onShop={()=>setShop(true)}/>}
  <p className="sm-hint">{tab==='top'?t('على الموبايل القائمة بتفتح لما العميل يدوس ☰.'):t('ده آخر كل صفحة في الموقع.')}</p>
  {issues.includes('unnamed')&&<p className="sm-err" role="alert">{t('كل رابط ظاهر محتاج اسم بالعربي أو بالإنجليزي.')}</p>}
  {issues.includes('untitled')&&<p className="sm-err" role="alert">{t('كل عمود محتاج عنوان.')}</p>}
  {tab==='top'&&<>
   <section className="sm-panel sm-mshop">
    <span className="sm-mshop-pv"><BrandRow shop={view.shop} langs={langs}/></span>
    <button type="button" className="mz-btn ghost" onClick={()=>setShop(true)}>{t('غيّر الاسم أو الشعار')}</button>
   </section>
   <section className="sm-panel sm-msec">
    <h2>{t('القائمة')}<small>{tf('ظاهر في الموقع: {n} من {m}',{n:top,m:view.limits.header})}</small></h2>
    {langs.length>1&&<div className="sm-mhead"><span>{t('عربي')}</span><span>English</span></div>}
    <RowList rows={model.top} onChange={rows=>set('top',rows)} langs={langs} limit={view.limits.header} pages={view.pages} label={t('القائمة')}/>
    {top>=view.limits.header&&<p className="sm-hint">{tf('القائمة فوق بتاخد لحد {n} روابط. شيل علامة واحد عشان تعرض غيره.',{n:view.limits.header})}</p>}
    <button type="button" className="mz-btn soft sm-madd" onClick={()=>setAdding('top')}>+ {t('أضف رابط')}</button>
   </section>
   {model.bar.length>0&&<section className="sm-panel sm-msec">
    <h2>{t('شريط الفئات')}<small>{t('تحت القائمة، للفئات أو أي رابط')}</small></h2>
    <RowList rows={model.bar} onChange={rows=>set('bar',rows)} langs={langs} limit={view.limits.bar} pages={view.pages} label={t('شريط الفئات')}/>
    <button type="button" className="mz-btn soft sm-madd" onClick={()=>setAdding('bar')}>+ {t('أضف رابط')}</button>
   </section>}
  </>}
  {tab==='bottom'&&<>
   <section className="sm-panel sm-msec">
    <h2>{t('سطور آخر الصفحة')}</h2>
    {model.lines.map((l,i)=><div key={i} className={'sm-mlabels n'+langs.length+' sm-mline'}>
     {langs.map(lang=><textarea key={lang} className={'sm-inp'+(lang==='en'&&!l.en&&langs.length>1?' miss':'')} lang={lang} dir={lang==='ar'?'rtl':'ltr'} rows={lineRows(l[lang])} maxLength={120} value={l[lang]??''} aria-label={lang==='ar'?t('السطر بالعربي'):t('السطر بالإنجليزي')}
      onChange={e=>m.setModel({...model,lines:model.lines.map((x,j)=>j===i?{...x,[lang]:e.target.value}:x)})}/>)}
     <button type="button" className="sm-textbtn" onClick={()=>m.setModel({...model,lines:model.lines.filter((_,j)=>j!==i)})}>{t('شيل السطر')}</button>
    </div>)}
    {model.lines.length<view.limits.lines&&<button type="button" className="mz-btn soft sm-madd" onClick={()=>m.setModel({...model,lines:[...model.lines,{}]})}>+ {t('أضف سطر')}</button>}
   </section>
   <section className="sm-panel sm-msec">
    <h2>{t('روابط آخر الصفحة')}<small>{tf('ظاهر في الموقع: {n} من {m}',{n:bottom,m:view.limits.footer})}</small></h2>
    <label className="sm-mfollow"><span className="sm-tgl"><input type="checkbox" role="switch" checked={model.follows}
      onChange={e=>m.setModel(e.target.checked?{...model,follows:true}:stopFollowing(model))}/><span/></span>
     <span><b>{t('زي القائمة')}</b><small>{model.follows?t('روابط القائمة فوق بتظهر هنا لوحدها وبنفس الترتيب، وأي صفحة تضيفها للقائمة بتنضاف هنا كمان.'):t('شغّلها وروابط آخر الصفحة تبقى نفس روابط القائمة فوق، وتقدر تزوّد عليها.')}</small></span></label>
    {model.follows&&<p className="sm-mfrom">{t('من القائمة فوق:')} {model.top.some(r=>r.on)?model.top.filter(r=>r.on).map((r,i)=><span key={r.key}>{i>0&&(uiEn?', ':'، ')}<bdi>{(uiEn?r.labels.en||r.labels.ar:r.labels.ar||r.labels.en)||r.href}</bdi></span>):t('لسه مفيش')}</p>}
    {model.follows&&<h3 className="sm-mown">{t('روابط زيادة في آخر الصفحة بس')}</h3>}
    {langs.length>1&&own.length>0&&<div className="sm-mhead"><span>{t('عربي')}</span><span>English</span></div>}
    <RowList rows={own} onChange={rows=>set('bottom',model.follows?[...rows,...model.bottom.filter(r=>!own.includes(r))]:rows)} langs={langs} limit={view.limits.footer-(model.follows?top:0)} pages={view.pages} label={t('روابط آخر الصفحة')}/>
    {issues.includes('bottom_full')&&<p className="sm-err" role="alert">{tf('آخر الصفحة كده فيه أكتر من {n} روابط. شيل رابط من القائمة أو من آخر الصفحة.',{n:view.limits.footer})}</p>}
    <button type="button" className="mz-btn soft sm-madd" onClick={()=>setAdding('bottom')}>+ {t('أضف رابط')}</button>
   </section>
   {model.groups.map((g,gi)=><section key={g.key} className="sm-panel sm-msec">
    <h2>{tf('عمود {n}',{n:gi+1})}</h2>
    <div className={'sm-mlabels n'+langs.length}>{langs.map(lang=><input key={lang} className="sm-inp" lang={lang} dir={lang==='ar'?'rtl':'ltr'} maxLength={40} value={g.title[lang]??''} placeholder={t('عنوان العمود')} aria-label={lang==='ar'?t('عنوان العمود بالعربي'):t('عنوان العمود بالإنجليزي')}
     onChange={e=>m.setModel({...model,groups:model.groups.map(x=>x.key===g.key?{...x,title:{...x.title,[lang]:e.target.value} as Labels}:x)})}/>)}</div>
    <RowList rows={g.rows} onChange={rows=>set(`group:${g.key}`,rows)} langs={langs} limit={view.limits.group_links} pages={view.pages} label={tf('عمود {n}',{n:gi+1})} fixed/>
    <div className="sm-row-btns">
     {g.rows.length<view.limits.group_links&&<button type="button" className="mz-btn soft" onClick={()=>setAdding(`group:${g.key}`)}>+ {t('أضف رابط')}</button>}
     {g.rows.length>0&&<button type="button" className="sm-textbtn" onClick={()=>set(`group:${g.key}`,g.rows.filter(r=>r.on))}>{t('شيل اللي من غير علامة')}</button>}
     <button type="button" className="sm-textbtn" onClick={()=>m.setModel({...model,groups:model.groups.filter(x=>x.key!==g.key)})}>{t('شيل العمود')}</button>
    </div>
   </section>)}
   {model.groups.length<view.limits.groups&&<button type="button" className="mz-btn ghost sm-madd" onClick={()=>m.setModel({...model,groups:[...model.groups,{key:'g'+Date.now(),title:{ar:t('روابط'),...(langs.includes('en')?{en:'Links'}:{})},rows:[]}]})}>+ {t('أضف عمود')}</button>}
  </>}
  </div>
  {shop&&<ShopSheet client={client} view={view} media={media} theme={theme} onClose={()=>setShop(false)} onSaved={v=>{m.adopt(v,false);setShop(false)}}/>}
  {adding&&<AddLink view={view} langs={langs} onClose={()=>setAdding(null)} onAdd={row=>{
   // While the page bottom follows the menu, a link added there is one of its own.
   const following=adding==='bottom'&&model.follows;
   const list=following?own:rowsOf(adding);
   const shownCount=list.filter(r=>r.on).length;
   const limit=adding==='top'?view.limits.header:adding==='bar'?view.limits.bar:adding==='bottom'?view.limits.footer-(model.follows?top:0):view.limits.group_links;
   const existing=list.findIndex(r=>r.href===row.href);
   let rows=existing>=0?toggle(list,existing,true):[...list.filter(r=>r.on),row,...list.filter(r=>!r.on)];
   if(shownCount>=limit)rows=existing>=0?list:[...list.filter(r=>r.on),{...row,on:false},...list.filter(r=>!r.on)];
   set(adding,following?[...rows,...model.bottom.filter(r=>!own.includes(r))]:rows);setAdding(null);
  }}/>}
 </Shell>;
}

/** The ready screen's short menu: what the menu shows, pages a visitor cannot reach yet, a tick
    to take one out, and the way to the full screen. */
export function MenuSummary({client,added,onOpen}:{client:MenuClient;added:string[];onOpen:()=>void}){
 const m=useMenu(client);
 const {view,model}=m;
 const [declined,setDeclined]=useState(false);
 if(!view||!model)return null;
 const rows=model.top.filter(r=>r.on||(r.derived&&added.includes(r.href.replace(/^\//,''))));
 // The wizard put new pages in the menu, but the page bottom keeps its own links and lacks them:
 // offer to make it follow the menu (round 6).
 const bottom=new Set(footerLinks(model).map(r=>r.href));
 const missing=model.follows||declined?[]:model.top.filter(r=>r.on&&added.includes(r.href.replace(/^\//,''))&&!bottom.has(r.href));
 const langs=view.languages.length?view.languages:['ar'];
 const name=(r:Row)=>(langs[0]==='en'?r.labels.en||r.labels.ar:r.labels.ar||r.labels.en)||r.href;
 return <section className="sm-panel sm-msum" aria-labelledby="sm-msum-title">
  <h2 id="sm-msum-title">{t('القائمة فوق')}</h2>
  <p className="sm-hint">{view.live?t('شيل العلامة من أي صفحة مش عايزها في القائمة. التغيير بيظهر للناس لما تنشر.'):t('شيل العلامة من أي صفحة مش عايزها في القائمة.')}</p>
  <ul>{rows.map(r=>{const i=model.top.indexOf(r);return <li key={r.key}>
   <label><input type="checkbox" checked={r.on} disabled={!r.on&&model.top.filter(x=>x.on).length>=view.limits.header} onChange={e=>m.setModel({...model,top:toggle(model.top,i,e.target.checked)})}/><span>{name(r)}</span></label>
   {added.includes(r.href.replace(/^\//,''))&&<em>{t('اتضافت للقائمة')}</em>}
  </li>})}</ul>
  {footerLinks(model).length>0&&<p className="sm-hint">{t('آخر الصفحة:')} {footerLinks(model).map(name).join('، ')}</p>}
  {missing.length>0&&<div className="sm-known sm-follow-offer" role="group" aria-label={t('خلّي آخر الصفحة زي القائمة؟')}>
   <span><b>{t('خلّي آخر الصفحة زي القائمة؟')}</b><small>{tf('{pages} اتضافت للقائمة فوق، بس مش في آخر الصفحة. لو خلّيتها زي القائمة، أي صفحة في القائمة بتظهر تحت كمان.',{pages:missing.map(name).join('، ')})}</small></span>
   <span className="sm-row-btns"><button type="button" className="mz-btn primary" onClick={()=>m.setModel({...model,follows:true})}>{t('خلّيها زي القائمة')}</button>
    <button type="button" className="mz-btn ghost" onClick={()=>setDeclined(true)}>{t('لأ، سيبها')}</button></span>
  </div>}
  <div className="sm-row-btns"><button type="button" className="mz-btn ghost" onClick={onOpen}>{t('رتّب القائمة وآخر الصفحة')}</button>{m.status==='saving'&&<small className="sm-hint">{t('بنحفظ…')}</small>}{m.status==='saved'&&<small className="sm-hint">{t('اتحفظت')}</small>}</div>
 </section>;
}
