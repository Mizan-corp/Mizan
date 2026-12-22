import {useEffect,useMemo,useState} from 'react';
import {SiteApiError,createSitePagesClient} from '../studio/sitePages';
import {createMediaClient} from '../studio/mediaLibrary';
import {syncUILang,useUILang} from '../studio/uiStrings';
import Shell from './Shell';
import Wizard,{PlanList,ReadyBox,reducedMotion,type Blocked} from './Wizard';
import DraftPreview,{resetPreviewSettings} from './DraftPreview';
import {t} from './simpleStrings';
import {chromeRow,pageStatus,planStatus,productsRow,roleTitle,rows} from './plan';
import {switchMode} from './studioMode';
import Publish,{LiveBox,usePublishState} from './Publish';
import {createPublishClient,statusLine} from './publishModel';
import {createSimpleClient,type BuildResult,type ChoiceProduct,type Me,type PlanItem,type ProductSwitches,type Role,type SimplePage,type SimpleState} from './simpleApi';
import './toggle.css';
import './simple.css';

/** The shop's name for the share message, in the language the owner wrote it first. */
function shopName(s:SimpleState):string{
 const n=s.answers?.name,p=s.prefill?.name;
 return n?.ar||n?.en||(typeof p==='string'?p:p?.ar||p?.en||'')||'';
}

const ORDER:Role[]=['home','shop','category','product','cart','checkout','services','track','account','contact','policies'];

/** The Studio for shop owners (ADR-017): the start wizard until the kit has built the site,
    then the site's pages as drafts with a preview. The advanced Studio stays one tap away. */
export default function SimpleStudio({apiBase,initialState}:{apiBase:string;initialState:SimpleState}){
 useUILang();
 const client=useMemo(()=>createSimpleClient({baseUrl:apiBase}),[apiBase]);
 const pagesApi=useMemo(()=>createSitePagesClient({baseUrl:apiBase}),[apiBase]);
 const media=useMemo(()=>createMediaClient({baseUrl:apiBase}),[apiBase]);
 const publishApi=useMemo(()=>createPublishClient({baseUrl:apiBase}),[apiBase]);
 const [state,setState]=useState(initialState);
 const [me,setMe]=useState<Me|null>(null);
 const [switches,setSwitches]=useState<ProductSwitches|null>(null),[switchesDenied,setSwitchesDenied]=useState(false);
 const [products,setProducts]=useState<ChoiceProduct[]>([]),[categories,setCategories]=useState<{id:string;name:string}[]>([]);
 const [view,setView]=useState<'wizard'|'rebuild'|'ready'|'preview'|'publish'>(initialState.built?'ready':'wizard');
 const pub=usePublishState(publishApi,view==='ready'&&!!state.built);
 const [fresh,setFresh]=useState<{plan:PlanItem[];result:BuildResult;ticked:number}|null>(null);
 const [previewId,setPreviewId]=useState<string|null>(null);
 const [lang,setLang]=useState<'ar'|'en'>('ar'),[device,setDevice]=useState<'mobile'|'desktop'>(()=>typeof innerWidth==='number'&&innerWidth>=1024?'desktop':'mobile');

 useEffect(()=>{try{if(!localStorage.getItem('mizan-studio-ui-lang'))syncUILang('ar')}catch{syncUILang('ar')}},[]);
 function loadSwitches(){
  if(state.prefill?.has_inventory===false)return;
  client.switches().then(s=>{setSwitches(s);setSwitchesDenied(false)}).catch(e=>{if(e instanceof SiteApiError&&e.status===403)setSwitchesDenied(true)});
 }
 useEffect(()=>{
  client.me().then(setMe).catch(()=>setMe(null));
  loadSwitches();
  if(state.prefill?.has_inventory!==false)client.choices().then(r=>{setProducts((r.products?.items??[]).slice(0,24));setCategories(r.categories?.items??[])}).catch(()=>{});
 },[]);

 const perms=me?new Set(me.permissions):null;
 const mayProducts=state.can?.products??(perms?perms.has('inventory'):!switchesDenied);
 const mayServices=state.can?.services??(perms?perms.has('helpdesk:manage'):true);
 const blocked:Blocked={
  products:state.prefill?.has_inventory===false?'module':!mayProducts?'permission':'',
  services:!state.prefill?.has_helpdesk?'module':!mayServices?'permission':'',
 };
 const pages=state.pages??[];
 const sitePages=pages.filter(p=>p.status!=='archived');
 const byRole=new Map<Role,SimplePage>();for(const p of sitePages)if(p.role&&!byRole.has(p.role))byRole.set(p.role,p);
 const home=byRole.get('home')??sitePages.find(p=>p.is_home)??null;
 const activity=state.answers?.activity??'';
 const info={products:switches?switches.counts.on_site:null,categories:categories.filter(c=>!/›/.test(c.name)).map(c=>c.name),activity};

 const freshRoles=fresh?[...ORDER.filter(r=>fresh.plan.some(x=>x.role===r)),...fresh.plan.map(x=>x.role).filter(r=>!ORDER.includes(r))]:[];
 const list=fresh
  ?[...rows(freshRoles,r=>{const item=fresh.plan.find(x=>x.role===r);return item?planStatus(item):null},info),...(fresh.result.chrome?[chromeRow(fresh.result.chrome)]:[]),...(fresh.result.products&&fresh.result.products.reason!=='not_requested'?[productsRow(fresh.result.products)]:[])]
  :rows(ORDER.filter(r=>byRole.has(r)),r=>{const p=byRole.get(r);return p?pageStatus(p):null},info);
 const [ticked,setTicked]=useState(0);
 useEffect(()=>{
  if(!fresh||ticked>=list.length)return;
  const timer=setTimeout(()=>setTicked(n=>Math.max(n,fresh.ticked)+1),reducedMotion()?0:110);
  return()=>clearTimeout(timer);
 },[fresh,ticked,list.length]);

 if(view==='wizard'||view==='rebuild')return <Wizard key={view} client={client} media={media} state={state} switches={switches} blocked={blocked}
  products={products} categories={categories} rebuild={view==='rebuild'}
  onState={next=>{setState(next);resetPreviewSettings()}} onSwitches={loadSwitches}
  onBuilt={(result,n)=>{setFresh({plan:result.plan,result,ticked:n});setTicked(n);setView('ready')}}
  onCancel={state.built?()=>setView('ready'):undefined}/>;

 if(view==='publish')return <Publish client={publishApi} initial={pub.state} name={shopName(state)}
  onBack={()=>setView('ready')} onFix={screen=>{setFresh(null);setView(screen==='rebuild'?'rebuild':'wizard')}}
  onPublished={r=>{pub.setState(r);setState(s=>({...s,live:s.live||r.live}))}}/>;

 if(view==='preview'){
  const langs=state.answers?.languages??['ar','en'];
  return <Shell title={t('معاينة موقعك')} sub={t('مسودة: محدش يشوفها غيرك')} progress={null}
   footer={<button type="button" className="mz-btn ghost big" onClick={()=>setView('ready')}>{t('رجوع')}</button>}>
   <div className="sm-tabs" role="tablist" aria-label={t('صفحات موقعك')}>{ORDER.filter(r=>r!=='checkout'&&byRole.has(r)).map(r=>{const p=byRole.get(r)!;return <button key={r} type="button" role="tab" aria-selected={previewId===p.id} className={previewId===p.id?'on':''} onClick={()=>setPreviewId(p.id)}>{roleTitle(r,activity)}</button>})}</div>
   <div className="sm-row-btns sm-view-tools">
    {langs.length>1&&<span className="sm-seg" role="group" aria-label={t('لغة الموقع')}>{langs.map(l=><button key={l} type="button" aria-pressed={lang===l} className={lang===l?'on':''} onClick={()=>setLang(l)}>{l==='ar'?'عربي':'English'}</button>)}</span>}
    <span className="sm-seg" role="group" aria-label={t('الشاشة')}><button type="button" aria-pressed={device==='mobile'} className={device==='mobile'?'on':''} onClick={()=>setDevice('mobile')}>{t('موبايل')}</button><button type="button" aria-pressed={device==='desktop'} className={device==='desktop'?'on':''} onClick={()=>setDevice('desktop')}>{t('كمبيوتر')}</button></span>
   </div>
   <div className={'sm-view sm-view-'+device}><DraftPreview api={pagesApi} pages={pages} pageId={previewId??home?.id??null} lang={langs.includes(lang)?lang:langs[0]} device={device} onOpen={setPreviewId}/></div>
  </Shell>;
 }

 const done=!fresh||ticked>=list.length;
 const ownPages=sitePages.filter(p=>!p.role||p.kit_state==='owner').filter(p=>!fresh||!fresh.plan.some(x=>x.slug===p.slug));
 const firstLang=(state.answers?.languages??['ar'])[0]==='en'?'en':'ar';
 return <Shell title={t('موقعك')} sub={pub.state?statusLine(pub.state):state.live?t('موقعك شغّال'):t('مسودة، لسه مش منشور')} progress={fresh&&!done?ticked/Math.max(1,list.length):null}
  side={home?<DraftPreview api={pagesApi} pages={pages} pageId={home.id} lang={firstLang} device="mobile"/>:undefined}
  sideLabel={t('موقعك وهو بيتعمل، بمنتجاتك الحقيقية')}>
  <h1>{fresh?(done?t('خلصنا'):t('بنجهّز موقعك…')):t('موقعك')}</h1>
  {done&&<>
   {pub.state?.published&&!pub.state.pending.length?<LiveBox state={pub.state}/>:<ReadyBox live={!!state.live}/>}
   <button type="button" className="mz-btn primary big sm-wide" onClick={()=>setView('publish')}>{t('انشر')}</button>
   <button type="button" className="mz-btn ghost big sm-wide" onClick={()=>{setPreviewId(home?.id??null);setLang(firstLang);setView('preview')}}>{t('اتفرّج على موقعك')}</button>
   <p className="sm-hint">{t('تعدّل في الصفحات نفسها من الوضع المتقدّم، وبعدين تنشر من هنا.')} <button type="button" className="sm-textbtn" onClick={()=>switchMode('advanced')}>{t('افتح الوضع المتقدّم')}</button></p>
  </>}
  <PlanList items={list} ticked={fresh?ticked:list.length}/>
  {done&&ownPages.length>0&&<div className="sm-own"><h2>{t('صفحات عملتها بنفسك')}</h2><ul>{ownPages.map(p=><li key={p.id}><span dir="ltr">/{p.slug}</span><small>{p.status==='published'?t('منشورة'):t('مسودة')}</small></li>)}</ul></div>}
  {done&&<div className="sm-row-btns sm-again">
   <button type="button" className="mz-btn ghost" onClick={()=>{setFresh(null);setView('rebuild')}}>{t('حدّث من بياناتي')}</button>
   <button type="button" className="mz-btn ghost" onClick={()=>{setFresh(null);setView('wizard')}}>{t('غيّر إجاباتك')}</button>
  </div>}
  {done&&<p className="sm-hint">{t('«حدّث من بياناتي» بيحدّث الفئات في الصفحات اللي ما عدّلتش فيها. الصفحات اللي عدّلتها بنفسك مش بتتلمس.')}</p>}
 </Shell>;
}
