import {useEffect,useMemo,useState} from 'react';
import {SiteApiError,createSitePagesClient} from '../studio/sitePages';
import {createMediaClient} from '../studio/mediaLibrary';
import {syncUILang,useUILang} from '../studio/uiStrings';
import Shell,{ShellActions} from './Shell';
import Wizard,{MARKS,PlanList,ReadyBox,reducedMotion,type Blocked} from './Wizard';
import DraftPreview from './DraftPreview';
import Editor from './edit/Editor';
import {simpleDefaultLang,t} from './simpleStrings';
import {chromeRow,madeDrafts,pageName,pageRank,pageRows,planRows,productsRow,roleTitle,type PageNames} from './plan';
import {switchMode} from './studioMode';
import Publish,{LiveBox,usePublishState,type SimpleFix} from './Publish';
import Menu,{MenuSummary} from './Menu';
import {ShopSummary} from './Shop';
import {DeliverySummary} from './Delivery';
import {createDeliveryClient} from './deliveryModel';
import Tour from './Tour';
import Translate from './Translate';
import Today,{TodayCard,useTodayCounts} from './Today';
import {createTodayClient,newTotal} from './todayModel';
import ProductPicker from './ProductPicker';
import {createMenuClient} from './menuModel';
import type {ThemeSpec} from '../studio/treerender';
import {changeCount,createPublishClient,statusLine} from './publishModel';
import {createSimpleClient,type BuildResult,type ChoiceProduct,type Me,type PlanItem,type ProductSwitches,type SimpleState} from './simpleApi';
import type {SiteLook} from './wizardModel';
import './toggle.css';
import './simple.css';

const ARABIC=/[\u0600-\u06FF]/;

/** The shop's name for the share message, in the language the owner wrote it first. */
function shopName(s:SimpleState):string{
 const n=s.answers?.name,p=s.prefill?.name;
 return n?.ar||n?.en||(typeof p==='string'?p:p?.ar||p?.en||'')||'';
}

/** The shop's name in each language, for messages to customers in theirs. */
function shopNames(s:SimpleState):{ar?:string;en?:string}{
 const n=s.answers?.name,p=s.prefill?.name;
 const fallback=typeof p==='string'?p:p?.ar||p?.en||'';
 return {ar:n?.ar||(ARABIC.test(fallback)?fallback:'')||n?.en||fallback,en:n?.en||n?.ar||fallback};
}

/** Whether the site (or, before it exists, the shop) speaks Arabic first. */
export function siteArabicFirst(state:SimpleState):boolean{
 const langs=state.answers?.languages;
 if(langs&&langs.length)return langs[0]==='ar';
 const name=state.prefill?.name;
 return typeof name==='string'?ARABIC.test(name):!!(name&&typeof name==='object'&&name.ar);
}

/** The Studio for shop owners (ADR-017): the start wizard until the kit has built the site,
    then the site's pages with a preview. The advanced Studio stays one tap away. */
export default function SimpleStudio({apiBase,initialState}:{apiBase:string;initialState:SimpleState}){
 const uiLang=useUILang();
 const client=useMemo(()=>createSimpleClient({baseUrl:apiBase}),[apiBase]);
 const pagesApi=useMemo(()=>createSitePagesClient({baseUrl:apiBase}),[apiBase]);
 const media=useMemo(()=>createMediaClient({baseUrl:apiBase}),[apiBase]);
 const publishApi=useMemo(()=>createPublishClient({baseUrl:apiBase}),[apiBase]);
 const deliveryApi=useMemo(()=>createDeliveryClient({baseUrl:apiBase}),[apiBase]);
 const menuApi=useMemo(()=>createMenuClient({baseUrl:apiBase}),[apiBase]);
 const todayApi=useMemo(()=>createTodayClient({baseUrl:apiBase}),[apiBase]);
 const [state,setState]=useState(initialState);
 const [me,setMe]=useState<Me|null>(null);
 const [switches,setSwitches]=useState<ProductSwitches|null>(null),[switchesDenied,setSwitchesDenied]=useState(false);
 const [products,setProducts]=useState<ChoiceProduct[]>([]),[categories,setCategories]=useState<{id:string;name:string}[]>([]);
 // The site as it is: its settings (name, logo, colours) and every page's own title.
 const [site,setSite]=useState<SiteLook|null|undefined>(undefined),[names,setNames]=useState<PageNames|undefined>(undefined);
 // `?view=publish` comes back from a fix made in the advanced Studio straight to the checklist;
 // `?view=today` opens what the site brought in.
 const [view,setView]=useState<'wizard'|'rebuild'|'ready'|'preview'|'publish'|'edit'|'menu'|'translate'|'today'>(()=>{
  if(!initialState.built)return 'wizard';
  const asked=typeof location!=='undefined'?new URLSearchParams(location.search).get('view'):null;
  return asked==='publish'||asked==='today'?asked:'ready';
 });
 // Where «اللي وصلك من موقعك» goes back to: the editor when it was opened from its bar.
 const [todayFrom,setTodayFrom]=useState<'ready'|'edit'>('ready');
 const [editPage,setEditPage]=useState<string|null>(null);
 // «اعمل جولة»: the step that opens the shop card's sheet, the editor's products screen, a fresh tick.
 const [shopOpen,setShopOpen]=useState(0),[editScreen,setEditScreen]=useState<'page'|'products'>('page'),[tourKey,setTourKey]=useState(0);
 // A screen opened from the checklist goes back to it; a product list opens over it.
 const [back,setBack]=useState<'publish'|null>(null);
 const [picker,setPicker]=useState<'all'|'off'|'no_photo'|null>(null),[pubKey,setPubKey]=useState(0);
 const pub=usePublishState(publishApi,view==='ready'&&!!state.built);
 const today=useTodayCounts(todayApi,(view==='ready'||view==='edit')&&!!state.built);
 const [fresh,setFresh]=useState<{plan:PlanItem[];result:BuildResult;ticked:number}|null>(null);
 const [previewId,setPreviewId]=useState<string|null>(null);
 const [lang,setLang]=useState<'ar'|'en'>('ar'),[device,setDevice]=useState<'mobile'|'desktop'>(()=>typeof innerWidth==='number'&&innerWidth>=1024?'desktop':'mobile');

 // Arabic for an Arabic shop or an Arabic browser, unless the owner picked a language here.
 useEffect(()=>{syncUILang(simpleDefaultLang(siteArabicFirst(initialState)))},[]);
 function loadSwitches(){
  if(state.prefill?.has_inventory===false)return;
  client.switches().then(s=>{setSwitches(s);setSwitchesDenied(false)}).catch(e=>{if(e instanceof SiteApiError&&e.status===403)setSwitchesDenied(true)});
 }
 function loadNames(){
  pagesApi.listPages().then(r=>setNames(new Map(r.items.map(p=>[p.slug,p.titles??{}])))).catch(()=>setNames(new Map()));
 }
 useEffect(()=>{
  client.me().then(setMe).catch(()=>setMe(null));
  loadSwitches();
  loadNames();
  pagesApi.getSettings().then(r=>setSite((r.value&&Object.keys(r.value).length?r.value:r.resolved??null) as SiteLook|null)).catch(()=>setSite(null));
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
 const home=sitePages.find(p=>p.is_home)??sitePages.find(p=>p.role==='home')??null;
 const activity=state.answers?.activity??'';
 const info={products:switches?switches.counts.on_site:null,categories:categories.filter(c=>!/›/.test(c.name)).map(c=>c.name),activity};
 const nameMap=names??new Map();
 const list=fresh
  ?[...planRows(fresh.plan,nameMap,info),...(fresh.result.chrome?[chromeRow(fresh.result.chrome)]:[]),...(fresh.result.products&&fresh.result.products.reason!=='not_requested'?[productsRow(fresh.result.products)]:[])]
  :pageRows(sitePages,nameMap,info);
 const [ticked,setTicked]=useState(0);
 useEffect(()=>{
  if(!fresh||ticked>=list.length)return;
  const timer=setTimeout(()=>setTicked(n=>Math.max(n,fresh.ticked)+1),reducedMotion()?0:110);
  return()=>clearTimeout(timer);
 },[fresh,ticked,list.length]);
 const actions=useMemo(()=>({optOut:()=>client.optIn(false)}),[client]);

 if(site===undefined||names===undefined)return <ShellActions.Provider value={actions}><Shell title={t('موقعك')} progress={null}><p className="sm-hint" role="status">{t('بنجهّز…')}</p></Shell></ShellActions.Provider>;

 if(view==='wizard'||view==='rebuild')return <ShellActions.Provider value={actions}><Wizard key={view} client={client} media={media} state={state} switches={switches} blocked={blocked}
  products={products} categories={categories} site={site} names={nameMap} rebuild={view==='rebuild'}
  onState={next=>{setState(next);loadNames()}} onSwitches={loadSwitches}
  onBuilt={(result,n)=>{setFresh({plan:result.plan,result,ticked:n});setTicked(n);setView('ready');scrollTo?.(0,0)}}
  onCancel={state.built?()=>{setView(back??'ready');setBack(null)}:undefined}/></ShellActions.Provider>;

 const backTo=()=>{setView(back??'ready');setBack(null)};
 const backLabel=back==='publish'?t('رجوع لقبل ما تنشر'):t('رجوع لموقعك');
 if(view==='menu')return <ShellActions.Provider value={actions}><Menu client={menuApi} media={media} theme={(site??undefined) as ThemeSpec|undefined} onBack={backTo} backLabel={backLabel}/></ShellActions.Provider>;
 if(view==='translate')return <ShellActions.Provider value={actions}><Translate client={menuApi} onBack={backTo} backLabel={backLabel}/></ShellActions.Provider>;

 if(view==='publish')return <ShellActions.Provider value={actions}><Publish client={publishApi} initial={pub.state} name={shopName(state)}
  key={pubKey} onBack={()=>setView('ready')} onFix={(fix:SimpleFix)=>{
   if(fix.screen==='products'){setPicker(fix.filter);return}
   setBack('publish');setFresh(null);setView(fix.screen==='answers'?'wizard':fix.screen);scrollTo?.(0,0);
  }}
  onPublished={r=>{pub.setState(r);setState(s=>({...s,live:s.live||r.live}));client.state().then(setState).catch(()=>{})}}
  onToday={()=>{setTodayFrom('ready');setView('today');scrollTo?.(0,0)}}/>
  {picker&&switches&&<ProductPicker client={client} switches={switches} initialFilter={picker} closeLabel={t('رجوع لقبل ما تنشر')} onClose={()=>{setPicker(null);loadSwitches();setPubKey(k=>k+1)}}/>}</ShellActions.Provider>;

 // The on-page editor (Phase 4): the site's real pages, tap to change.
 if(view==='edit')return <Editor apiBase={apiBase} state={state} names={nameMap} initialPageId={editPage} initialScreen={editScreen}
  onBack={()=>{setView('ready');loadNames();client.state().then(setState).catch(()=>{});scrollTo?.(0,0)}}
  onPublish={()=>{setView('publish');client.state().then(setState).catch(()=>{});scrollTo?.(0,0)}}
  todayNew={newTotal(today.counts)} onToday={today.counts?()=>{setTodayFrom('edit');setView('today');scrollTo?.(0,0)}:undefined}/>;

 if(view==='today')return <ShellActions.Provider value={actions}><Today client={todayApi} shop={shopNames(state)} arabic={siteArabicFirst(state)}
  onPublish={()=>{setView('publish');scrollTo?.(0,0)}}
  backLabel={todayFrom==='edit'?t('ارجع للتعديل'):t('ارجع لموقعك')}
  onBack={()=>{setView(todayFrom);today.load();scrollTo?.(0,0)}}/></ShellActions.Provider>;

 if(view==='preview'){
  const langs=state.answers?.languages??['ar','en'];
  const shown=sitePages.find(p=>p.id===(previewId??home?.id))??null;
  // Say plainly what the owner is looking at: what visitors see, or a draft only they see.
  const what=!shown?'':shown.status==='published'?(shown.has_draft?t('منشورة، وده التعديل اللي لسه مش منشور'):t('منشورة: ده اللي الناس شايفاه')):t('مسودة: محدش يشوفها غيرك');
  const ordered=[...sitePages].sort((a,b)=>pageRank(a)-pageRank(b));
  return <ShellActions.Provider value={actions}><Shell title={t('معاينة موقعك')} sub={what} progress={null}
   footer={<button type="button" className="mz-btn ghost big" onClick={()=>setView('ready')}>{t('رجوع')}</button>}>
   <div className="sm-tabs" role="tablist" aria-label={t('صفحات موقعك')}>{ordered.map(p=><button key={p.id} type="button" role="tab" aria-selected={shown?.id===p.id} className={shown?.id===p.id?'on':''} onClick={()=>setPreviewId(p.id)}>{pageName(nameMap.get(p.slug),uiLang)||(p.role?roleTitle(p.role,activity):'/'+p.slug)}</button>)}</div>
   <div className="sm-row-btns sm-view-tools">
    {langs.length>1&&<span className="sm-seg" role="group" aria-label={t('لغة الموقع')}>{langs.map(l=><button key={l} type="button" aria-pressed={lang===l} className={lang===l?'on':''} onClick={()=>setLang(l)}>{l==='ar'?'عربي':'English'}</button>)}</span>}
    <span className="sm-seg" role="group" aria-label={t('الشاشة')}><button type="button" aria-pressed={device==='mobile'} className={device==='mobile'?'on':''} onClick={()=>setDevice('mobile')}>{t('موبايل')}</button><button type="button" aria-pressed={device==='desktop'} className={device==='desktop'?'on':''} onClick={()=>setDevice('desktop')}>{t('كمبيوتر')}</button></span>
    {shown&&<span className={'sm-state '+(shown.status==='published'&&!shown.has_draft?'is-live':'is-draft')}>{shown.status==='published'?t('منشورة'):t('مسودة')}</span>}
   </div>
   <div className={'sm-view sm-view-'+device}><DraftPreview client={client} pages={pages} pageId={shown?.id??null} lang={langs.includes(lang)?lang:langs[0]} device={device} onOpen={setPreviewId}/></div>
  </Shell></ShellActions.Provider>;
 }

 const done=!fresh||ticked>=list.length;
 const firstLang=(state.answers?.languages??['ar'])[0]==='en'?'en':'ar';
 return <ShellActions.Provider value={actions}><Shell title={t('موقعك')} sub={pub.state?statusLine(pub.state):state.live?t('موقعك شغّال'):t('مسودة، لسه مش منشور')} progress={fresh&&!done?ticked/Math.max(1,list.length):null}
  side={home?<DraftPreview client={client} pages={pages} pageId={home.id} lang={firstLang} device="mobile"/>:undefined}
  sideLabel={t('موقعك وهو بيتعمل، بمنتجاتك الحقيقية')}>
  <h1>{fresh?(done?t('خلصنا'):t('بنجهّز موقعك…')):t('موقعك')}</h1>
  {done&&<>
   {pub.state?.published&&!changeCount(pub.state)?<LiveBox state={pub.state}/>:<ReadyBox live={!!state.live} made={!fresh||madeDrafts(fresh.plan,fresh.result.chrome)}/>}
   {state.built&&<Tour key={tourKey} menu={menuApi} switches={switches} hasInventory={state.prefill?.has_inventory!==false&&!switchesDenied} publish={pub.state} live={!!state.live} name={shopName(state)}
    onStep={step=>{
     if(step==='shop'||step==='logo')setShopOpen(n=>n+1);
     else if(step==='products'&&home){setEditPage(home.id);setEditScreen('products');setView('edit');scrollTo?.(0,0)}
     else if(step==='publish')setView('publish');
    }}/>}
   {(state.live||newTotal(today.counts)>0)&&<TodayCard counts={today.counts} onOpen={()=>{setTodayFrom('ready');setView('today');scrollTo?.(0,0)}}/>}
   <button type="button" className="mz-btn primary big sm-wide" onClick={()=>setView('publish')}>{t('انشر')}</button>
   {home&&<button type="button" className="mz-btn ghost big sm-wide ed-entry" onClick={()=>{setEditPage(home.id);setEditScreen('page');setView('edit');scrollTo?.(0,0)}}>{t('عدّل موقعك')}</button>}
   <p className="sm-hint">{t('دوس على أي كلام أو صورة أو منتج في موقعك وغيّره، وكل حاجة بتتحفظ لوحدها.')}</p>
   <button type="button" className="mz-btn ghost big sm-wide" onClick={()=>{setPreviewId(home?.id??null);setLang(firstLang);setView('preview')}}>{t('اتفرّج على موقعك')}</button>
   <p className="sm-hint">{t('الحاجات الكبيرة (الطبقات والأعمدة والحركة) من الوضع المتقدّم.')} <button type="button" className="sm-textbtn" onClick={()=>switchMode('advanced')}>{t('افتح الوضع المتقدّم')}</button></p>
   {state.built&&<ShopSummary client={menuApi} media={media} theme={(site??undefined) as ThemeSpec|undefined} openSignal={shopOpen} onSaved={()=>{setTourKey(k=>k+1);void pub.load()}}/>}
   {state.built&&state.answers?.sells?.products&&<DeliverySummary client={deliveryApi}/>}
   {state.built&&<MenuSummary client={menuApi} added={(fresh?.result.chrome?.menu_added??[]).map(a=>a.slug)} onOpen={()=>{setBack(null);setView('menu');scrollTo?.(0,0)}}/>}
  </>}
  {done&&<ul className="sm-legend" aria-label={t('العلامات')}>{([['new',t('جديدة')],['updated',t('اتحدّثت')],['same',t('جاهزة، زي ما هي')],['kept',t('صفحتك، ما اتلمستش')]] as const).map(([k,label])=><li key={k} className={'kind-'+k}><i aria-hidden>{MARKS[k]}</i>{label}</li>)}</ul>}
  <h2 className="sm-list-title">{t('صفحات موقعك')}</h2>
  <PlanList items={list} ticked={fresh?ticked:list.length}/>
  {done&&<div className="sm-row-btns sm-again">
   <button type="button" className="mz-btn ghost" onClick={()=>{setFresh(null);setView('rebuild')}}>{t('حدّث من بياناتي')}</button>
   <button type="button" className="mz-btn ghost" onClick={()=>{setFresh(null);setView('wizard')}}>{t('غيّر إجاباتك')}</button>
  </div>}
  {done&&<p className="sm-hint">{t('«حدّث من بياناتي» بيحدّث الفئات في الصفحات اللي ما عدّلتش فيها. لو فيه صفحة جديدة مكان صفحة عدّلتها بنفسك، بنسألك الأول.')}</p>}
 </Shell></ShellActions.Provider>;
}
