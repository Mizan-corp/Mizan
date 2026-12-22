import {useEffect,useMemo,useRef,useState,type ReactNode} from 'react';
import TreePreview from '../studio/treerender';
import {SiteApiError} from '../studio/sitePages';
import type {MediaClient} from '../studio/mediaLibrary';
import {useUILang} from '../studio/uiStrings';
import Shell from './Shell';
import ProductPicker from './ProductPicker';
import {t,tf} from './simpleStrings';
import {peekTheme,peekTree} from './peek';
import {colorsFromImage} from './logoColors';
import {roleTitle,rows,wantedRoles,type Row} from './plan';
import {ACTIVITIES,PALETTES,STEPS,buildBody,initialAnswers,paletteColors,sellsFor,stepProblem,type Answers,type LangChoice,type NameStyle,type StepProblem} from './wizardModel';
import type {BuildBody,BuildResult,ChoiceProduct,PlanItem,ProductSwitches,Role,SimpleClient,SimpleState} from './simpleApi';

const CHECK=<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d="M20 6 9 17l-5-5"/></svg>;
const NAME_FONTS:Record<NameStyle,string>={cairo:"'Cairo','IBM Plex Sans Arabic',sans-serif",'plex-arabic':"'IBM Plex Sans Arabic','IBM Plex Sans',sans-serif",exo:"'Exo','IBM Plex Sans Arabic',sans-serif"};
const NAME_LABELS:Record<NameStyle,string>={cairo:'تقيل','plex-arabic':'هادي',exo:'حديث'};
const LOGO_TYPES=['image/png','image/jpeg','image/gif','image/webp'];
const REPLACE_STEP=6,BUILD_STEP=7;

export type Blocked={products:''|'module'|'permission';services:''|'module'|'permission'};
export type WizardProps={
 client:SimpleClient;
 media:MediaClient;
 state:SimpleState;
 switches:ProductSwitches|null;
 blocked:Blocked;
 products:ChoiceProduct[];
 categories:{id:string;name:string}[];
 rebuild?:boolean;
 onState:(next:SimpleState)=>void;
 onSwitches:()=>void;
 onBuilt:(result:BuildResult,ticked:number)=>void;
 onCancel?:()=>void;
};

function Opt({on,title,desc,onClick,extra}:{on:boolean;title:string;desc?:string;onClick:()=>void;extra?:ReactNode}){
 return <button type="button" className={'sm-opt'+(on?' on':'')} aria-pressed={on} onClick={onClick}><span className="sm-dot" aria-hidden/><span className="sm-opt-t"><b>{title}</b>{desc&&<small>{desc}</small>}</span>{extra}</button>;
}
function Toggle({id,on,title,desc,onChange,disabled,note}:{id:string;on:boolean;title:string;desc:ReactNode;onChange:(v:boolean)=>void;disabled?:boolean;note?:string}){
 return <div className={'sm-setrow'+(disabled?' is-off':'')}><label className="sm-setrow-t" htmlFor={id}><b>{title}</b><small>{desc}</small>{note&&<small className="sm-ask">{note}</small>}</label><span className="sm-tgl"><input type="checkbox" role="switch" id={id} checked={on} disabled={disabled} onChange={e=>onChange(e.target.checked)}/><span aria-hidden/></span></div>;
}
export function Known({children}:{children:ReactNode}){return <div className="sm-known">{CHECK}<span>{children}</span></div>}

export function PlanList({items,ticked}:{items:Row[];ticked:number}){
 return <ul className="sm-build">{items.map((r,i)=><li key={r.key} className={(i<ticked?'on':'')+' tone-'+r.tone}><i aria-hidden>{CHECK}</i><span><b>{r.title}</b><small>{r.detail}</small>{i<ticked&&r.status&&<em>{r.status}</em>}</span></li>)}</ul>;
}

export function Peek({answers,products}:{answers:Answers;products:ChoiceProduct[]}){
 const lang=answers.languages==='en'?'en':'ar';
 const theme=useMemo(()=>peekTheme(answers),[answers]);
 const tree=useMemo(()=>peekTree(answers,products,lang),[answers,products,lang]);
 return <div className="preview-frame mobile sm-peek-frame"><TreePreview tree={tree} lang={lang} device="mobile" theme={theme}/></div>;
}

function problemText(p:StepProblem,limit:number):string{
 if(p==='name')return t('اكتب اسم المحل بالعربي أو بالإنجليزي، لحد 80 حرف.');
 if(p==='whatsapp')return t('رقم الواتساب مش مظبوط. اكتبه زي 01012345678 أو بكود الدولة زي ‎+201012345678.');
 if(p==='logo')return t('ارفع صورة الشعار الأول، أو اختار حاجة تانية.');
 if(p==='too_many')return tf('الموقع بيعرض لحد {n} منتج دلوقتي. اختار المنتجات بنفسك من «اختار بنفسك».',{n:limit});
 return '';
}

export default function Wizard(p:WizardProps){
 useUILang();
 const {client,state,switches}=p;
 // «حدّث من بياناتي» re-runs the saved answers and never changes which products are on the site:
 // that is the per-product switch's job once the site exists.
 const [a,setA]=useState<Answers>(()=>{const init=initialAnswers(state,switches);return p.rebuild?{...init,products:{...init.products,selection:'none'}}:init});
 const [step,setStep]=useState(p.rebuild?BUILD_STEP:1);
 const [problem,setProblem]=useState<StepProblem>('');
 const [logoBusy,setLogoBusy]=useState(false),[logoError,setLogoError]=useState('');
 const [picker,setPicker]=useState(false);
 const [owner,setOwner]=useState<PlanItem[]>([]),[ownerChrome,setOwnerChrome]=useState(false);
 const [phase,setPhase]=useState<'idle'|'checking'|'building'|'failed'>('idle');
 const [error,setError]=useState(''),[conflict,setConflict]=useState(false);
 const [ticked,setTicked]=useState(0);
 const tickedRef=useRef(0);tickedRef.current=ticked;
 const fileRef=useRef<HTMLInputElement|null>(null);
 const started=useRef(false);
 const set=(patch:Partial<Answers>)=>{setA(prev=>({...prev,...patch}));setProblem('')};
 const limit=switches?.limit??200;
 const active=switches?.counts.active??state.prefill?.product_count??null;
 const productCount=active??0,categoryCount=state.prefill?.category_count??p.categories.length,serviceCount=state.prefill?.service_count??0;
 // Answers read once the switches arrive: the products record decides what is on the site now.
 const switchesSeen=useRef(!!switches);
 useEffect(()=>{if(switches&&!switchesSeen.current&&!p.rebuild){switchesSeen.current=true;setA(prev=>{const init=initialAnswers(state,switches);return {...prev,products:init.products}})}},[switches,state]);

 const roles=useMemo<Role[]>(()=>wantedRoles(a,categoryCount),[a,categoryCount]);
 const info={products:a.sells.products?(a.products.selection==='all_active'?productCount:(switches?.counts.on_site??null)):0,categories:p.categories.filter(c=>!/›/.test(c.name)).map(c=>c.name),activity:a.activity};
 const listRows=rows(roles,()=>null,info);
 const canProducts=!p.blocked.products,canServices=!p.blocked.services;
 const productsNote=p.blocked.products==='permission'?t('محتاج صلاحية المخزن: اطلب من صاحب المحل.'):p.blocked.products==='module'?t('المخزن مش مفعّل في مساحة العمل دي.'):undefined;
 const servicesNote=p.blocked.services==='permission'?t('محتاج صلاحية الدعم الفني: اطلب من صاحب المحل.'):p.blocked.services==='module'?t('الدعم الفني مش مفعّل في مساحة العمل دي.'):undefined;

 // The build list ticks line by line (the mockup's pace); it stops one short until the server answers.
 useEffect(()=>{
  if(phase!=='building')return;
  const cap=Math.max(0,listRows.length-1);
  if(ticked>=cap)return;
  const timer=setTimeout(()=>setTicked(n=>Math.min(cap,n+1)),reducedMotion()?0:320);
  return()=>clearTimeout(timer);
 },[phase,ticked,listRows.length]);

 useEffect(()=>{if(p.rebuild&&!started.current){started.current=true;void start()}},[]);

 async function uploadLogo(file:File){
  setLogoError('');
  if(!LOGO_TYPES.includes(file.type)){setLogoError(t('الشعار لازم يكون صورة PNG أو JPEG أو GIF أو WebP.'));return}
  if(file.size>5*1024*1024){setLogoError(t('الصورة أكبر من 5 ميجا. اختار صورة أصغر.'));return}
  setLogoBusy(true);
  try{
   const local=URL.createObjectURL(file);
   const [item,colors]=await Promise.all([p.media.upload(file),colorsFromImage(local)]);
   URL.revokeObjectURL(local);
   setA(prev=>({...prev,logo:'upload',logoUrl:item.url,logoColors:colors,palette:colors?'logo':prev.palette==='logo'?'brick':prev.palette}));
  }catch{setLogoError(t('مقدرناش نرفع الصورة. جرّب تاني.'))}
  finally{setLogoBusy(false)}
 }

 function body(token?:string):BuildBody{
  const b=buildBody(a,token??state.state_token??'',switches?.consent_version);
  if(p.rebuild&&b.products){
   // A re-run keeps the products and their display exactly as the switches have them now.
   if(!switches)delete b.products;
   else b.products={...b.products,selection:'none',show_prices:switches.show_prices,show_images:switches.show_images,currency:switches.show_prices?(switches.currency||'EGP'):null};
  }
  return b;
 }

 async function start(){
  setError('');setConflict(false);setPhase('checking');setTicked(0);
  setStep(BUILD_STEP);
  try{
   const preview=await client.preview(body());
   const mine=preview.plan.filter(x=>x.action==='keep'&&x.reason==='owner_page');
   const ownChrome=preview.chrome?.action==='keep'&&preview.chrome.reason==='owner_settings';
   if((mine.length||ownChrome)&&!p.rebuild){setOwner(mine);setOwnerChrome(ownChrome);setPhase('idle');setStep(REPLACE_STEP);return}
   await run(body());
  }catch(e){fail(e)}
 }
 async function run(b:BuildBody){
  setPhase('building');setTicked(0);
  try{
   const result=await client.build(b);
   const next=await client.state().catch(()=>null);
   if(next)p.onState(next);
   p.onSwitches();
   p.onBuilt(result,tickedRef.current);
  }catch(e){fail(e)}
 }
 function fail(e:unknown){
  setPhase('failed');
  if(e instanceof SiteApiError&&e.status===409){setConflict(true);setError(t('الموقع اتغيّر من مكان تاني. افتح تاني عشان تشوف آخر نسخة.'));return}
  if(e instanceof SiteApiError&&e.status===422&&a.sells.products&&a.products.selection==='all_active'&&productCount>limit){setError(problemText('too_many',limit));return}
  if(e instanceof SiteApiError&&e.status===403){setError(t('الحساب ده مش من حقه يعمل الموقع. اطلب من صاحب المحل.'));return}
  setError(t('مقدرناش نعمل الموقع. مفيش حاجة اتغيّرت، جرّب تاني.'));
 }
 async function reopen(){
  try{const next=await client.state();p.onState(next);setError('');setConflict(false);setPhase('idle');setStep(5)}catch{setError(t('مقدرناش نفتح الموقع. جرّب تاني.'))}
 }

 function flipReplace(key:string,on:boolean){set({replace:on?[...a.replace.filter(k=>k!==key),key]:a.replace.filter(k=>k!==key)})}
 function next(){
  const issue=stepProblem(step,a,active,limit);
  if(issue){setProblem(issue);return}
  if(step<STEPS){setStep(step+1);scrollTo?.(0,0);return}
  void start();
 }
 function back(){setProblem('');if(step===REPLACE_STEP){setStep(STEPS);return}if(step>1)setStep(step-1)}

 const nameAr=a.nameAr.trim()||a.nameEn.trim();
 const colors=paletteColors(a.palette,a.logoColors);
 const titles=['',t('اسم المحل'),t('الشعار'),t('الألوان'),t('بتبيع إيه؟'),t('اللغات')];
 const peekNote=<><div className="sm-peek"><Peek answers={a} products={p.products}/></div><p className="sm-peek-cap">{t('كده هيبان أول الموقع على الموبايل.')}</p></>;
 let main:ReactNode=null;

 if(step===1){
  const prefilled=!!(state.prefill?.name||state.prefill?.phone)&&!state.built;
  main=<>
   <h1>{t('اسم محلك إيه؟')}</h1>
   <p className="sm-lead">{t('الاسم ده هيظهر فوق كل صفحة. تقدر تغيّره بعدين.')}</p>
   <label className="sm-field"><span>{t('بالعربي')}</span><input className="sm-inp" dir="rtl" lang="ar" value={a.nameAr} maxLength={80} onChange={e=>set({nameAr:e.target.value})} autoComplete="organization"/></label>
   <label className="sm-field"><span>{t('بالإنجليزي')} <small>{t('لو هتعمل الموقع بالإنجليزي كمان')}</small></span><input className="sm-inp" dir="ltr" lang="en" value={a.nameEn} maxLength={80} onChange={e=>set({nameEn:e.target.value})}/></label>
   <label className="sm-field"><span>{t('رقم الواتساب اللي العملاء يكلموك عليه')}</span><input className="sm-inp" dir="ltr" inputMode="tel" value={a.whatsapp} maxLength={24} onChange={e=>set({whatsapp:e.target.value})} autoComplete="tel"/></label>
   {prefilled&&<Known>{t('الرقم والاسم جايين من بيانات المحل في ميزان. مش محتاج تكتبهم تاني.')}</Known>}
  </>;
 }else if(step===2){
  main=<>
   <h1>{t('عندك شعار؟')}</h1>
   <div className="sm-opts">
    <Opt on={a.logo==='upload'} title={t('عندي شعار: ارفعه')} desc={logoBusy?t('بنرفع الصورة…'):t('صورة من موبايلك أو من فيسبوك')} onClick={()=>{if(a.logoUrl)set({logo:'upload',palette:a.logoColors?'logo':a.palette});else fileRef.current?.click()}} extra={a.logo==='upload'&&a.logoUrl?<img className="sm-logo-thumb" src={a.logoUrl} alt=""/>:null}/>
    {a.logo==='upload'&&<button type="button" className="sm-textbtn" onClick={()=>fileRef.current?.click()} disabled={logoBusy}>{a.logoUrl?t('غيّر الصورة'):t('اختار صورة')}</button>}
    <input ref={fileRef} type="file" accept={LOGO_TYPES.join(',')} hidden onChange={e=>{const f=e.target.files?.[0];e.target.value='';if(f){set({logo:'upload'});void uploadLogo(f)}}}/>
    {logoError&&<p className="sm-err" role="alert">{logoError}</p>}
    <Opt on={a.logo==='name'} title={t('اعمل لي واحد من اسم المحل')} desc={t('3 أشكال بسيطة، تختار منهم')} onClick={()=>set({logo:'name',palette:a.palette==='logo'?'brick':a.palette})}/>
    {a.logo==='name'&&<div className="sm-words" role="group" aria-label={t('شكل الاسم')}>{(['cairo','plex-arabic','exo'] as NameStyle[]).map(s=><button key={s} type="button" aria-pressed={a.logoStyle===s} className={a.logoStyle===s?'on':''} onClick={()=>set({logoStyle:s})}><span style={{fontFamily:NAME_FONTS[s],color:colors.primary}}>{nameAr||t('اسم المحل')}</span>{a.nameEn.trim()&&a.languages!=='ar'&&<span className="sm-word-en" style={{fontFamily:NAME_FONTS[s],color:colors.dark}} dir="ltr">{a.nameEn.trim()}</span>}<small>{t(NAME_LABELS[s])}</small></button>)}</div>}
    <Opt on={a.logo==='none'} title={t('من غير شعار دلوقتي')} desc={t('الاسم مكتوب بخط واضح مكانه')} onClick={()=>set({logo:'none',palette:a.palette==='logo'?'brick':a.palette})}/>
   </div>
   {peekNote}
  </>;
 }else if(step===3){
  main=<>
   <h1>{t('اختار ألوان موقعك')}</h1>
   <p className="sm-lead">{t('اللون الأول للزراير، والتاني للخلفيات الغامقة.')}</p>
   {a.logo==='upload'&&a.logoColors&&<Opt on={a.palette==='logo'} title={t('من ألوان شعارك')} desc={t('أخدناها من الشعار اللي رفعته')} onClick={()=>set({palette:'logo'})} extra={<span className="sm-pal-sw" aria-hidden><i style={{background:a.logoColors.primary}}/><i style={{background:a.logoColors.dark}}/><i style={{background:a.logoColors.card}}/></span>}/>}
   <div className="sm-field"><span>{a.logo==='upload'&&a.logoColors?t('أو واحدة من دول'):t('اختار واحدة من دول')}</span>
    <div className="sm-pals">{PALETTES.map(x=><button key={x.id} type="button" aria-pressed={a.palette===x.id} className={'sm-pal'+(a.palette===x.id?' on':'')} onClick={()=>set({palette:x.id})}><span aria-hidden><i style={{background:x.p}}/><i style={{background:x.d}}/><i style={{background:x.s}}/></span><small>{t(x.ar)}</small></button>)}</div>
   </div>
   {peekNote}
  </>;
 }else if(step===4){
  const onSite=switches?.counts.on_site??0;
  const noPhoto=switches?.counts.no_photo??0;
  main=<>
   <h1>{t('هتعرض إيه على الموقع؟')}</h1>
   <label className="sm-field"><span>{t('نشاطك في ميزان')}</span>
    <select className="sm-inp" value={a.activity} onChange={e=>{const act=e.target.value;set({activity:act,sells:sellsFor(act,{products:canProducts&&productCount>0,services:canServices&&serviceCount>0})})}}>{ACTIVITIES.map(x=><option key={x.id} value={x.id}>{t(x.ar)}</option>)}</select>
   </label>
   <div className="sm-panel">
    <Toggle id="sm-products" on={a.sells.products} title={t('المنتجات')} disabled={!canProducts} note={productsNote}
     desc={productCount?tf('{n} منتج في {m} فئات، من المخزن بأسعارها وصورها',{n:productCount,m:categoryCount}):t('لسه مفيش منتجات في المخزن. ضيفها هناك وهتظهر هنا.')}
     onChange={v=>set({sells:{...a.sells,products:v}})}/>
    {a.sells.products&&canProducts&&<div className="sm-sub">
     {onSite>0&&<div className="sm-opts sm-opts-tight">
      <Opt on={a.products.selection==='none'} title={tf('سيب اللي في الموقع زي ما هو ({n} منتج)',{n:onSite})} onClick={()=>set({products:{...a.products,selection:'none'}})}/>
      <Opt on={a.products.selection==='all_active'} title={tf('اعرض كل منتجاتي اللي في المخزن دلوقتي ({n})',{n:productCount})} onClick={()=>set({products:{...a.products,selection:'all_active'}})}/>
     </div>}
     <Toggle id="sm-prices" on={a.products.showPrices} title={t('اعرض الأسعار')} desc={t('سعر البيع من المخزن، وبيتحدّث لوحده')} onChange={v=>set({products:{...a.products,showPrices:v}})}/>
     <Toggle id="sm-images" on={a.products.showImages} title={t('اعرض الصور')} desc={noPhoto?tf('صور المنتجات اللي رفعتها في المخزن. {n} منتج لسه من غير صورة.',{n:noPhoto}):t('صور المنتجات اللي رفعتها في المخزن')} onChange={v=>set({products:{...a.products,showImages:v}})}/>
     <p className="sm-consent"><b>{t('يظهر في الموقع.')}</b> {t('المنتج بيظهر في صفحات موقعك: في قوايم المنتجات، وفي صفحة فئته، وفي صفحته على عنوانه، باسمه ووصفه ولو متوفر ولا لأ. السعر والصورة بيظهروا لو «اعرض الأسعار» و«اعرض الصور» شغالين. اقفله والمنتج يختفي من الموقع ويفضل يتباع عادي في الكاشير.')}</p>
     <p className="sm-hint">{t('المنتجات اللي هتضيفها بعدين بتظهر لما تشغّل «يظهر في الموقع» في صفحتها في المخزن.')} <button type="button" className="sm-textbtn" onClick={()=>setPicker(true)} disabled={!switches}>{t('اختار بنفسك')}</button></p>
    </div>}
    <Toggle id="sm-services" on={a.sells.services} disabled={!canServices} note={servicesNote}
     title={a.activity==='healthcare'?t('الخدمات وطلب ميعاد'):t('الخدمات وطلب خدمة')}
     desc={serviceCount?tf('{n} خدمة من الدعم الفني. الطلبات بتوصلك هناك.',{n:serviceCount}):t('الخدمات من الدعم الفني. الطلبات بتوصلك هناك.')}
     onChange={v=>set({sells:{...a.sells,services:v}})}/>
    <Toggle id="sm-track" on={a.sells.track} title={t('تتبع الصيانة بالكود')} desc={t('العميل يكتب الكود ورقمه ويعرف جهازه وصل لفين')} onChange={v=>set({sells:{...a.sells,track:v}})}/>
    <Toggle id="sm-accounts" on={a.sells.accounts} title={t('حساب للعميل')} desc={t('طلباتي وعناويني ومحفوظاتي، بكود على الموبايل')} onChange={v=>set({sells:{...a.sells,accounts:v}})}/>
   </div>
   <p className="sm-hint">{t('طلبات الموقع بتوصلك في ميزان › الموقع › الطلبات، وطلبات الخدمة في الدعم الفني.')}</p>
  </>;
 }else if(step===5){
  const pick=(v:LangChoice)=>set({languages:v});
  main=<>
   <h1>{t('الموقع هيبقى بأنهي لغة؟')}</h1>
   <div className="sm-opts">
    <Opt on={a.languages==='both'} title={t('عربي وإنجليزي')} desc={t('العميل يقلب بينهم بزرار فوق')} onClick={()=>pick('both')}/>
    <Opt on={a.languages==='ar'} title={t('عربي بس')} onClick={()=>pick('ar')}/>
    <Opt on={a.languages==='en'} title={t('إنجليزي بس')} onClick={()=>pick('en')}/>
   </div>
   {a.languages==='both'&&<Known>{t('مش لازم تخلّص الإنجليزي دلوقتي. الموقع بيتعمل باللغتين، وأي كلام لسه مش مترجم بيظهر بالعربي.')}</Known>}
   <p className="sm-hint">{t('أسماء المنتجات بالإنجليزي جاية من المخزن لو مكتوبة هناك.')}</p>
  </>;
 }else if(step===REPLACE_STEP){
  main=<>
   <h1>{t('عندك صفحات عملتها بنفسك')}</h1>
   <p className="sm-lead">{t('الصفحات دي ليها نفس العناوين. هنسيبها زي ما هي، إلا لو اخترت تبدّلها بالجديدة. النسخة القديمة بتتحفظ، والموقع اللي الناس شايفاه مش بيتغيّر لحد ما تنشر.')}</p>
   <div className="sm-panel">
    {owner.map(x=><Toggle key={x.role} id={'sm-rep-'+x.role} on={a.replace.includes(x.role)} title={roleTitle(x.role,a.activity)} desc={<><span dir="ltr">/{x.slug}</span> · {t('استبدلها بالجديدة')}</>} onChange={v=>flipReplace(x.role,v)}/>)}
    {ownerChrome&&<Toggle id="sm-rep-chrome" on={a.replace.includes('chrome')} title={t('الألوان والشعار والقائمة')} desc={<>{t('إنت عاملها بنفسك')} · {t('استبدلها بالجديدة')}</>} onChange={v=>flipReplace('chrome',v)}/>}
   </div>
   <p className="sm-hint">{t('شغّل «استبدلها بالجديدة» جنب أي صفحة عايز الموقع الجديد ياخد مكانها.')}</p>
  </>;
 }else{
  main=<>
   <h1>{phase==='failed'?t('موقعك لسه ما اتعملش'):t('بنجهّز موقعك…')}</h1>
   {error&&<div className="sm-err-box" role="alert"><p>{error}</p><div className="sm-row-btns">{conflict?<button type="button" className="mz-btn primary" onClick={reopen}>{t('افتح تاني')}</button>:<button type="button" className="mz-btn primary" onClick={()=>void start()}>{t('جرّب تاني')}</button>}{!p.rebuild&&<button type="button" className="mz-btn ghost" onClick={()=>{setPhase('idle');setError('');setStep(5)}}>{t('رجوع')}</button>}{p.rebuild&&p.onCancel&&<button type="button" className="mz-btn ghost" onClick={p.onCancel}>{t('رجوع')}</button>}</div></div>}
   {phase!=='failed'&&<PlanList items={listRows} ticked={ticked}/>}
  </>;
 }

 const wizardStep=step<=STEPS;
 const footer=wizardStep||step===REPLACE_STEP?<>
  {step>1&&<button type="button" className="mz-btn ghost big" onClick={back}>{t('رجوع')}</button>}
  {step===1&&state.built&&p.onCancel&&<button type="button" className="mz-btn ghost big" onClick={p.onCancel}>{t('رجوع')}</button>}
  <button type="button" className="mz-btn primary big sm-pri" onClick={()=>step===REPLACE_STEP?void run(body()):next()} disabled={logoBusy}>{step<STEPS?t('التالي'):t('اعمل الموقع')}</button>
 </>:undefined;
 const title=wizardStep?titles[step]:step===REPLACE_STEP?t('صفحاتك الحالية'):t('موقعك');
 const sub=wizardStep?tf('خطوة {n} من {m} · حوالي دقيقتين',{n:step,m:STEPS}):step===REPLACE_STEP?t('قبل ما نعمل الموقع'):t('بنجهّز الصفحات');
 return <Shell title={title} sub={sub} progress={wizardStep?step/STEPS:1} footer={footer}
  side={<Peek answers={a} products={p.products}/>}
  sideLabel={t('موقعك وهو بيتعمل، بمنتجاتك الحقيقية')}>
  {main}
  {problem&&<p className="sm-err" role="alert">{problemText(problem,limit)}</p>}
  {picker&&switches&&<ProductPicker client={client} switches={switches} onClose={()=>{setPicker(false);set({products:{...a.products,selection:'none'}});p.onSwitches()}}/>}
 </Shell>;
}

export function reducedMotion():boolean{return typeof matchMedia==='function'&&matchMedia('(prefers-reduced-motion: reduce)').matches}

export function ReadyBox({live}:{live:boolean}){
 return <div className="sm-ready" role="status"><b>{live?t('صفحاتك الجديدة جاهزة كمسودات'):t('موقعك جاهز، ولسه مش منشور')}</b><span>{live?t('موقعك الشغّال زي ما هو لحد ما تنشر الصفحات الجديدة.'):t('محدش يشوفه غيرك لحد ما تنشره.')}</span></div>;
}
