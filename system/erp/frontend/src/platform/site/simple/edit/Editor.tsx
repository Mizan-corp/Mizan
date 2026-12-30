import {useCallback,useEffect,useMemo,useRef,useState,type PointerEvent as ReactPointerEvent} from 'react';
import {SiteApiError,createSitePagesClient} from '../../studio/sitePages';
import {createMediaClient} from '../../studio/mediaLibrary';
import {missingCopyCounts} from '../../studio/contentLang';
import type {PageNode} from '../../studio/pagetree';
import {useUILang,uiDir} from '../../studio/uiStrings';
import {LangSwitch} from '../Shell';
import {rememberSimpleLang} from '../simpleStrings';
import {setUILang} from '../../studio/uiStrings';
import {pageName,pageRank,roleTitle,type PageNames} from '../plan';
import {pageForHref} from '../DraftPreview';
import {createPublishClient,statusLine} from '../publishModel';
import {usePublishState} from '../Publish';
import {createSimpleClient,type SimplePage,type SimpleState} from '../simpleApi';
import {createEditClient} from './editApi';
import {backgroundOf,backgroundSlot,change,findNode,groupAt,groupIndexOf,groupLocked,groupNode,groupRows,groups,history,iconItems,imageAlt,imageSrc,
 insertRows,moveGroup,readText,redo,removeGroup,resolveTap,rowAfter,sectionHeading,sectionKind,sections,setAlt,setBackground,setIconText,
 setImage,setText,textIsPlain,undo,walk,
 type History,type Lang,type Target,type TextField} from './editModel';
import {dropIndex,iconRow,inChrome,injectStyle,linkOf,markAddHere,markEditable,markSection,patchIcon,patchText,sectionBoxes,tapChain} from './frameDoc';
import {PhotoSheet,ProductSheet,Sheet,StarterSheet,TextSheet} from './Sheets';
import {photoForSample,removeNode,sampleArt,starterNodes,type StarterKind} from './starter';
import {markStarter} from './frameDoc';
import GallerySheet from './GallerySheet';
import ProductsScreen from './Products';
import {createDeliveryClient} from '../deliveryModel';
import {optionsBody,type Gallery,type SectionKind,type SectionOptions} from './gallery';
import {t,tf} from './editStrings';
import '../toggle.css';
import '../simple.css';
import './edit.css';

const COACH_KEY='mizan.simple.edit.coach';
export const TOAST_UNDO_MS=10000,TOAST_MS=3500;
const KEPT_KEY='mizan.simple.edit.kept.';
const I={
 box:<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round" aria-hidden><path d="m12 3 8 4.5v9L12 21l-8-4.5v-9z"/><path d="m4 7.5 8 4.5 8-4.5M12 12v9"/></svg>,
 plus:<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden><rect x="3" y="3" width="18" height="18" rx="5"/><path d="M12 8v8M8 12h8"/></svg>,
 pages:<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round" aria-hidden><path d="M6 3h9l4 4v14H6z"/><path d="M14 3v5h5M9 13h7M9 17h5"/></svg>,
 undo:<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d="M9 14 4 9l5-5"/><path d="M4 9h11a5 5 0 0 1 0 10h-3"/></svg>,
 redo:<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d="m15 14 5-5-5-5"/><path d="M20 9H9a5 5 0 0 0 0 10h3"/></svg>,
 eye:<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg>,
 more:<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden><path d="M4 6h16M4 12h16M4 18h10"/></svg>,
 inbox:<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d="M4 13h4l1.5 3h5L16 13h4"/><path d="M5.5 5h13L21 13v6H3v-6z"/></svg>,
 down:<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden><path d="m6 9 6 6 6-6"/></svg>,
 grip:<svg viewBox="0 0 24 24" width="22" height="22" fill="currentColor" aria-hidden><circle cx="9" cy="6" r="1.6"/><circle cx="15" cy="6" r="1.6"/><circle cx="9" cy="12" r="1.6"/><circle cx="15" cy="12" r="1.6"/><circle cx="9" cy="18" r="1.6"/><circle cx="15" cy="18" r="1.6"/></svg>,
 up:<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d="M12 19V5M6 11l6-6 6 6"/></svg>,
 dn:<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d="M12 5v14M6 13l6 6 6-6"/></svg>,
 trash:<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/></svg>,
 photo:<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round" aria-hidden><rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="9" cy="10" r="2"/><path d="m21 16-5-5-8 8"/></svg>,
 x:<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden><path d="M6 6l12 12M18 6 6 18"/></svg>,
};

type SheetState=
 | {kind:'text';target:Extract<Target,{kind:'text'}>}
 | {kind:'icon';target:Extract<Target,{kind:'icon'}>}
 | {kind:'image'|'background';id:string}
 | {kind:'product';productId:string}
 | {kind:'gallery';after:number|null}
 | {kind:'starter';id:string;what:StarterKind}
 | {kind:'pages'}|{kind:'more'};
type Toast={msg:string;action?:{label:string;run:()=>void}};
type Save='idle'|'saving'|'saved'|'error'|'conflict';

const KIND_LABEL:Record<string,string>={products:'منتجات',category:'منتجات الفئة',cart:'السلة',checkout:'إتمام الطلب',services_catalog:'الخدمات',
 service_request:'طلب خدمة',form:'رسالة',maintenance_track:'تتبع الصيانة',account:'حسابي',list:'قائمة',banner:'بانر',image:'صورة',text:'قسم'};

// A frame's page is listened to once, however often it reports loading.
const wiredDocs=new WeakSet<Document>();
function wideScreen(){return typeof innerWidth==='number'&&innerWidth>=1024}
/** The drawn page's own height (not the frame's), so the frame can shrink when the page does. */
function docHeight(doc:Document){return Math.max(320,doc.documentElement.offsetHeight||doc.documentElement.scrollHeight)}
function seenCoach(){try{return localStorage.getItem(COACH_KEY)==='seen'}catch{return false}}

/**
 * The on-page editor (ADR-017 D5, Phase 4, first slice): the owner's real page, drawn by the
 * server exactly as a visitor gets it, where a tap on text, a picture or a product opens its
 * sheet, and a section can move or go. Every change is the page's draft (autosaved through
 * PUT /site/pages/{id}/draft with the page's edit token); nothing is public until «انشر».
 */
export default function Editor({apiBase,state,names,initialPageId,initialScreen='page',onBack,onPublish,onToday,todayNew=0}:{apiBase:string;state:SimpleState;names:PageNames;initialPageId?:string|null;initialScreen?:'page'|'products';onBack:()=>void;onPublish:()=>void;onToday?:()=>void;todayNew?:number}){
 const uiLang=useUILang();
 const pagesApi=useMemo(()=>createSitePagesClient({baseUrl:apiBase}),[apiBase]);
 const media=useMemo(()=>createMediaClient({baseUrl:apiBase}),[apiBase]);
 const simple=useMemo(()=>createSimpleClient({baseUrl:apiBase}),[apiBase]);
 const edit=useMemo(()=>createEditClient({baseUrl:apiBase}),[apiBase]);
 const publishApi=useMemo(()=>createPublishClient({baseUrl:apiBase}),[apiBase]);
 const delivery=useMemo(()=>createDeliveryClient({baseUrl:apiBase}),[apiBase]);
 const pub=usePublishState(publishApi);

 const pages=useMemo(()=>(state.pages??[]).filter(p=>p.status!=='archived').sort((a,b)=>pageRank(a)-pageRank(b)),[state.pages]);
 const home=pages.find(p=>p.is_home)??pages.find(p=>p.role==='home')??pages[0]??null;
 const [pageId,setPageId]=useState<string|null>(initialPageId&&pages.some(p=>p.id===initialPageId)?initialPageId:home?.id??null);
 const page=pages.find(p=>p.id===pageId)??null;
 const titleOf=(p:SimplePage|null)=>p?pageName(names.get(p.slug),uiLang)||(p.role?roleTitle(p.role,state.answers?.activity??''):'/'+p.slug):'';

 const [hist,setHist]=useState<History|null>(null),[pageLangs,setPageLangs]=useState<Lang[]>(['ar']);
 const [loadError,setLoadError]=useState('');
 const langs:Lang[]=(state.answers?.languages?.length?state.answers.languages:pageLangs) as Lang[];
 const [lang,setLang]=useState<Lang>(langs[0]==='en'?'en':'ar');
 const [wide,setWide]=useState(wideScreen);
 const [device,setDevice]=useState<'mobile'|'desktop'>(wideScreen()?'desktop':'mobile');
 const [customer,setCustomer]=useState(false);
 // «المنتجات» opens over the page; the page comes back drawn again with what changed.
 const [screen,setScreen]=useState<'page'|'products'>(initialScreen);
 const [sel,setSel]=useState<number|null>(null);
 const [sheet,setSheetState]=useState<SheetState|null>(null);
 // A sheet covers the note at the bottom, so opening one puts the note away.
 const setSheet=(next:SheetState|null)=>{if(next)setToast(null);setSheetState(next)};
 const [toast,setToast]=useState<Toast|null>(null);
 const [coach,setCoach]=useState(()=>!seenCoach());
 const [save,setSave]=useState<Save>('idle');
 // «+ أضف قسم»: what this workspace can add, and the shop's data the previews draw
 const [gallery,setGallery]=useState<Gallery|null>(null);
 const loadGallery=useCallback(()=>{edit.gallery().then(setGallery).catch(()=>setGallery(null))},[edit]);
 useEffect(()=>{loadGallery()},[loadGallery]);
 // «اتحفظ» shows for a moment after each save, then the line says what is published
 const [justSaved,setJustSaved]=useState(false);
 useEffect(()=>{
  if(save!=='saved')return;
  setJustSaved(true);
  const timer=setTimeout(()=>setJustSaved(false),2500);
  return()=>clearTimeout(timer);
 },[save,hist?.tree]);

 // the drawn page, double-buffered so a redraw never blanks the screen
 const [frames,setFrames]=useState<{key:number;html:string}[]>([]),[shown,setShown]=useState(0),[height,setHeight]=useState(600);
 const [drawError,setDrawError]=useState(''),[redraw,setRedraw]=useState(0);
 // Bumped on every load of a frame, so the marks are put on the page that is really there.
 const [wired,setWired]=useState(0);
 const frameEls=useRef(new Map<number,HTMLIFrameElement>());
 const productsRef=useRef<Record<string,string>>({});
 const drawSeq=useRef(0),typing=useRef(false);

 // autosave
 const token=useRef<string|undefined>(undefined),savedTree=useRef<PageNode|null>(null),saving=useRef<Promise<void>|null>(null),saveTimer=useRef<ReturnType<typeof setTimeout>|null>(null);
 const treeRef=useRef<PageNode|null>(null);treeRef.current=hist?.tree??null;
 const pageRef=useRef(pageId);pageRef.current=pageId;

 useEffect(()=>{
  const resize=()=>setWide(wideScreen());
  addEventListener('resize',resize);
  return()=>removeEventListener('resize',resize);
 },[]);
 useEffect(()=>{if(!wide)setDevice('mobile')},[wide]);

 // ---- load a page ----
 useEffect(()=>{
  if(!pageId)return;
  let off=false;
  setHist(null);setLoadError('');setSel(null);setFrames([]);mark('idle');
  pagesApi.getPage(pageId).then(d=>{
   if(off)return;
   const tree=d.draft_tree??d.published_tree;
   token.current=d.edit_token;savedTree.current=tree;
   const keys=Object.keys(d.titles??{}).filter((l):l is Lang=>l==='ar'||l==='en');
   if(keys.length)setPageLangs(keys);
   if(!tree){setLoadError(t('الصفحة دي لسه فاضية.'));return}
   setHist(history(tree));
  }).catch(()=>{if(!off)setLoadError(t('مقدرناش نعرض الصفحة دي. جرّب تاني.'))});
  return()=>{off=true};
 },[pageId]);

 // ---- draw ----
 useEffect(()=>{
  if(!hist||!pageId)return;
  const seq=++drawSeq.current;
  const timer=setTimeout(()=>{
   edit.draw(pageId,lang,device,hist.tree).then(r=>{
    if(seq!==drawSeq.current)return;
    productsRef.current=r.products??{};
    setDrawError('');
    setFrames(f=>[...f.filter(x=>x.key===shownRef.current),{key:seq,html:r.html}]);
   }).catch(()=>{if(seq===drawSeq.current)setDrawError(t('مقدرناش نعرض الصفحة دي. جرّب تاني.'))});
  },typing.current?450:0);
  typing.current=false;
  return()=>clearTimeout(timer);
 },[hist?.tree,lang,device,pageId,redraw]);
 const shownRef=useRef(0);shownRef.current=shown;

 const visibleDoc=useCallback(()=>frameEls.current.get(shownRef.current)?.contentDocument??null,[]);

 // ---- save ----
 // One save at a time, 0.8 s after the last change; a change made while saving is saved next.
 const saveState=useRef<Save>('idle');
 const mark=(s:Save)=>{saveState.current=s;setSave(s)};
 const flushRef=useRef<()=>Promise<void>>(async()=>{});
 flushRef.current=async()=>{
  if(saveTimer.current){clearTimeout(saveTimer.current);saveTimer.current=null}
  while(saving.current)await saving.current;
  const tree=treeRef.current,id=pageRef.current;
  if(saveState.current==='conflict')return;
  if(!tree||!id||tree===savedTree.current){if(saveState.current==='saving')mark('saved');return}
  mark('saving');
  saving.current=(async()=>{
   try{
    const d=await pagesApi.saveTreeDraft(id,tree,token.current);
    if(pageRef.current!==id)return;
    token.current=d.edit_token;savedTree.current=tree;
    mark(treeRef.current===tree?'saved':'saving');
    void pub.load();
   }catch(e){mark(e instanceof SiteApiError&&e.status===409?'conflict':'error')}
  })().finally(()=>{saving.current=null});
  await saving.current;
  if(saveState.current==='saving'&&treeRef.current!==savedTree.current&&pageRef.current===id)schedule();
 };
 const flush=()=>flushRef.current();
 function schedule(){
  if(saveTimer.current)clearTimeout(saveTimer.current);
  saveTimer.current=setTimeout(()=>{saveTimer.current=null;void flushRef.current()},800);
 }
 useEffect(()=>{
  if(!hist||saveState.current==='conflict')return;
  if(hist.tree===savedTree.current){
   // undone back to what is saved: nothing to write
   if(saveState.current==='saving'&&!saving.current){if(saveTimer.current)clearTimeout(saveTimer.current);saveTimer.current=null;mark('saved')}
   return;
  }
  mark('saving');
  schedule();
 },[hist?.tree]);
 useEffect(()=>{
  const warn=(e:BeforeUnloadEvent)=>{if(treeRef.current&&treeRef.current!==savedTree.current){e.preventDefault();e.returnValue=''}};
  addEventListener('beforeunload',warn);
  return()=>removeEventListener('beforeunload',warn);
 },[]);

 function apply(tree:PageNode,group:string|null=null){
  // The next change puts the last note («… · رجّعه») away; «تراجع» in the bar still undoes it.
  setToast(null);
  setHist(h=>h?change(h,tree,group):h);
  if(coach)dismissCoach();
 }
 function dismissCoach(){setCoach(false);try{localStorage.setItem(COACH_KEY,'seen')}catch{/* private mode */}}
 function say(msg:string,action?:Toast['action']){setToast({msg,action})}
 useEffect(()=>{
  if(!toast)return;
  // A note with «رجّعه» stays long enough to read and reach on a phone (round 6: ~3 s was too
  // short); it goes with the next change, or after 10 s.
  const timer=setTimeout(()=>setToast(null),toast.action?TOAST_UNDO_MS:TOAST_MS);
  return()=>clearTimeout(timer);
 },[toast]);

 async function goPage(id:string){
  setSheet(null);
  await flush();
  setPageId(id);scrollTo?.(0,0);
 }
 async function leave(then:()=>void){await flush();then()}

 // ---- starter content: the gentle «ده كلام مثال» marks ----
 const isHome=!!page&&(page.is_home||page.role==='home'||page.slug==='home');
 const starters=useMemo(()=>starterNodes(hist?.tree,{home:isHome,titles:(page?names.get(page.slug):undefined)??{},lines:gallery?.starter??[]}),[hist?.tree,isHome,page,gallery]);
 const productPhotos=(gallery?.data.products??[]).filter(p=>p.image_url).map(p=>({url:p.image_url!,label:(uiLang==='en'&&p.name_en)||p.name,name:p.name,name_en:p.name_en}));
 // «سيبه دلوقتي» keeps an example for now: the pill skips it (for this page, this session).
 const [kept,setKept]=useState<Set<string>>(new Set());
 const lastStarter=useRef<string|null>(null);
 useEffect(()=>{
  lastStarter.current=null;
  try{const raw=pageId?sessionStorage.getItem(KEPT_KEY+pageId):null;setKept(new Set(raw?JSON.parse(raw) as string[]:[]))}catch{setKept(new Set())}
 },[pageId]);
 function keep(id:string){
  setKept(k=>{const next=new Set(k).add(id);try{if(pageId)sessionStorage.setItem(KEPT_KEY+pageId,JSON.stringify([...next]))}catch{/* private mode */}return next});
 }
 const waiting=[...starters.keys()].filter(id=>!kept.has(id));
 function nextStarter(){
  const ids=[...starters.keys()];
  if(!waiting.length||!hist)return;
  const doc=visibleDoc(),frame=frameEls.current.get(shownRef.current);
  // The next one after the last the pill opened, in page order, skipping the ones kept for now;
  // after the last, the first again.
  const from=lastStarter.current?ids.indexOf(lastStarter.current):-1;
  const below=waiting.find(id=>ids.indexOf(id)>from)??waiting[0];
  lastStarter.current=below;
  const el=doc?.getElementById(below);
  if(el&&frame)scrollBy?.({top:frame.getBoundingClientRect().top+el.getBoundingClientRect().top-120,behavior:'smooth'});
  setSel(groupIndexOf(hist.tree,[below]));
  setSheet({kind:'starter',id:below,what:starters.get(below)!});
 }
 function takeOff(id:string){
  const tree=treeRef.current;
  if(!tree)return;
  const next=removeNode(tree,id);
  if(next===tree)return;
  apply(next);setSheet(null);setSel(null);
  say(t('اتشالت'),{label:t('رجّعه'),run:()=>setHist(h=>h?undo(h):h)});
 }

 // ---- sections ----
 // `sel` is a section as the owner sees it: a group of rows (a title band goes with its cards).
 const rows=sections(hist?.tree);
 const spans=groups(hist?.tree);
 const selRows=sel!==null&&hist?groupRows(hist.tree,sel):[];
 const selRow=selRows.length?groupNode(selRows):null;
 function sectionLabel(row:PageNode){
  const strip=walk(row).find(n=>n.type==='module_strip')?.settings?.desktop?.pages;
  const brought=strip&&gallery?.kinds.find(k=>k.kind==='module:'+strip)?.name;
  if(brought)return (uiLang==='en'&&brought.en)||brought.ar;
  const kind=sectionKind(row);
  const heading=sectionHeading(row,lang);
  if(kind!=='text'&&kind!=='list')return t(KIND_LABEL[kind]);
  return heading?(heading.length>28?heading.slice(0,27)+'…':heading):t(KIND_LABEL[kind]);
 }
 function move(from:number,to:number){
  if(!hist)return;
  const next=moveGroup(hist.tree,from,to);
  if(next===hist.tree)return;
  apply(next);setSel(to);reveal.current=true;
  say(t('اتنقل القسم'),{label:t('رجّعه'),run:()=>{setHist(h=>h?undo(h):h);setSel(from)}});
 }
 function remove(i:number){
  if(!hist)return;
  const next=removeGroup(hist.tree,i);
  if(next===hist.tree)return;
  apply(next);setSel(null);
  say(t('اتمسح القسم'),{label:t('رجّعه'),run:()=>{setHist(h=>h?undo(h):h);setSel(i)}});
 }

 function openGallery(after:number|null){
  if(!gallery){loadGallery();say(t('بنجهّز الأقسام…'));return}
  setSheet({kind:'gallery',after});
 }
 async function addSection(kind:SectionKind,o:SectionOptions,after:number|null):Promise<string|null>{
  const tree=treeRef.current,id=pageRef.current;
  if(!tree||!id)return t('الصفحة لسه بتحمّل.');
  const at=rowAfter(tree,after);
  try{
   const r=await edit.addSection(kind,{page_id:id,tree,at,lang,options:optionsBody(kind,o)});
   const next=insertRows(treeRef.current??tree,at,r.rows);
   apply(next);setSheet(null);
   const g=groupAt(next,at);
   setSel(g);reveal.current=true;
   say(t('اتضاف القسم'),{label:t('رجّعه'),run:()=>{setHist(h=>h?undo(h):h);setSel(null)}});
   return null;
  }catch(e){
   return e instanceof SiteApiError&&e.detail&&e.status<500?e.detail:t('مقدرناش نضيف القسم. جرّب تاني.');
  }
 }

 // ---- taps on the page ----
 const onTap=useRef<(el:Element,e:Event)=>void>(()=>{});
 onTap.current=(el)=>{
  const tree=treeRef.current;
  if(!tree)return;
  const href=linkOf(el);
  if(customer){
   const id=href?pageForHref(href,pages):null;
   if(id&&id!==pageId)void goPage(id);
   return;
  }
  if(inChrome(el)){
   const id=href?pageForHref(href,pages):null;
   say(t('ده جزء من كل الصفحات (أول الصفحة وآخرها)، مش من الصفحة دي.'),id&&id!==pageId?{label:t('افتح الصفحة'),run:()=>void goPage(id)}:undefined);
   return;
  }
  const chain=tapChain(el);
  if(el.closest?.('[data-mzx-add]')){openGallery(sel);return}
  const index=groupIndexOf(tree,chain);
  setSel(index);
  const sample=chain.find(id=>starters.has(id));
  if(sample){setSheet({kind:'starter',id:sample,what:starters.get(sample)!});return}
  const target=resolveTap(tree,chain,productsRef.current,iconRow(el));
  switch(target.kind){
   case 'text':setSheet({kind:'text',target});break;
   case 'icon':setSheet({kind:'icon',target});break;
   case 'image':case 'background':setSheet({kind:target.kind,id:target.id});break;
   case 'product':setSheet({kind:'product',productId:target.productId});break;
   case 'data':say(t('ده جاي من بيانات المحل، ومش بيتكتب هنا.'));break;
   default:{
    const id=href?pageForHref(href,pages):null;
    if(id&&id!==pageId)say(titleOf(pages.find(p=>p.id===id)??null),{label:t('افتح الصفحة'),run:()=>void goPage(id)});
   }
  }
 };

 function wire(key:number){
  const frame=frameEls.current.get(key);
  const doc=frame?.contentDocument;
  if(!doc)return;
  injectStyle(doc);
  if(!wiredDocs.has(doc)){
   wiredDocs.add(doc);
   doc.addEventListener('click',e=>{e.preventDefault();e.stopPropagation();onTap.current(e.target as Element,e)},true);
   doc.addEventListener('submit',e=>e.preventDefault(),true);
  }
  const measure=()=>{if(shownRef.current===key)setHeight(docHeight(doc))};
  doc.querySelectorAll('img').forEach(img=>img.addEventListener('load',measure));
  setShown(key);shownRef.current=key;setWired(n=>n+1);
  setHeight(docHeight(doc));
  setFrames(f=>f.filter(x=>x.key>=key));
  for(const k of [...frameEls.current.keys()])if(k<key)frameEls.current.delete(k);
 }

 // marks on the visible page: what can change, and the chosen section (brought into sight after a move)
 const reveal=useRef(false);
 useEffect(()=>{
  const doc=visibleDoc(),tree=hist?.tree;
  if(!doc||!tree)return;
  if(customer){markEditable(doc,()=>null);markSection(doc,null,'');markStarter(doc,[]);markAddHere(doc,null,'');return}
  markEditable(doc,id=>resolveTap(tree,[id],productsRef.current).kind);
  markStarter(doc,[...starters].map(([id,what])=>[id,what==='image'?t('ده صورة مثال'):t('ده كلام مثال')]));
  const el=markSection(doc,selRows.map(r=>r.id),selRow?sectionLabel(selRow):'',reveal.current);
  markAddHere(doc,selRows.length&&!sheet?selRows[selRows.length-1].id:null,t('+ أضف قسم هنا'));
  const frame=frameEls.current.get(shownRef.current);
  // only once the page is drawn in its new order: the section then sits at its new place
  const drawnAt=el?.parentElement?Array.from(el.parentElement.children).filter(c=>c.classList.contains('mz-node')).indexOf(el):-1;
  if(reveal.current&&el&&frame&&sel!==null&&drawnAt===spans[sel]?.start){
   reveal.current=false;
   const top=frame.getBoundingClientRect().top+el.getBoundingClientRect().top;
   if(top<80||top>innerHeight*0.6)scrollBy?.({top:top-90,behavior:'smooth'});
  }
 },[shown,wired,sel,customer,hist?.tree,lang,sheet,starters]);

 // keep what is being edited in sight, above the sheet
 useEffect(()=>{
  if(!sheet||wide)return;
  const id=sheet.kind==='text'||sheet.kind==='icon'?sheet.target.id:sheet.kind==='image'||sheet.kind==='background'?sheet.id:null;
  if(!id)return;
  const timer=setTimeout(()=>{
   const el=visibleDoc()?.getElementById(id),frame=frameEls.current.get(shownRef.current),panel=document.querySelector('.ed-sheet');
   if(!el||!frame||!panel)return;
   const top=frame.getBoundingClientRect().top+el.getBoundingClientRect().top,bottom=top+el.getBoundingClientRect().height;
   const limit=panel.getBoundingClientRect().top-16;
   if(bottom>limit||top<70)scrollBy?.({top:bottom-limit,behavior:'smooth'});
  },280);
  return()=>clearTimeout(timer);
 },[sheet]);

 // ---- drag a section by its handle ----
 const drag=useRef<{from:number;to:number|null}|null>(null);
 const [dropAt,setDropAt]=useState<number|null>(null);
 function boxes(){
  const doc=visibleDoc();
  if(!doc)return [];
  const each=sectionBoxes(doc,rows.map(r=>r.id));
  return spans.map(g=>({top:each[g.start]?.top??0,bottom:each[g.end]?.bottom??0}));
 }
 function dragStart(e:ReactPointerEvent<HTMLButtonElement>){
  if(sel===null)return;
  e.preventDefault();
  (e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId);
  drag.current={from:sel,to:null};
 }
 function dragMove(e:ReactPointerEvent<HTMLButtonElement>){
  if(!drag.current)return;
  const frame=frameEls.current.get(shownRef.current);
  if(!frame)return;
  const y=e.clientY-frame.getBoundingClientRect().top;
  const to=dropIndex(boxes(),y);
  drag.current.to=to;setDropAt(to);
  if(e.clientY>innerHeight-130)scrollBy?.(0,14);else if(e.clientY<120)scrollBy?.(0,-14);
 }
 function dragEnd(){
  const d=drag.current;drag.current=null;setDropAt(null);
  if(!d||d.to===null)return;
  const dest=d.to>d.from?d.to-1:d.to;
  if(dest!==d.from)move(d.from,dest);
 }
 const dropTop=dropAt===null?null:(()=>{const b=boxes();return b.length?(dropAt<b.length?b[dropAt].top:b[b.length-1].bottom):null})();

 // ---- keyboard: undo and redo ----
 useEffect(()=>{
  const key=(e:KeyboardEvent)=>{
   if(!(e.ctrlKey||e.metaKey)||sheet)return;
   const k=e.key.toLowerCase();
   if(k==='z'&&!e.shiftKey){e.preventDefault();setHist(h=>h?undo(h):h)}
   else if(k==='y'||(k==='z'&&e.shiftKey)){e.preventDefault();setHist(h=>h?redo(h):h)}
  };
  document.addEventListener('keydown',key);
  return()=>document.removeEventListener('keydown',key);
 },[sheet]);

 // ---- the words on the status line ----
 const published=statusLine(pub.state)||(state.live?'':t('لسه مش منشور: محدش شايفه غيرك'));
 const status=save==='saving'?t('بيتحفظ…'):save==='error'?t('مقدرناش نحفظ آخر تعديل'):save==='conflict'?t('الصفحة اتغيّرت من مكان تاني')
  :save==='saved'&&(justSaved||!published)?t('اتحفظ'):save==='saved'&&pub.state?.published?tf('اتحفظ · {status}',{status:published}):published;
 const allLive=(save==='idle'||save==='saved')&&!!pub.state?.published&&!pub.state.pending.some(p=>!p.private);
 const missingEn=hist&&langs.includes('en')&&langs.includes('ar')?missingCopyCounts(hist.tree as never,['ar','en']).en??0:0;
 const where=(row:PageNode|null)=>[row?sectionLabel(row):'',titleOf(page)].filter(Boolean).join(' · ');
 const pick=(l:'ar'|'en')=>{rememberSimpleLang(l);setUILang(l)};
 const advancedHref=`${typeof location==='undefined'?'':location.pathname}?mode=advanced${pageId?'&page='+encodeURIComponent(pageId):''}`;

 // ---- sheets ----
 function renderSheet(){
  if(!sheet||!hist)return null;
  const tree=hist.tree;
  const rowOf=(id:string)=>{const g=groupIndexOf(tree,[id]);return g===null?null:groupNode(groupRows(tree,g))};
  if(sheet.kind==='text'){
   const {id,field,type}=sheet.target;
   const n=findNode(tree,id);
   if(!n)return null;
   const values={ar:readText(n,field as TextField,'ar'),en:readText(n,field as TextField,'en')};
   return <TextSheet title={field==='title'?t('العنوان'):t('النص')} where={where(rowOf(id))} field={field} type={type} langs={langs} current={lang} values={values}
    plain={textIsPlain(n,field)} note={field==='title'?t('الكلام الثابت في الجزء ده (زي أسماء الخانات) بيظهر لوحده بلغة الصفحة.'):undefined}
    onType={(l,v)=>{typing.current=true;apply(setText(treeRef.current!,id,field,l,v),`text:${id}:${l}:${field}`);if(l===lang){const d=visibleDoc();if(d)patchText(d,id,type,field,v)}}}
    onClose={()=>setSheet(null)} onAdvanced={()=>void leave(()=>location.assign(advancedHref))}/>;
  }
  if(sheet.kind==='icon'){
   const {id,index}=sheet.target;
   const n=findNode(tree,id);
   if(!n)return null;
   const values={ar:iconItems(n,'ar')[index]?.text??'',en:iconItems(n,'en')[index]?.text??''};
   return <TextSheet title={t('النص')} where={where(rowOf(id))} field="item" type="icon_list" langs={langs} current={lang} values={values} plain
    onType={(l,v)=>{typing.current=true;apply(setIconText(treeRef.current!,id,index,l,v),`icon:${id}:${index}:${l}`);if(l===lang){const d=visibleDoc();if(d)patchIcon(d,id,index,v)}}}
    onClose={()=>setSheet(null)} onAdvanced={()=>{}}/>;
  }
  if(sheet.kind==='image'||sheet.kind==='background'){
   const {id}=sheet;
   const n=findNode(tree,id);
   if(!n)return null;
   const bg=sheet.kind==='background';
   return <PhotoSheet where={where(rowOf(id))} background={bg} decorative={sampleArt(n)} productPhotos={productPhotos} src={bg?backgroundOf(n):imageSrc(n,lang)} langs={langs} current={lang}
    alts={{ar:imageAlt(n,'ar'),en:imageAlt(n,'en')}} media={media}
    onPick={url=>{const cur=treeRef.current!;const was=findNode(cur,id);const next=bg?setBackground(cur,id,url):setImage(cur,id,url,langs);apply(was&&sampleArt(was)?photoForSample(next,id,url,{}):next)}}
    onAlt={(l,v)=>apply(setAlt(treeRef.current!,id,l,v),`alt:${id}:${l}`)}
    onRemove={bg?()=>{apply(setBackground(treeRef.current!,id,null));setSheet(null)}:undefined}
    onClose={()=>setSheet(null)}/>;
  }
  if(sheet.kind==='product')return <ProductSheet productId={sheet.productId} uiLang={uiLang} edit={edit} simple={simple} onChanged={()=>setRedraw(n=>n+1)} onClose={()=>setSheet(null)}/>;
  if(sheet.kind==='pages')return <Sheet title={t('صفحات موقعك')} onClose={()=>setSheet(null)}>
   <div className="sm-opts sm-opts-tight" role="radiogroup" aria-label={t('صفحات موقعك')}>
    {pages.map(p=><button key={p.id} type="button" role="radio" aria-checked={p.id===pageId} className={'sm-opt'+(p.id===pageId?' on':'')} onClick={()=>void goPage(p.id)}>
     <i className="sm-dot" aria-hidden/><span className="sm-opt-t"><b>{titleOf(p)}</b><small dir="ltr" className="ed-addr">/{p.is_home?'':p.slug}</small></span></button>)}
   </div>
  </Sheet>;
  if(sheet.kind==='starter'){
   const {id,what}=sheet;
   const n=findNode(tree,id);
   if(!n)return null;
   const target=resolveTap(tree,[id],{});
   const said=n.type==='heading'?readText(n,'text',lang)||readText(n,'text',lang==='ar'?'en':'ar'):n.type==='text'?readText(n,'html',lang)||readText(n,'html',lang==='ar'?'en':'ar'):'';
   return <StarterSheet kind={what} where={where(rowOf(id))} said={said} productPhotos={productPhotos} canRemove={removeNode(tree,id)!==tree}
    onWrite={()=>{if(target.kind==='text')setSheet({kind:'text',target})}}
    onPhoto={()=>setSheet({kind:'image',id})}
    onPickPhoto={p=>{const prod=productPhotos.find(x=>x.url===p.url);apply(photoForSample(setImage(treeRef.current!,id,p.url,langs),id,p.url,{ar:prod?.name,en:prod?.name_en??prod?.name}));setSheet(null);say(t('اتحطت صورة المنتج'))}}
    onRemove={()=>takeOff(id)} onKeep={()=>{keep(id);setSheet(null)}} onClose={()=>setSheet(null)}/>;
  }
  if(sheet.kind==='gallery'&&gallery){const after=sheet.after;return <GallerySheet gallery={gallery} tree={tree} lang={lang} uiLang={uiLang} media={media}
   onAdd={(kind,o)=>addSection(kind,o,after)} onClose={()=>setSheet(null)}/>}
  if(sheet.kind==='more')return <Sheet title={t('المزيد')} onClose={()=>setSheet(null)}>
   <div className="sm-opts sm-opts-tight">
    <button type="button" className="sm-opt" onClick={()=>void leave(onBack)}><span className="sm-opt-t"><b>{t('ارجع لصفحة موقعك')}</b><small>{t('الصفحات والنشر والإعدادات')}</small></span></button>
    {!wide&&<button type="button" className="sm-opt" disabled={!canRedo} onClick={()=>{setSheet(null);setHist(h=>h?redo(h):h)}}><span className="sm-opt-t"><b>{t('إعادة')}</b><small>{t('ترجّع اللي اتعمل بعد «تراجع»')}</small></span></button>}
    <button type="button" className="sm-opt" onClick={()=>{setSheet(null);setCustomer(true);setSel(null)}}><span className="sm-opt-t"><b>{t('شوفه زي العميل')}</b></span></button>
    <button type="button" className="sm-opt" onClick={()=>void leave(()=>location.assign(advancedHref))}><span className="sm-opt-t"><b>{t('وضع متقدّم للصفحة دي')}</b><small>{t('الاستوديو الكامل على الصفحة دي بالظبط')}</small></span></button>
    <button type="button" className="sm-opt" onClick={()=>{setSheet(null);setCoach(true)}}><span className="sm-opt-t"><b>{t('اعرض الشرح تاني')}</b></span></button>
   </div>
   <div className="ed-field"><span className="ed-field-top"><b>{t('لغة الشاشة')}</b></span><LangSwitch lang={uiLang} onPick={pick} className="ed-uilang"/></div>
  </Sheet>;
  return null;
 }

 const canUndo=!!hist?.past.length,canRedo=!!hist?.future.length;
 const slot=selRows.length===1?backgroundSlot(selRows[0]):null;
 const locked=sel!==null&&hist?groupLocked(hist.tree,sel):false;

 if(screen==='products')return <div dir={uiDir(uiLang)} lang={uiLang} className="mz-home mz-simple ed ed-products">
  <ProductsScreen simple={simple} edit={edit} delivery={delivery} uiLang={uiLang} onClose={()=>{setScreen('page');setFrames([]);setRedraw(n=>n+1);loadGallery();scrollTo?.(0,0)}} onChanged={()=>{}}/>
 </div>;

 return <div dir={uiDir(uiLang)} lang={uiLang} className={'mz-home mz-simple ed'+(wide?' is-wide':'')+(customer?' is-customer':'')+(sheet&&wide?' has-panel':'')}>
  <header className="ed-top">
   <button type="button" className="mz-logo-mark sm-mark ed-mark" aria-label={t('موقعك')} onClick={()=>void leave(onBack)}><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="2.4" strokeLinecap="round" aria-hidden><path d="M12 4v13M8 20h8M4 8h16"/><circle cx="7" cy="12.5" r="2.6"/><circle cx="17" cy="12.5" r="2.6"/></svg></button>
   <button type="button" className="ed-pagebtn" aria-haspopup="dialog" onClick={()=>setSheet({kind:'pages'})}>
    <b>{titleOf(page)||t('الصفحة')}{I.down}</b>
    <span className={'ed-status is-'+save+(allLive?' is-live':'')} role="status"><i aria-hidden/>{status}</span>
   </button>
   {save==='error'&&<button type="button" className="sm-link" onClick={()=>{mark('saving');void flush()}}>{t('جرّب تاني')}</button>}
   {wide&&<LangSwitch lang={uiLang} onPick={pick} className="ed-uilang"/>}
   {wide&&<button type="button" className="mz-btn ghost ed-view" onClick={()=>{setCustomer(c=>!c);setSel(null)}}>{I.eye}{customer?t('ارجع للتعديل'):t('شوفه زي العميل')}</button>}
   <button type="button" className="mz-btn primary ed-pub" onClick={()=>void leave(onPublish)}>{t('انشر')}</button>
  </header>

  <main className="ed-canvas">
   {save==='conflict'&&<div className="sm-err-box ed-conflict" role="alert"><p>{t('الصفحة دي اتعدّلت من مكان تاني (الوضع المتقدّم أو جهاز تاني)، فمحفظناش آخر تعديل هنا عشان منمسحش شغلك. افتحها تاني عشان تشوف آخر نسخة.')}</p>
    <button type="button" className="mz-btn ghost" onClick={()=>{const id=pageId;setPageId(null);setTimeout(()=>setPageId(id),0)}}>{t('افتحها تاني')}</button></div>}
   {coach&&!customer&&<div className="ed-coach" role="note"><p>{t('ده موقعك زي ما العميل هيشوفه. دوس على أي كلام أو صورة أو منتج عشان تغيّره. العلامات والزراير الملوّنة دي ليك انت بس، والعميل مش بيشوفها. كل حاجة بتتحفظ لوحدها.')}</p>
    <button type="button" className="mz-btn" onClick={dismissCoach}>{t('فهمت')}</button></div>}
   {!customer&&(langs.length>1||wide||waiting.length>0)&&<div className="ed-strip">
    {langs.length>1&&<><span className="ed-strip-lbl">{t('بتعدّل النسخة')}</span>
     <span className="sm-seg" role="group" aria-label={t('بتعدّل النسخة')}>
      {langs.map(l=><button key={l} type="button" lang={l} aria-pressed={lang===l} className={lang===l?'on':''} onClick={()=>{setLang(l);setSel(null)}}>{l==='ar'?'عربي':'English'}{l==='en'&&missingEn>0&&<span className="ed-cnt">{tf('{n} ناقص',{n:missingEn})}</span>}</button>)}
     </span></>}
    {waiting.length>0&&<button type="button" className="ed-starters" onClick={nextStarter}>{tf('فيه {n} حاجة مثال في الصفحة',{n:waiting.length})}</button>}
    {wide&&<span className="sm-seg ed-devices" role="group" aria-label={t('موبايل')+' / '+t('كمبيوتر')}>
     <button type="button" aria-pressed={device==='mobile'} className={device==='mobile'?'on':''} onClick={()=>setDevice('mobile')}>{t('موبايل')}</button>
     <button type="button" aria-pressed={device==='desktop'} className={device==='desktop'?'on':''} onClick={()=>setDevice('desktop')}>{t('كمبيوتر')}</button>
    </span>}
   </div>}
   {loadError&&<p className="sm-draft-note" role="status">{loadError}</p>}
   {drawError&&<p className="sm-draft-note" role="alert">{drawError} <button type="button" className="sm-textbtn" onClick={()=>setRedraw(n=>n+1)}>{t('جرّب تاني')}</button></p>}
   <div className={'ed-frame ed-frame-'+device} style={{height}} aria-busy={!frames.length&&!loadError}>
    {!frames.length&&!loadError&&!drawError&&<p className="ed-loading" role="status">{t('بنجهّز الصفحة…')}</p>}
    {frames.map(f=><iframe key={f.key} ref={el=>{if(el)frameEls.current.set(f.key,el)}} title={titleOf(page)} sandbox="allow-same-origin" srcDoc={f.html}
     className={'ed-iframe'+(f.key===shown?' on':' next')} onLoad={()=>wire(f.key)}/>)}
    {dropTop!==null&&<i className="ed-drop" style={{top:dropTop}} aria-hidden/>}
   </div>
  </main>

  {selRow&&!customer&&!sheet&&<div className="ed-seltool" role="toolbar" aria-label={sectionLabel(selRow)}>
   <button type="button" className="ed-handle" aria-label={t('اسحب')} onPointerDown={dragStart} onPointerMove={dragMove} onPointerUp={dragEnd} onPointerCancel={dragEnd}>{I.grip}</button>
   <button type="button" aria-label={t('لفوق')} disabled={sel===0} onClick={()=>sel!==null&&move(sel,sel-1)}>{I.up}</button>
   <button type="button" aria-label={t('لتحت')} disabled={sel===spans.length-1} onClick={()=>sel!==null&&move(sel,sel+1)}>{I.dn}</button>
   {slot&&<button type="button" className="ed-wordbtn" onClick={()=>setSheet({kind:'background',id:slot})}>{I.photo}<span>{t('صورة')}</span></button>}
   {locked?<span className="ed-locked">{t('جزء أساسي من الصفحة')}</span>
    :<button type="button" className="ed-wordbtn" disabled={spans.length<=1} onClick={()=>sel!==null&&remove(sel)}>{I.trash}<span>{t('امسح')}</span></button>}
   <button type="button" className="ed-x" aria-label={t('اقفل')} onClick={()=>setSel(null)}>{I.x}</button>
  </div>}

  {customer&&!wide&&<button type="button" className="mz-btn primary ed-back" onClick={()=>setCustomer(false)}>{t('ارجع للتعديل')}</button>}

  {!customer&&<nav className="ed-bar" aria-label={t('عدّل موقعك')}>
   <button type="button" className="ed-plus" onClick={()=>openGallery(sel)}>{I.plus}<span>{t('أضف قسم')}</span></button>
   <button type="button" onClick={()=>{setSheet(null);setSel(null);setScreen('products');scrollTo?.(0,0)}}>{I.box}<span>{t('المنتجات')}</span></button>
   <button type="button" onClick={()=>setSheet({kind:'pages'})}>{I.pages}<span>{t('الصفحات')}</span></button>
   <button type="button" disabled={!canUndo} onClick={()=>{setToast(null);setHist(h=>h?undo(h):h)}}>{I.undo}<span>{t('تراجع')}</span></button>
   {wide&&<button type="button" disabled={!canRedo} onClick={()=>setHist(h=>h?redo(h):h)}>{I.redo}<span>{t('إعادة')}</span></button>}
   {onToday&&<button type="button" className="ed-today" aria-label={todayNew?tf('اللي وصلك: {n} جديد',{n:todayNew}):t('اللي وصلك')} onClick={()=>void leave(onToday)}>{I.inbox}{todayNew>0&&<i className="ed-badge" aria-hidden>{todayNew>99?'99+':todayNew}</i>}<span>{t('اللي وصلك')}</span></button>}
   <button type="button" onClick={()=>setSheet({kind:'more'})}>{I.more}<span>{t('المزيد')}</span></button>
  </nav>}

  {renderSheet()}
  {toast&&<div className="ed-toast" role="status"><span>{toast.msg}</span>{toast.action&&<button type="button" onClick={()=>{const a=toast.action!;setToast(null);a.run()}}>{toast.action.label}</button>}</div>}
 </div>;
}
