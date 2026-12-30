import {nativeProjectionMap,emptyCardColumns} from './nativeProjectionMap';
import {missingCopyCounts,missingCopyElements,pickContentLanguage} from './contentLang';
import {deadLinkCount} from './deadLinks';
import CardLanguageGaps from './CardLanguageGaps';
import {duplicateTitle,withoutBlockTitle} from './duplicateTitle';
import {formsWithoutPhone,withContactPhone} from './contactPhone';
import NativeCardControls, {NativeCardHint} from './NativeCardControls';
import {previewFailure} from './previewFailure';
import NativeCardRepeatControls from './NativeCardRepeatControls';
import {changeCard,hasListing,type CardConnection} from './nativeCards';
import WebsiteModuleSettings from './WebsiteModuleSettings';
import NativeRepeatControls from './NativeRepeatControls';
import NativeDataControls from './NativeDataControls';
import NativeItemControls from './NativeItemControls';
import {hasBindings,hasDataReads,blockSources,changeBinding,changeItemBinding,dropElementBindingsInside,changeRepeat,changeCardRepeat,validResolvedTree,itemBindingSchema,itemRouteBindingSchema,itemBindingNodeTypes,type NativeBinding,type NativeItemBinding,type NativeRouteItemBinding,type NativeRepeatPlan,type NativeCardSlots,type NativeCardRepeatPlan} from './nativeBindings';
import {needsWiderApproval} from './connectedApproval';
import {updatedPageTitles,pageTitlesKey} from './pageTitles';
import {readDraft,writeDraft,clearDraft} from './nativeDraftCache';
import { useEffect, useRef, useState } from 'react';
import { changeStructure, childTypes, newNativeId, type StructureEdit } from './nativeStructure';
import { readableName, readableType, typeName } from './nativePresets';
import { noticeClass, refusalNotice, type NoticeLevel } from './studioNotice';
const AR_TYPES:Record<string,string>={page:'صفحة',section:'قسم',columns:'صف أعمدة',column:'عمود',heading:'عنوان',text:'نص',image:'صورة',button:'زر',divider:'فاصل',spacer:'مسافة',gallery:'معرض',cards:'بطاقات',form:'نموذج',video:'فيديو',map:'خريطة',list:'قائمة',quote:'اقتباس',icon:'أيقونة'};
const arType=(tp:string)=>AR_TYPES[tp]?t(AR_TYPES[tp]):typeName(tp);
import NativeDragCanvas from './NativeDragCanvas';
import NativeContentControls from './NativeContentControls';
import NativeLibrary from './NativeLibrary';
import SitePagesPanel from './SitePagesPanel';
import NativeChrome from './NativeChrome';
import LibraryOverview from './LibraryOverview';
import { setShopPreviewFetcher } from './shopPreview';
import { createSitePagesClient, mergeSiteSettings, type PageDetail, type PublicAccess, type Revision,type DraftSnapshot, SiteApiError } from './sitePages';
import { createMediaClient, registerMediaClient } from './mediaLibrary';
import {safeNativeUrl, assertNativeTree, nativeTreeKey, nativeChange, nativeNodes, nativeUndo, nativeRedo, nativeSettingChoices, nativeSettingUrls, type NativeHistory, type NativeEdit, type NativeDevice } from './nativeTree';
import TreePreview, { type ThemeSpec } from './treerender';
import type {PageNode} from './pagetree';
import {cardRowIsSolo} from './nativeCards';
import { createOperationGate } from './saveState';
import {t,getUILang,useUILang,setUILang,uiDir,type UILang} from './uiStrings';
import {settingLabel,tokenLabel} from './settingLabels';
import PublishStatus from './PublishStatus';
import {confirmAction} from './confirmDialog';

function arPreflight(detail:string):string{
 const urls=detail.match(/https?:\/\/[^\s,]+/g)||[];
 const host=(detail.match(/only allow addresses on ([^\s.]+[^\s.]*)/)||[])[1];
 const list=urls.length?urls.join(t('، ')):t('عناوين خارجية');
 if(detail.startsWith('This page cannot be published for the public test host'))return getUILang()==='en'?`This page has external addresses (${list}) and cannot be published on the public test host. Public pages on the trial domain only allow addresses on ${host?host+' ':''}or relative links, plus WhatsApp, Google Maps, Facebook and Instagram links and phone or email links. Replace or remove them and publish again. The previously published version is unchanged.`:`الصفحة دي فيها عناوين خارجية (${list}) ومينفعش تتنشر على مضيف الاختبار العام. الصفحات العامة في النطاق التجريبي بتسمح بس بعناوين على ${host?host+' ':''}أو روابط نسبية، ولينكات واتساب وخرايط جوجل وفيسبوك وإنستجرام والتليفون والإيميل. بدّلها أو شيلها وانشر تاني. النسخة المنشورة السابقة زي ما هي.`;
 if(detail.startsWith('This page cannot be made public'))return getUILang()==='en'?`This page has external addresses (${list}) and cannot be made public right now. Only ${host?host+' ':''}addresses, relative links, and WhatsApp, Google Maps, Facebook, Instagram, phone or email links are allowed. Edit the page, publish it again, then enable public access. The page stays private until then.`:`الصفحة دي فيها عناوين خارجية (${list}) ومينفعش تتاح للعامة دلوقتي. المسموح بس عناوين ${host?host+' ':''}أو روابط نسبية، ولينكات واتساب وخرايط جوجل وفيسبوك وإنستجرام والتليفون والإيميل. عدّل الصفحة وانشرها تاني وبعدين فعّل الإتاحة العامة. الصفحة بتفضل خاصة لحد كده.`;
 if(detail.startsWith('This address is public under a managed connected-data activation'))return getUILang()==='en'?'This address is public under a managed connected-data activation. The ordinary availability toggle cannot change a managed activation; its current state is unchanged.':'العنوان ده متاح للعامة تحت تفعيل بيانات متصلة مُدار. زر الإتاحة العادي مبيغيرش تفعيل مُدار؛ حالته الحالية زي ما هي.';
 if(detail.startsWith('This address has a managed connected-data activation'))return getUILang()==='en'?'This address has a managed connected-data activation, currently disabled. Re-enabling public access needs the separately approved operation; the ordinary toggle leaves it unchanged.':'العنوان ده عليه تفعيل بيانات متصلة مُدار، متوقف حاليًا. إعادة تفعيل الإتاحة العامة محتاجة العملية المعتمدة بشكل منفصل؛ الزر العادي بيسيبه زي ما هو.';
 if(detail.startsWith('Pages that read business data cannot be made public'))return getUILang()==='en'?'This page reads business data, so the ordinary toggle cannot make it public. Approve connected-data access in the section above instead; the page stays private until you do.':'الصفحة دي بتقرا بيانات من شغلك، فزر الإتاحة العادي مش هيفتحها للعامة. وافق على عرض البيانات المتصلة من القسم اللي فوق؛ الصفحة بتفضل خاصة لحد ما توافق.';
 if(detail.startsWith('This page is public in synthetic scope'))return getUILang()==='en'?'This page is public in synthetic scope, which cannot serve connected data. Approve connected data for this page (that replaces the synthetic activation), then publish again. The previously published version is unchanged.':'الصفحة دي متاحة للعامة في النطاق التجريبي، وده مبيقدمش بيانات متصلة. اعتمد البيانات المتصلة للصفحة دي (ده بيستبدل التفعيل التجريبي)، وبعدين انشر تاني. النسخة المنشورة السابقة زي ما هي.';
 if(detail.startsWith('The edited page reads data sources beyond the approved public set')){const m=detail.match(/\(([^)]+)\)/);const srcs=m?m[1]:'';return getUILang()==='en'?`The edited page reads data sources beyond the approved public set (${srcs}). Publishing was refused before any change. Approve connected data for this page to widen it, then publish again; the previously published page is unchanged.`:`الصفحة المعدّلة بتقرا مصادر بيانات زيادة عن المجموعة العامة المعتمدة (${srcs}). النشر اترفض قبل أي تغيير. وافق على البيانات المتصلة للصفحة دي عشان توسّعها، وبعدين انشر تاني؛ النسخة المنشورة السابقة زي ما هي.`;}
 if(detail.startsWith('A data source on this page is not currently exposable'))return getUILang()==='en'?detail:'مصدر بيانات على الصفحة دي مش متاح للعرض العام دلوقتي. راجع موافقة واختيار عرض الوحدة من إعدادات الموقع، وبعدين وافق تاني.';
 if(detail.startsWith('Connected-data audience wording changed'))return getUILang()==='en'?'The approval wording changed since this dialog opened. Close it and open publishing again before approving.':'صيغة الموافقة اتغيرت من ما فتحت النافذة دي. اقفلها وافتح النشر من جديد قبل الموافقة.';
 return '';
}
// Mirrors service.bound_sources: the module.source pairs a published tree reads,
// from scalar/item bindings, repeat plans and card plans, every language.
function collectBoundSources(node:PageNode):string[]{
 const found=new Set<string>();
 const add=(p:unknown)=>{if(p&&typeof p==='object'){const b=p as {module?:unknown;source?:unknown};if(typeof b.module==='string'&&typeof b.source==='string')found.add(`${b.module}.${b.source}`);}};
 const visit=(n:PageNode)=>{
  const bindings=n.bindings as {content?:Record<string,Record<string,unknown>>}|undefined;
  if(bindings?.content)for(const fields of Object.values(bindings.content))if(fields&&typeof fields==='object')for(const b of Object.values(fields))add(b);
  for(const key of ['repeat','card'] as const){const plan=n[key] as {content?:Record<string,unknown>}|undefined;if(plan&&typeof plan==='object'){add(plan);if(plan.content&&typeof plan.content==='object')for(const p of Object.values(plan.content))add(p);}}
  (n.children??[]).forEach(visit);
 };
 visit(node);
 return [...found].sort();
}
export function studioLayoutClass(panel:string|null, selectedId:string|undefined, pageId:string|undefined){
 // The layout state the CSS keys the inspector's column off. The inspector is visible
 // whenever no rail panel is open and something is selected, and the page itself counts:
 // selecting the page root used to leave this class off, so the grid kept two tracks and
 // the panel was laid into the canvas track, full width, painting over the page it edits.
 // The class now follows the panel's own visibility, whatever is selected.
 void pageId;
 const inspector = !panel && !!selectedId;
 return [panel?'tools-open':'', inspector?'selection-open':''].filter(Boolean).join(' ');
}

export default function NativeStudio({apiBase='/__studio/api',previewLabel:_previewLabel,onHome}:{apiBase?:string;previewLabel?:string;onHome?:()=>void}={}){
  const uiLang=useUILang();
  const api=useRef(createSitePagesClient({baseUrl:apiBase})).current;
  useEffect(()=>{setShopPreviewFetcher((n,language,device)=>api.shopBlockPreview(n,language,device));return()=>setShopPreviewFetcher(null)},[api]);
  useEffect(()=>{registerMediaClient(createMediaClient({baseUrl:apiBase}));return()=>registerMediaClient(null);},[apiBase]);
  const [history,setHistory]=useState<NativeHistory|null>(null);
  const [page,setPage]=useState<PageDetail|null>(null);
  const [selected,setSelected]=useState('');
  const [hintDismissed,setHintDismissed]=useState(false);
  const [libraryView,setLibraryView]=useState<'overview'|'pages'>('overview');
  const [previewTheme,setPreviewTheme]=useState<ThemeSpec|undefined>();
  const [designIntent,setDesignIntent]=useState<{id:string}>();
  const [assetIntent,setAssetIntent]=useState<{kind:'block'|'template';id:string}>();
  const [sharedDirty,setSharedDirty]=useState(false);
  const [chromeTarget,setChromeTarget]=useState<{part:'header'|'footer'|'design'}>({part:'header'});
  const [motionReplay,setMotionReplay]=useState(0);
  const [moduleDirty,setModuleDirty]=useState(false);
  const [panel,rawSetPanel]=useState<'add'|'layers'|'templates'|'explorer'|'motion'|'chrome'|'connect'|null>(()=>new URLSearchParams(location.search).get('panel')==='data'?'connect':null);
  const setPanel=async(next:typeof panel)=>{if(panel==='connect'&&next!=='connect'&&moduleDirty&&!await confirmAction(t('تسيب إعدادات ربط البيانات اللي ما اتحفظتش؟ القيم المحفوظة زي ما هي.')))return;if(next!=='connect')setModuleDirty(false);rawSetPanel(next)};
   const [pageId,setPageId]=useState(()=>new URLSearchParams(location.search).get('page')??'');
  const loadedOnce=useRef(false);
  // The page opens in the owner's language when it has it (pickContentLanguage keeps it on first load).
  const [lang,setLang]=useState<'en'|'ar'>(()=>getUILang()==='ar'?'ar':'en');
  const [device,setDevice]=useState<NativeDevice>(()=>window.innerWidth<700?'mobile':'desktop');
  const [zoomMode,setZoomMode]=useState<'fit'|'full'>('fit');
  const [canvasW,setCanvasW]=useState(0);
  const canvasRef=useRef<HTMLElement|null>(null);
  useEffect(()=>{const el=canvasRef.current;if(!el)return;const measure=()=>setCanvasW(el.clientWidth);measure();const ro=new ResizeObserver(measure);ro.observe(el);return()=>ro.disconnect()},[]);
  const frameW=device==='desktop'?1440:device==='tablet'?768:390;
  const zoom=zoomMode==='fit'&&canvasW?Math.min(1,Math.max(0.2,(canvasW-52)/frameW)):1;
  const [previewOnly,setPreviewOnly]=useState(false);
  const [dragging,setDragging]=useState(false);
  useEffect(()=>{const change=(e:Event)=>setDragging(!!(e as CustomEvent).detail);addEventListener('native-drag-state',change);return()=>removeEventListener('native-drag-state',change)},[]);
  const [noticeState,setNoticeState]=useState<{text:string;level:NoticeLevel}>({text:'Loading an explicit backend page. No browser-project fallback.',level:'routine'});
  const notice=noticeState.text;
  const setNotice=(text:string,level:NoticeLevel='routine')=>setNoticeState({text,level});
  const [saved,setSaved]=useState('');
  const [titles,setTitles]=useState<Record<string,string>>({}),[savedTitles,setSavedTitles]=useState<Record<string,string>>({});
  const [titleOpen,setTitleOpen]=useState(false),[titleValue,setTitleValue]=useState(''),[titleError,setTitleError]=useState('');
  const [titleLanguage,setTitleLanguage]=useState<'en'|'ar'>(()=>getUILang()==='ar'?'ar':'en');
  const [busy,setBusy]=useState(false);
  const [theme,setTheme]=useState<ThemeSpec|undefined>();
  const [themeBase,setThemeBase]=useState<ThemeSpec|undefined>();
  // The shop's categories, for the storefront header bar and footer (the public route passes the same).
  const [shopCats,setShopCats]=useState<{label:string;href:string}[]|null>(null);
  
  const [conflict,setConflict]=useState(false);
  const [error,setError]=useState('');
  const gate=useRef(createOperationGate());
  const current=useRef(history);current.current=history;
  const key=history?nativeTreeKey(history.tree):'';
  const [dataRevision,setDataRevision]=useState(0);
  const [tbPos,setTbPos]=useState<{top:number;left:number}|null>(null);
  const [publishOpen,setPublishOpen]=useState(false);
  const [pubBusy,setPubBusy]=useState(false);
  const [pubDone,setPubDone]=useState(false);
  const [pubError,setPubError]=useState('');
  const [pubRefusal,setPubRefusal]=useState('');
  // A refusal that names a wider data-source set than the page's approval covers is
  // actionable: the same approval the first-publish flow offers belongs right here, so the
  // owner does not have to find the connected-data section (which this dialog does not even
  // render once access is on) or disable and re-enable public access.
  const [pubApprove,setPubApprove]=useState(false);
  const pubCardRef=useRef<HTMLDivElement|null>(null);
  useEffect(()=>{if(pubRefusal)pubCardRef.current?.scrollTo({top:0,behavior:'smooth'})},[pubRefusal]);
  const [pubAccess,setPubAccess]=useState<PublicAccess|null>(null);
  const [pubPages,setPubPages]=useState<{slug:string;status?:string;is_home?:boolean}[]>([]);
  const [revisions,setRevisions]=useState<Revision[]>([]);
  const [snapshots,setSnapshots]=useState<DraftSnapshot[]>([]);
  const [resolved,setResolved]=useState<{key:string;tree:PageNode}|null>(null),[dataError,setDataError]=useState('');
  // A listing-mode card column pages the catalogue; the canvas always shows page one and
  // states how many pages there are, so an author sees the grid they are shipping.
  const [listing,setListing]=useState<{page:number;pages:number}|null>(null);
  const dynamic=!!history&&hasBindings(history.tree);
  const resolutionKey=key+'|'+lang+'|'+device+'|'+dataRevision;
  useEffect(()=>{
    if(!history||!dynamic){setResolved(null);setDataError('');setListing(null);return;}
    let cancelled=false;setDataError('');
    const timer=setTimeout(()=>{api.previewData(history.tree,lang,device).then(result=>{
      if(cancelled)return;
      // The editor's own projection check. Its message is internal vocabulary, so it never
      // reaches the screen: the owner gets one sentence naming the operator, and the detail
      // goes to the console for whoever runs the tenant.
      try{assertNativeTree(result.tree);if(hasBindings(result.tree)||!validResolvedTree(history.tree,result.tree,lang))throw Error('Unverified preview projection.');}
      catch(e){const detail=e instanceof Error&&e.message?e.message:'Unverified preview projection.';console.error('[studio preview] the editor rejected its own projected tree:',detail);setResolved(null);setListing(null);setDataError(previewFailure(detail,getUILang()==='ar',true));return}
      setListing(result.listing??null);
      setResolved({key:resolutionKey,tree:result.tree});
    }).catch((e:{detail?:string;message?:string})=>{if(!cancelled){setResolved(null);
      // The reason used to be thrown away here, which left an owner with a blank canvas and
      // no idea what to fix. Show what the server said, and when the draft holds a product
      // card say plainly that the card is the thing that could not resolve.
      const reason=(e&&typeof e.detail==='string'&&e.detail.trim())||(e&&typeof e.message==='string'&&e.message.trim())||'';
      setDataError(previewFailure(reason,getUILang()==='ar'))}})},350);
    return()=>{cancelled=true;clearTimeout(timer)};
  },[resolutionKey,dynamic]);
  const bindingChange=(binding:NativeBinding|null)=>{
    if(!history||!node)return;
    try{const tree=changeBinding(history.tree,node.id,lang,binding);assertNativeTree(tree);setHistory({tree,past:[...history.past.slice(-29),history.tree],future:[]});}catch(e){const n=refusalNotice(e,'Binding refused.');setNotice(n.text,n.level)}
  };
  const itemBindingChange=(binding:NativeItemBinding|NativeRouteItemBinding|null)=>{
    if(!history||!node)return;
    try{const tree=changeItemBinding(history.tree,node.id,lang,binding);assertNativeTree(tree);setHistory({tree,past:[...history.past.slice(-29),history.tree],future:[]});}catch(e){const n=refusalNotice(e,'Binding refused.');setNotice(n.text,n.level)}
  };
  const repeatChange=(plan:NativeRepeatPlan|null)=>{
    if(!history||!node)return;
    try{const tree=changeRepeat(history.tree,node.id,lang,plan);assertNativeTree(tree);setHistory({tree,past:[...history.past.slice(-29),history.tree],future:[]});}catch(e){const n=refusalNotice(e,'Repeat refused.');setNotice(n.text,n.level)}
  };
  const cardRepeatChange=(slots:NativeCardSlots,plan:NativeCardRepeatPlan|null)=>{
    if(!history||!node)return;
    try{const tree=changeCardRepeat(history.tree,node.id,lang,slots,plan);assertNativeTree(tree);setHistory({tree,past:[...history.past.slice(-29),history.tree],future:[]});}catch(e){const n=refusalNotice(e,'Repeat refused.');setNotice(n.text,n.level)}
  };
  const cardChange=(plan:CardConnection|null)=>{
    if(!history||!node)return;
    try{
      // The card fills its own name, price and picture: element connections made on those
      // children first (the way an owner tries it before finding the card source) are dropped
      // with the card, and said so, instead of refusing the card. Undo brings them back.
      const {tree:base,dropped}=plan?dropElementBindingsInside(history.tree,node.id):{tree:history.tree,dropped:0};
      const tree=changeCard(base,node.id,lang,plan);assertNativeTree(tree);setHistory({tree,past:[...history.past.slice(-29),history.tree],future:[]});
      if(dropped)setNotice(t('العناصر اللي جوه الكارت بقت بتاخد بياناتها من الكارت، فاتشال ربطها الخاص. تراجع بيرجّعه.'),'important');
    }catch(e){const n=refusalNotice(e,'Product card refused.');setNotice(n.text,n.level)}
  };
  const titlesDirty=pageTitlesKey(titles)!==pageTitlesKey(savedTitles);
  const titleInputDirty=titleOpen&&titleValue!==(titles[titleLanguage]??'');
  const dirty=key!==saved||titlesDirty||titleInputDirty;
  useEffect(()=>{
    const viewport=window.visualViewport;
    const syncViewport=()=>document.documentElement.style.setProperty('--studio-visible-height',`${viewport?.height??window.innerHeight}px`);
    syncViewport();viewport?.addEventListener('resize',syncViewport);
    return()=>{viewport?.removeEventListener('resize',syncViewport);document.documentElement.style.removeProperty('--studio-visible-height')};
  },[]);
  useEffect(()=>{
    if(window.innerWidth>=700||!selected||selected===history?.tree.id)return;
    requestAnimationFrame(()=>{const canvas=document.querySelector('.studio-canvas'),el=document.getElementById(selected);if(canvas&&el){const a=canvas.getBoundingClientRect(),b=el.getBoundingClientRect();canvas.scrollBy({top:b.top-a.top-120,behavior:'instant'});}});
  },[selected]);
  useEffect(()=>{
    let cancelled=false;
    (async()=>{
      try{
        const id=pageId;if(!id){setPanel('explorer');setNotice('Choose a page to edit, or create a new one.');return}
        const detail=await api.getPage(id);if(cancelled)return;
        if(detail.id!==id)throw Error('Backend returned a different page identity.');
        if(!/^[0-9a-f]{64}$/.test(detail.edit_token??''))throw Error('Backend has no native conflict-protection token. Update the backend before editing.');
        if(detail.status==='archived')throw Error('Archived page is read-only.');
        const tree=detail.draft_tree??detail.published_tree;if(!tree)throw Error('This editor needs an existing supported tree.');
        assertNativeTree(tree);
        try {const settings=await api.getSettings();if(cancelled)return;setTheme(structuredClone(settings.resolved??settings.value));setThemeBase(settings.base);}
        catch {if(cancelled)return;}
        if(typeof api.shopCategories==='function')api.shopCategories().then(r=>{if(!cancelled)setShopCats(r.items)}).catch(()=>{});
        setPage(detail);setTitles(detail.titles);setSavedTitles(detail.titles);setTitleOpen(false);
        // Unsaved work outranks the server copy: if this page has a cached draft that differs
        // from what was last saved, restore it with its undo stack instead of dropping it.
        const serverKey=nativeTreeKey(tree),cached=readDraft(id),restore=cached&&cached.key!==serverKey?cached:null;
        setHistory(restore?{tree:restore.tree as never,past:(restore.past??[]) as never,future:[]}:{tree:structuredClone(tree),past:[],future:[]});setSaved(serverKey);setSelected((restore?((restore.tree as {id:string}).id):tree.id));
        setLang(previous=>pickContentLanguage(Object.keys(detail.titles),previous,!loadedOnce.current));loadedOnce.current=true;setNotice('Native tree loaded. IDs, other languages and untouched fields are preserved. '+(apiBase==='/__studio/api'?'Local test backend only.':'Workspace backend: saves go to this workspace.'));
      }catch(e){if(!cancelled)setError(e instanceof Error?e.message:'Load failed. Source is protected.');}
    })();return()=>{cancelled=true};
  },[pageId]);
  // Mirror every edit into the local cache so nothing the author has not saved can vanish.
  useEffect(()=>{if(!pageId||!history)return;const key=nativeTreeKey(history.tree);if(key===saved){clearDraft(pageId);return;}writeDraft(pageId,{key,tree:history.tree,past:history.past,future:history.future,at:Date.now()});},[pageId,history,saved]);
  useEffect(()=>{
    if(!busy&&!moduleDirty&&(!key||!dirty))return;
    const warn=(e:BeforeUnloadEvent)=>{e.preventDefault();e.returnValue=''};
    addEventListener('beforeunload',warn);return()=>removeEventListener('beforeunload',warn);
  },[key,saved,busy,titlesDirty,titleInputDirty,moduleDirty]);
  const edit=(operation:NativeEdit)=>{
    if(!history)return;
    try{setHistory(nativeChange(history,operation));setNotice('Unsaved native tree edit. No project reconstruction.');}catch(e){setNotice(`Edit refused: ${e instanceof Error?e.message:'unsupported operation'}`);}
  };
  const structure=(operation:StructureEdit,confirmed=false)=>{
    if(!history)return;
    if(operation.kind==='template'&&!confirmed){void confirmAction(t('تبدّل محتوى الصفحة بالقالب؟ اسم الصفحة وشكل الموقع المشترك زي ما هما. «تراجع» بيرجّع المحتوى القديم قبل ما تمشي.')).then(ok=>{if(ok)structure(operation,true)});return;}
    try{const next=changeStructure(history,operation);setHistory(next);if(operation.kind==='insert')setSelected(operation.id);else if(operation.kind==='remove')setSelected(next.tree.id);else if(operation.kind==='template'){setLang('en');setSelected(next.tree.id);setPanel(null);}else if(operation.kind==='preset'){setSelected(next.tree.children![operation.index??next.tree.children!.length-1].id);setPanel(null);}setNotice('Unsaved structure edit. Existing node IDs retained. Column-count changes are limited to the edited row.');}
    catch(e){setNotice(`Structure edit refused: ${e instanceof Error?e.message:'unsupported operation'}`,'important')}
  };
  const save=async()=>saveFrom(history);
  const saveFrom=async(start:typeof history)=>{
    if(!start||!page||conflict||!gate.current.start())return;
    // Whatever an accepted link field is showing is what gets saved. The fields commit on
    // blur, so a value filled without a blur (bulk fill, paste then keyboard-save) used to
    // be dropped and the previous address saved instead. Read them here, before the
    // snapshot is taken, and refuse only what the field itself refuses.
    let base=start;
    document.querySelectorAll<HTMLInputElement>('input[data-native-field][data-node-id]').forEach(input=>{
      const id=input.dataset.nodeId,field=input.dataset.field,fieldLang=input.dataset.lang;
      const value=input.value.trim();
      if(!id||!field||(fieldLang!=='ar'&&fieldLang!=='en')||!value)return;
      if(!safeNativeUrl(value,field==='src'))return;
      try{base=nativeChange(base,{kind:'content',id,lang:fieldLang,field,value});}catch{/* the tree refused it; keep what it holds */ }
    });
    if(base!==current.current)setHistory(base);
    const snapshot=structuredClone(base.tree),snapshotKey=nativeTreeKey(snapshot),titleSnapshot=structuredClone(titles);setBusy(true);setNotice('Saving native tree snapshot...');
    try{
      const detail=await api.saveTreeDraft(page.id,snapshot,page.edit_token,titleSnapshot);
      if(!/^[0-9a-f]{64}$/.test(detail.edit_token??'')||detail.status==='archived'||detail.id!==page.id||nativeTreeKey(detail.draft_tree)!==snapshotKey||pageTitlesKey(detail.titles)!==pageTitlesKey(titleSnapshot))throw Error('Backend response differs from the submitted tree. Save not verified.');
      setPage(detail);setSaved(snapshotKey);clearDraft(page.id);setSavedTitles(titleSnapshot);setNotice(nativeTreeKey(current.current?.tree)===snapshotKey?'Page saved. Your live website has not changed.':'Earlier native snapshot saved. Newer edits remain unsaved.');
    }catch(e){if(e instanceof SiteApiError&&e.isConflict)setConflict(true);setNotice(`Native save failed or unverified: ${e instanceof Error?e.message:'unreachable'}. Editor copy retained.`);}
    finally{gate.current.finish();setBusy(false);}
  };
  // «احذف العنوان المكرر»: the block's own title goes in every language, in one undo step, and
  // the page is saved so it can be published right away.
  const dropDuplicateTitle=async()=>{
    if(!history)return;
    const dup=duplicateTitle(history.tree,lang);if(!dup)return;
    let tree:PageNode;
    try{tree=withoutBlockTitle(history.tree,dup.blockId)}catch(e){setPubError(e instanceof Error?e.message:t('مقدرناش نشيل العنوان.'));return}
    const next={tree,past:[...history.past.slice(-29),history.tree],future:[]};
    setHistory(next);
    await saveFrom(next);
  };
  // «ضيف خانة الموبايل»: the contact form asks for an optional phone, in one undo step, saved.
  const addContactPhone=async()=>{
    if(!history||!formsWithoutPhone(history.tree).length)return;
    let tree:PageNode;
    try{tree=withContactPhone(history.tree)}catch(e){setPubError(e instanceof Error?e.message:t('مقدرناش نضيف خانة الموبايل.'));return}
    const next={tree,past:[...history.past.slice(-29),history.tree],future:[]};
    setHistory(next);
    await saveFrom(next);
  };
  const openPublish=async()=>{
    if(!page)return;
    setPublishOpen(true);setPubDone(false);setPubError('');setPubRefusal('');setPubApprove(false);
    try{const [acc,revs,snaps,listed]=await Promise.all([api.getPublicAccess(page.id),api.listRevisions(page.id),api.listDraftSnapshots(page.id),api.listPages()]);setPubAccess(acc);setRevisions(revs.items);setSnapshots(snaps.items);setPubPages(Array.isArray(listed.items)?listed.items:[])}
    catch{setPubAccess(null);setRevisions([]);setSnapshots([]);setPubPages([])}
  };
  const approveAndPublish=async()=>{
    if(!page||pubBusy)return;
    setPubBusy(true);
    try{
      // The approval records the source set of the published tree and the draft as they are
      // now; publish then re-checks that what it is about to publish is inside that set, so a
      // draft that grows another source afterwards is refused and asked again.
      await api.setConnectedDataAccess(page.id,true,api.connectedDataAudienceVersion);
      setPubApprove(false);
      setPubBusy(false);
      await doPublish();
      return;
    }catch(e){setPubRefusal(e instanceof SiteApiError?e.message:t('تعذّر اعتماد البيانات. حاول تاني.'))}
    finally{setPubBusy(false)}
  };
  const doPublish=async()=>{
    if(!page||pubBusy)return;
    setPubBusy(true);setPubError('');setPubRefusal('');setPubApprove(false);
    try{
      const detail=await api.publish(page.id);
      if(detail.id!==page.id||!detail.published)throw Error('Publish response could not be verified.');
      setPage(detail);
      const [acc,revs,snaps]=await Promise.all([api.getPublicAccess(page.id),api.listRevisions(page.id),api.listDraftSnapshots(page.id)]);setPubAccess(acc);setRevisions(revs.items);setSnapshots(snaps.items);setPubDone(true);
    }catch(e){const d=e instanceof SiteApiError?(e.detail||''):'';
      // Both refusals have the same fix: approve connected data for this page, which records
      // the source set of the published tree and the draft, then publish inside it.
      setPubApprove(e instanceof SiteApiError&&e.isConflict&&(d.startsWith('The edited page reads data sources beyond the approved public set')||d.startsWith('This page is public in synthetic scope')));setPubRefusal(e instanceof SiteApiError?(e.isAuth?t('انتهت الجلسة. سجّل دخول من جديد، تغييراتك المحفوظة زي ما هي.'):e.isForbidden?t('الحساب ده مش من حقه ينشر الصفحة دي.'):e.isConflict?(arPreflight(e.detail||'')||t('النشر اترفض: ')+(e.detail||t('تعارض مع الحالة الحالية.'))):e.isInvalid?(arPreflight(e.detail||'')||t('النشر اترفض في مراجعة ما قبل النشر. المسودة محفوظة والنسخة المنشورة زي ما هي.')):e.message):t('تعذّر النشر. حاول تاني.'));}
    finally{setPubBusy(false)}
  };
  const togglePublic=async()=>{
    if(!page||!pubAccess||pubBusy)return;
    setPubBusy(true);setPubError('');
    try{setPubAccess(await api.setPublicAccess(page.id,!pubAccess.enabled))}
    catch(e){setPubError(e instanceof SiteApiError?(e.isForbidden?t('الحساب ده مش من حقه يغيّر الإتاحة.'):e.isConflict?(arPreflight(e.detail||'')||t('الإتاحة العامة اترفضت. الصفحة بتفضل خاصة.')):e.isInvalid?(arPreflight(e.detail||'')||t('مراجعة ما قبل النشر رفضت الإتاحة العامة. الصفحة بتفضل خاصة.')):t('تعذّر تغيير الإتاحة. حاول تاني.')):t('تعذّر تغيير الإتاحة. حاول تاني.'))}
    finally{setPubBusy(false)}
  };
  const publishedBound=!!page?.published&&!!page.published_tree&&hasDataReads(page.published_tree);
  const publishedSources=publishedBound?[...new Set([...collectBoundSources(page.published_tree as PageNode),...blockSources(page.published_tree as PageNode)])].sort():[];
  const toggleConnected=async(enable:boolean)=>{
    if(!page||pubBusy)return;
    setPubBusy(true);setPubError('');
    try{setPubAccess(await api.setConnectedDataAccess(page.id,enable,api.connectedDataAudienceVersion))}
    catch(e){setPubError(e instanceof SiteApiError?(e.isAuth?t('انتهت الجلسة. سجّل دخول من جديد.'):e.isForbidden?t('الحساب ده مش من حقه يغيّر إتاحة البيانات.'):(arPreflight(e.detail||'')||(e.isConflict?t('اتاحة البيانات اترفضت: ')+(e.detail||''):e.isInvalid?t('مراجعة العرض العام رفضت: ')+(e.detail||''):e.message))):t('تعذّر تغيير إتاحة البيانات. حاول تاني.'))}
    finally{setPubBusy(false)}
  };
  const widerApprovalNeeded=needsWiderApproval(publishedSources,pubAccess);
  // A listing-mode card reads the whole catalogue, so the in-place approval has to say
  // that: products added later appear without a new approval, and an owner must not be
  // surprised by one they add next month (parent, 2026-12-10).
  const listingApproval=!!page&&(hasListing(page.draft_tree as PageNode)||(!!page.published_tree&&hasListing(page.published_tree as PageNode)));
  const connectedSection=publishedBound&&pubAccess?<div className="mz-connected-access">
    <strong>{t('بيانات من شغلك على الصفحة')}</strong>
    {pubAccess.connected_data&&!widerApprovalNeeded?<>
      <p>{pubAccess.enabled?t('الصفحة دي متاحة للعامة ببياناتها المتصلة. أي حد يفتح العنوان يشوف البيانات دي من غير تسجيل دخول. المصادر المعتمدة:'):t('بيانات الصفحة دي معتمدة للعرض العام، بس الإتاحة متوقفة دلوقتي - العنوان مش بيفتح للزوار. المصادر المعتمدة:')}</p>
      <ul>{(pubAccess.sources??[]).map(s=><li key={s}><code dir="ltr">{s}</code></li>)}</ul>{listingApproval&&<p className="hint">{t('الموافقة دي بتشمل كتالوج المنتجات كله للعرض العام، بما في ذلك المنتجات اللي هتضيفها بعد كده.')}</p>}
      {!pubAccess.enabled&&<p className="hint">{t('الإتاحة العامة متوقفة دلوقتي. تشغيلها تاني محتاج موافقة جديدة على نفس المصادر المعتمدة.')}</p>}
      {!pubAccess.enabled&&<button className="mz-btn primary" disabled={pubBusy} onClick={()=>void toggleConnected(true)}>{t('أوافق، خلّي البيانات دي عامة')}</button>}
      <button className="mz-btn ghost" disabled={pubBusy} onClick={()=>void toggleConnected(false)}>{t('وقّف عرض البيانات للعامة')}</button>
    </>:<>
      <p>{t('الصفحة دي بتعرض بيانات من شغلك. الموافقة بتخلي أي حد يفتح العنوان يشوف البيانات دي من غير تسجيل دخول. المصادر اللي هتتاح بالظبط:')}</p>
      <ul>{publishedSources.map(s=><li key={s}><code dir="ltr">{s}</code></li>)}</ul>{listingApproval&&<p className="hint">{t('الموافقة دي بتشمل كتالوج المنتجات كله للعرض العام، بما في ذلك المنتجات اللي هتضيفها بعد كده.')}</p>}
      <p className="hint">{t('لو عدّلت الصفحة وضفت مصادر جديدة بعد الموافقة، النشر هيرفض لحد ما توافق على المجموعة الجديدة من هنا.')}</p>
      <button className="mz-btn primary" disabled={pubBusy} onClick={()=>void toggleConnected(true)}>{t('أوافق، خلّي البيانات دي عامة')}</button>
    </>}
  </div>:null;
  // A rollback or a snapshot restore replaces the draft on the server, so the editor has to adopt
  // the detail the response carries. openPage() refuses the page that is already open, which left
  // the pre-restore edit_token in state: the next save was refused with 409 "page changed in
  // another session" and the author lost the edit they had just made.
  const adoptRestoredDraft=(detail:Awaited<ReturnType<typeof api.getPage>>)=>{
    const tree=detail.draft_tree??detail.published_tree;
    if(!tree)throw Error('This editor needs an existing supported tree.');
    assertNativeTree(tree);
    clearDraft(detail.id);
    const serverKey=nativeTreeKey(tree);
    setPage(detail);setTitles(detail.titles);setSavedTitles(detail.titles);setTitleOpen(false);setConflict(false);
    setHistory({tree:structuredClone(tree),past:[],future:[]});setSaved(serverKey);setSelected(tree.id);
  };
  const doRollback=async(rid:string)=>{
    if(!page||pubBusy||!await confirmAction(t('رجّع النسخة دي للمسودة؟ مسودتك الحالية هتتستبدل بمحتوى النسخة المختارة. النسخة العامة مش بتتغير غير بعد ما تنشر من تاني.')))return;
    setPubBusy(true);setPubError('');
    try{
      const detail=await api.rollback(page.id,rid);
      if(detail.id!==page.id)throw Error('Rollback response could not be verified.');
      adoptRestoredDraft(detail);
      setPublishOpen(false);
      setNotice(t('النسخة اترجعت للمسودة، والمحرر بقى على المحتوى المسترجع. النسخة العامة زي ما هي لحد ما تنشر.'));
    }catch(e){setPubError(e instanceof SiteApiError?(e.isForbidden?t('الحساب ده مش من حقه يرجّع النسخ.'):e.message):t('تعذّر الترجيع. حاول تاني.'))}
    finally{setPubBusy(false)}
  };
  const doRestoreSnapshot=async(sid:string,label:string)=>{
    if(!page||pubBusy)return;
    if(!await confirmAction(t('ترجّع المسودة لحالتها في ')+label+t('؟ المسودة الحالية هتتستبدل، وهتتحفظ كنسخة تقدر ترجعها. الصفحة العامة مش بتتغير غير بعد ما تنشر من تاني.')))return;
    setPubBusy(true);setPubError('');
    try{
      const detail=await api.restoreDraftSnapshot(page.id,sid);
      if(detail.id!==page.id)throw Error('Restore response could not be verified.');
      adoptRestoredDraft(detail);
      setPublishOpen(false);
      setNotice(t('المسودة رجعت للحالة المختارة، والمحرر بقى عليها. الصفحة العامة زي ما هي لحد ما تنشر.'));
    }catch(e){setPubError(e instanceof SiteApiError?(e.isForbidden?t('الحساب ده مش من حقه يرجّع المسودات.'):e.message):t('تعذّر الترجيع. حاول تاني.'))}
    finally{setPubBusy(false)}
  };
  const urlLine=(u:string)=><span dir="ltr" className="mz-url">{u.split('/').map((seg,i)=><span key={i}>{i>0?'/':''}{seg}<wbr/></span>)}</span>;
  const renamed=(detail:PageDetail)=>{
    if(!page||detail.id!==page.id)return;
    setPage(detail);setTitles(detail.titles);setSavedTitles(detail.titles);setTitleOpen(false);
  };
  const openPage=async(id:string)=>{
    if(busy||id===pageId)return;
    if(moduleDirty&&!await confirmAction(t('تسيب إعدادات ربط البيانات اللي ما اتحفظتش وتفتح الصفحة دي؟')))return;
    if(sharedDirty){setPanel('chrome');return;}
    if(history&&dirty&&!await confirmAction(t('الصفحة دي فيها تعديلات ما اتحفظتش. تسيبها وتفتح الصفحة اللي اخترتها؟')))return;
    const url=new URL(location.href);url.searchParams.set('page',id);window.history.replaceState(null,'',url);
    setHistory(null);setPage(null);setSaved('');setSelected('');setConflict(false);setError('');setTheme(undefined);setNotice('Opening selected page...');setPanel(previewOnly?null:'explorer');setPageId(id);
  };
  async function followDraftLink(href:string){
    if(!previewOnly||busy)return;
    try{const result=await api.listPages();const matches=result.items.filter(p=>'/'+p.slug===href&&p.status!=='archived'&&p.has_draft);if(matches.length!==1){setNotice('This destination is not an available private draft. No external link was opened.');return;}openPage(matches[0].id)}catch{setNotice('Private draft navigation unavailable. No external link was opened.')}
  }
  useEffect(()=>{
    const clearSpace=()=>document.querySelectorAll('.mz-tb-below,.mz-tb-above').forEach(n=>n.classList.remove('mz-tb-below','mz-tb-above'));
    if(!selected||selected===history?.tree.id||previewOnly){clearSpace();setTbPos(null);return;}
    const update=()=>{
      const el=document.getElementById(selected);const tb=document.querySelector<HTMLElement>('.context-toolbar');
      if(!el||!tb){clearSpace();setTbPos(null);return;}
      clearSpace();
      const w=tb.offsetWidth||320,h=tb.offsetHeight||48;
      const frame=el.closest('.preview-frame');
      const others=[...(frame?frame.querySelectorAll('.mz-node'):[])].filter(n=>n!==el&&!n.contains(el)&&!el.contains(n)).map(n=>n.getBoundingClientRect()).filter(o=>o.width>0&&o.height>0);
      const free=(t:number,l:number)=>!others.some(o=>!(l+w<=o.left||l>=o.right||t+h<=o.top||t>=o.bottom));
      const clampX=(x:number)=>Math.min(Math.max(x,8),Math.max(8,window.innerWidth-w-8));
      const xs=(r:DOMRect)=>[r.left+r.width/2-w/2,r.left,r.right-w].map(clampX);
      let r=el.getBoundingClientRect();
      let placed=false;
      const order=[r.bottom+12+h<=window.innerHeight-10?'below':'above','below','above'].filter((m,i,a)=>a.indexOf(m)===i);
      for(const m of order){
        const t=m==='below'?r.bottom+12:r.top-h-38;
        if(t<70||t+h>window.innerHeight-10)continue;
        for(const l of xs(r))if(free(t,l)){setTbPos({top:t,left:l});placed=true;break;}
        if(placed)break;
      }
      if(!placed){
        const mode=r.bottom+12+h<=window.innerHeight-10?'below':'above';
        el.classList.add(mode==='below'?'mz-tb-below':'mz-tb-above');
        r=el.getBoundingClientRect();
        setTbPos({top:mode==='below'?r.bottom+10:Math.max(70,r.top-h-38),left:xs(r)[0]});
      }
    };
    const raf=requestAnimationFrame(update);
    const canvas=document.querySelector('.studio-canvas');
    canvas?.addEventListener('scroll',update,{passive:true});
    addEventListener('resize',update);
    return()=>{cancelAnimationFrame(raf);canvas?.removeEventListener('scroll',update);removeEventListener('resize',update);clearSpace()};
  },[selected,device,lang,key,previewOnly,panel]);
  // A connected card with no products to show renders as its sample, which reads as broken.
  // Name it on the canvas and say what it is waiting for.
  const emptyCards=history&&dynamic&&resolved?.key===resolutionKey?emptyCardColumns(history.tree,resolved.tree,lang):[];
  const nodes=history?nativeNodes(history.tree):[];
  const node=nodes.find(n=>n.id===selected);
  // The card binding lives on the column, not on the element the author picked, so an
  // element inside a card column has to be able to point at its column.
  const parentNode=(()=>{if(!history||!node||node.id===history.tree.id)return null;const walk=(n:typeof history.tree):typeof history.tree|null=>{if(n.children?.some(c=>c.id===node.id))return n;for(const c of n.children??[]){const hit=walk(c);if(hit)return hit}return null};return walk(history.tree)})();
  const cardColumn=node&&parentNode?.type==='column'&&parentNode.card&&parentNode.children?.some(c=>c.id===node.id)?parentNode:null;
  // A product card needs its column alone in its row. The panel shows that up front and
  // can move the column into a row of its own (changeStructure wraps a column dropped on
  // a section into a fresh single-column row).
  const cardSoloRow=history&&node&&node.type==='column'?cardRowIsSolo(history.tree,node.id):false;
  const soloCardRow=(id:string)=>{
    if(!history)return;
    const all=nativeNodes(history.tree);
    const row=all.find(n=>n.children?.some(c=>c.id===id));
    const section=row?all.find(n=>n.children?.some(c=>c.id===row.id)):undefined;
    if(!row||!section?.children)return;
    structure({kind:'relocate',id,parentId:section.id,index:section.children.findIndex(n=>n.id===row.id)+1});
  };
  useEffect(()=>{if(history&&selected!==history.tree.id)document.getElementById(selected)?.scrollIntoView({block:'nearest',inline:'nearest'})},[selected]);
  // The page the canvas draws, for the storefront chrome and the title band (ADR-020).
  const canvasPage=page?{title:page.titles?.[lang]??'',path:page.slug,isHome:!!page.is_home,languages:Object.keys(page.titles??{}),categories:shopCats,
    // A product page draws the product its address names: its name is the page's main heading.
    productRoute:!!history&&JSON.stringify(history.tree).includes('"mode":"route"')}:undefined;
  return <div dir={uiDir(uiLang)} className={`studio-root native-studio mz-editor ${dragging?'is-dragging':''} ${previewOnly?'preview-only':''} ${studioLayoutClass(panel,node?.id,history?.tree.id)}`}>
    <header className="studio-top"><button className="mz-logo-mark mz-home-btn" aria-label={t("رجوع لصفحاتك")} title={t("رجوع لصفحاتك")} onClick={async()=>{if(moduleDirty&&!await confirmAction(t('تسيب إعدادات ربط البيانات اللي ما اتحفظتش؟')))return;if(sharedDirty){setPanel('chrome');return;}if(history&&dirty&&!await confirmAction(t('تمشي من غير ما تحفظ الصفحة دي؟ آخر نسخة محفوظة هتفضل زي ما هي.')))return;onHome?.()}}><svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="2.4" strokeLinecap="round"><path d="M12 4v13M8 20h8M4 8h16"/><circle cx="7" cy="12.5" r="2.6"/><circle cx="17" cy="12.5" r="2.6"/></svg></button><div className="page-name"><button className="page-title-button" disabled={!page||busy||conflict} title={page?.published?t('عدّل اسم الصفحة في المسودة. اسم الصفحة المنشورة ولغاتها بيتغيّروا لما تنشر بس.'):t('عدّل اسم الصفحة دي اللي لسه متنشرتش')} aria-label={t('عدّل اسم الصفحة')} onClick={()=>{setTitleValue(titles[lang]??'');setTitleLanguage(lang);setTitleError('');setTitleOpen(!titleOpen)}}>{titles[lang]??page?.slug??t('بنفتح صفحتك')} <span aria-hidden="true">✎</span></button><span className="crumb">{page?.published?t('منشورة'):t('مسودة')}</span></div><div className="mz-top-center"><div className="mz-seg">{(['desktop','tablet','mobile']as const).map(d=><button key={d} className={device===d?'on':''} aria-pressed={device===d} onClick={()=>setDevice(d)}>{d==='desktop'?t('كمبيوتر'):d==='tablet'?t('تابلت'):t('موبايل')}</button>)}</div></div><div className="top-actions"><label className="ui-lang-switch"><span className="mz-sr">{t('لغة الواجهة')}</span><select aria-label={t('لغة الواجهة')} value={uiLang} onChange={e=>setUILang(e.target.value as UILang)}><option value="en">English</option><option value="ar">العربية</option></select></label><div className="journey-history"><button aria-label={t("تراجع")} title={t("تراجع عن آخر تغيير")} disabled={!history?.past.length} onClick={()=>history&&setHistory(nativeUndo(history))}>↶</button><button aria-label={t("إعادة")} title={t("إعادة التغيير")} disabled={!history?.future.length} onClick={()=>history&&setHistory(nativeRedo(history))}>↷</button></div><span className="mz-saved" role="status"><i/>{error?t('الصفحة غير متاحة'):conflict?t('لم يُحفظ — الصفحة اتغيرت بره'):busy?t('بنحفظ…'):!history?t('بنفتح…'):moduleDirty?t('في تغييرات بيانات لم تُحفظ'):sharedDirty?t('في تغييرات تصميم لم تُحفظ'):!dirty?t('تم حفظ كل التغييرات'):t('في تغييرات لم تُحفظ')}</span><span className="mz-edit-lang" role="status" title={t('لغة المحتوى اللي بتكتب فيها دلوقتي')}>{lang==='ar'?t('بتكتب بالعربية'):t('بتكتب بالإنجليزية')}</span><button className="mz-btn ghost" aria-pressed={previewOnly} onClick={()=>setPreviewOnly(!previewOnly)}>{previewOnly?t('رجوع للتعديل'):t('معاينة')}</button><button disabled={!history||busy||conflict||titleOpen} className="mz-btn ghost" title={t("احفظ مسودة الصفحة دي. تصميم الموقع ليه حفظ لوحده.")} onClick={save}>{busy?t('بنحفظ…'):sharedDirty?t('احفظ الصفحة بس'):t('حفظ')}</button><button className="mz-btn primary" disabled={!page||busy||conflict||titleOpen} onClick={()=>void openPublish()}>{t('نشر')}</button></div></header>
    {titleOpen&&<form className="page-title-editor" onSubmit={e=>{e.preventDefault();try{setTitles(updatedPageTitles(titles,titleLanguage,titleValue));setTitleOpen(false)}catch(e){setTitleError(e instanceof Error?e.message:t('راجع الاسم.'))}}}><label>{t('اسم الصفحة')} · {titleLanguage}<input aria-label={t('اسم الصفحة باللغة المختارة')} value={titleValue} maxLength={120} onChange={e=>{setTitleValue(e.target.value);setTitleError('')}} autoFocus disabled={busy||conflict}/></label><p>{t('بيغيّر اسم الصفحة دي باللغة دي بس:')} {titleLanguage}. {t('العنوان والعنوان الرئيسي اللي في الصفحة زي ما هما. دوس «احفظ» عشان يتحفظ. التراجع والإعادة بيغيّروا محتوى الصفحة، مش الاسم ده.')}{page?.published?' '+t('الصفحة المنشورة بتفضل باسمها ولغاتها الحالية لحد ما تنشر.'):''}</p>{titleError&&<p role="alert">{titleError}</p>}<button type="submit" disabled={busy||conflict}>{t('استخدم الاسم ده')}</button><button type="button" onClick={()=>setTitleOpen(false)}>{t('إلغاء')}</button></form>}
    <div className={noticeClass(notice,noticeState.level)} role="status">{notice}</div>
    {conflict&&<div className="native-conflict" role="alert"><strong>{t('الصفحة اتغيّرت على السيرفر. تعديلاتك لسه هنا.')}</strong><p>{t('الحفظ واقف عشان ما يمسحش شغل جلسة تانية. صدّر صفحتك (الاسم والمحتوى) قبل ما تمشي، وبعدين اعمل تحديث للصفحة عشان تجيب نسخة السيرفر.')}</p><button onClick={()=>{if(!history)return;const url=URL.createObjectURL(new Blob([JSON.stringify({tree:history.tree,titles},null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='mizan-unsaved-page.json';a.click();URL.revokeObjectURL(url)}}>{t('صدّر صفحتي اللي ما اتحفظتش')}</button></div>}
    {error&&<div className="studio-protection" role="alert"><strong>{t('المصدر محمي. التعديل هنا مش متاح.')}</strong>{error} {t('ما اتحفظش حاجة.')}</div>}<div className="studio-workspace"><nav className="studio-rail" aria-label={t("أدوات التحرير")}><button className={panel==='add'?'active':''} onClick={()=>setPanel(panel==='add'?null:'add')}><svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round"><path d="M12 5v14M5 12h14"/></svg><span>{t('إدراج')}</span></button><button className={panel==='explorer'?'active':''} onClick={()=>setPanel(panel==='explorer'?null:'explorer')}><svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9"><rect x="4" y="3" width="16" height="18" rx="2.5"/><path d="M8 7h8M8 11h8"/></svg><span>{t('الصفحات')}</span></button><button className={panel==='chrome'?'active':''} onClick={()=>{setChromeTarget({part:'design'});setPanel(panel==='chrome'?null:'chrome')}}><svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9"><path d="M12 3a9 9 0 1 0 0 18c1.4 0 2-.9 2-2 0-1.5-1.4-2-1.4-3.4 0-1.2 1-2.1 2.4-2.1h2.4A3.6 3.6 0 0 0 21 10a9 9 0 0 0-9-7Z"/><circle cx="7.5" cy="10.5" r="1.1" fill="currentColor"/><circle cx="10.5" cy="7.5" r="1.1" fill="currentColor"/><circle cx="15" cy="7" r="1.1" fill="currentColor"/></svg><span>{t('النمط')}</span></button><div className="journey-rail-divider"/><button className={panel==='templates'?'active':''} onClick={()=>{setLibraryView('overview');setPanel(panel==='templates'?null:'templates')}}><svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9"><rect x="3" y="3" width="8" height="8" rx="2"/><rect x="13" y="3" width="8" height="8" rx="2"/><rect x="3" y="13" width="8" height="8" rx="2"/><rect x="13" y="13" width="8" height="8" rx="2"/></svg><span>{t('المكتبة')}</span></button><button className={panel==='layers'?'active':''} onClick={()=>setPanel(panel==='layers'?null:'layers')}><svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinejoin="round"><path d="m12 3 9 5-9 5-9-5 9-5Z"/><path d="m3 13 9 5 9-5"/></svg><span>{t('الطبقات')}</span></button>{node&&node.id!==history?.tree.id&&<button className={panel==='motion'?'active':''} onClick={()=>setPanel(panel==='motion'?null:'motion')}><svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round"><path d="M12 4v4M12 16v4M4 12h4M16 12h4M6.3 6.3l2.8 2.8M14.9 14.9l2.8 2.8M6.3 17.7l2.8-2.8M14.9 9.1l2.8-2.8"/></svg><span>{t('الحركة')}</span></button>}<button className={panel==='connect'?'active':''} onClick={()=>setPanel(panel==='connect'?null:'connect')}><svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9"><ellipse cx="12" cy="5.5" rx="8" ry="3"/><path d="M4 5.5V12c0 1.7 3.6 3 8 3s8-1.3 8-3V5.5"/><path d="M4 12v6.5c0 1.7 3.6 3 8 3s8-1.3 8-3V12"/></svg><span>{t('البيانات')}</span></button></nav>
      <aside className="studio-layers" hidden={!panel}><div className="simple-panel-head"><strong>{panel==='add'?t('ضيف على صفحتك'):panel==='templates'?t('أصول الموقع'):panel==='connect'?t('ربط بيانات الموقع'):panel==='explorer'?t('صفحات الموقع'):panel==='motion'?t('تحريك العنصر'):panel==='chrome'?t('تصميم الموقع'):t('طبقات الصفحة')}</strong><button aria-label={t("قفل الأدوات")} onClick={()=>setPanel(null)}>×</button></div>{panel==='connect'&&<WebsiteModuleSettings apiBase={apiBase} onDirty={setModuleDirty} onSaved={()=>setDataRevision(v=>v+1)}/>}<NativeChrome apiBase={apiBase} requestedIdentity={designIntent} onPreview={setPreviewTheme} requestedPart={chromeTarget} active={panel==='chrome'} onDirty={setSharedDirty} onSaved={value=>setTheme(mergeSiteSettings(themeBase,value))}/><h2>{page?.titles[lang]??t('بنحمل الصفحة')}</h2>{!history&&panel==='explorer'&&<div><p>{t('صفحات مساحة العمل دي. اختار صفحة تفتحها، أو ابدأ صفحة جديدة.')}</p><SitePagesPanel api={api} currentId={pageId} lang={lang} busy={busy} onOpen={openPage} onNotice={setNotice} onRenamed={renamed}/></div>}{history&&<><div className="native-panel-tabs"><button aria-pressed={panel==='add'} onClick={()=>setPanel('add')}>{t('إضافة')}</button><button aria-pressed={panel==='layers'} onClick={()=>setPanel('layers')}>{t('الطبقات')}</button></div><div hidden={panel!=='add'}><NativeLibrary requestedPreview={assetIntent?.kind==='block'?assetIntent:undefined} mode="blocks" tree={history.tree} theme={theme} lang={lang} pageId={pageId} productPage={page?.slug==='product'} busy={busy} api={api} onOpen={openPage} onNotice={setNotice} onBlock={preset=>structure({kind:'preset',preset})} onTemplate={template=>{void confirmAction(t('تستبدل جسم الصفحة بالقالب؟ هوية الصفحة وتصميم الموقع المشترك بيفضلوا زي ما هما. التراجع بيرجّع الجسم السابق قبل المغادرة.')).then(ok=>{if(ok)structure({kind:'template',template},true)});return true;}}/><details className="library-basic"><summary>{t('عناصر فردية')}</summary><div className="native-add-tools"><h3>{t('إضافة عناصر')}</h3><p className="hint">{t('اسحب للصفحة، أو اختار مكان بالكيبورد.')}</p><div id="native-add-panel"/></div></details></div>{panel==='motion'&&node&&<div className="motion-controls"><div key={motionReplay+String(node.settings[device]?.animation)} className={`motion-demo mz-animation-${node.settings[device]?.animation??node.settings.desktop?.animation??'none'} mz-animation-speed-${node.settings[device]?.animation_speed??node.settings.desktop?.animation_speed??'normal'} mz-animation-delay-${node.settings[device]?.animation_delay??node.settings.desktop?.animation_delay??'none'}`}>{arType(node.type)}</div><p className="motion-note">{t('اختار تأثير دخول للعنصر ده على')} {device==='desktop'?t('الكمبيوتر'):device==='tablet'?t('التابلت'):t('الموبايل')}{t('. لوحة التحرير بتفضل ثابتة. المعاينة تحت، والحركة بتتحفظ مع الصفحة.')}</p><div className="motion-options">{['none','fade','rise','slide','zoom'].map(effect=><button key={effect} aria-pressed={(node.settings[device]?.animation??node.settings.desktop?.animation??'none')===effect} onClick={()=>{edit({kind:'setting',id:node.id,device,field:'animation',value:effect});setMotionReplay(n=>n+1)}}>{effect==='none'?t('بدون حركة'):effect==='rise'?t('صعود هادي'):effect==='slide'?t('انزلاق'):effect==='zoom'?t('تقريب ناعم'):t('ظهور تدريجي')}</button>)}</div>{(['animation_speed','animation_delay'] as const).map(field=><label key={field}>{settingLabel(field,uiLang)}<select aria-label={settingLabel(field,uiLang)} value={String(node.settings[device]?.[field]??node.settings.desktop?.[field]??(field==='animation_speed'?'normal':'none'))} onChange={e=>edit({kind:'setting',id:node.id,device,field,value:e.target.value})}>{(field==='animation_speed'?['quick','normal','slow']:['none','short','long']).map(v=><option key={v} value={v}>{tokenLabel(v,uiLang,field)}</option>)}</select></label>)}<button onClick={()=>setMotionReplay(n=>n+1)}>{t('إعادة الحركة')}</button><p className="motion-note">{t('دخول واحد لكل تحميل صفحة. مفيش تكرار لا نهائي ولا محفزات تمرير. إعدادات الجهاز بترث الكمبيوتر لحد ما تتغير. تفضيلات تقليل الحركة بتطفي كل التأثيرات وبتسيب المحتوى ظاهر.')}</p></div>}{<div hidden={panel!=='templates'||libraryView!=='overview'}><LibraryOverview tree={history.tree} theme={theme} onPage={id=>{setAssetIntent({kind:'template',id});setLibraryView('pages')}} onBlock={id=>{setAssetIntent({kind:'block',id});setPanel('add')}} onMotion={()=>{if(node&&node.id!==history.tree.id)setPanel('motion');else setNotice(t('اختار عنصر على الصفحة، وبعدين افتح تحريك عشان تطبّق الحركة.'))}} onDesign={id=>{if(id)setDesignIntent({id});setChromeTarget({part:'design'});setPanel('chrome')}}/></div>}
{panel==='templates'&&libraryView==='pages'&&<button onClick={()=>setLibraryView('overview')}>{t('رجوع لكل أصول المكتبة')}</button>}
{(panel==='explorer'||(panel==='templates'&&libraryView==='pages'))&&<NativeLibrary requestedPreview={panel==='templates'&&assetIntent?.kind==='template'?assetIntent:undefined} mode={panel==='explorer'?'explorer':'templates'} tree={history.tree} theme={theme} lang={lang} pageId={pageId} productPage={page?.slug==='product'} busy={busy} api={api} onOpen={openPage} onNotice={setNotice} onBlock={preset=>structure({kind:'preset',preset})} onTemplate={template=>{void confirmAction(t('تبدّل محتوى الصفحة بالقالب؟ اسم الصفحة وشكل الموقع المشترك زي ما هما. «تراجع» بيرجّع المحتوى القديم قبل ما تمشي.')).then(ok=>{if(ok)structure({kind:'template',template},true)});return true;}}/>}<div hidden={panel!=='layers'} className="native-outline"><div className="panel-title">{t('الطبقات')}</div>{(()=>{const render=(n:typeof history.tree,depth:number):React.ReactNode=><div className="native-layer-group" key={n.id}>{n.children?.length?<details open><summary><button data-node-id={n.id} data-node-type={n.type} className={`native-node ${selected===n.id?'active':''}`} style={{paddingInlineStart:8}} onClick={e=>{e.preventDefault();setSelected(n.id);setPanel(null)}}><b>{readableName(n,lang)}</b><small>{readableType(n.type)}</small></button></summary>{n.children.map(c=>render(c,depth+1))}</details>:<button data-node-id={n.id} data-node-type={n.type} className={`native-node ${selected===n.id?'active':''}`} style={{paddingInlineStart:8}} onClick={()=>{setSelected(n.id);setPanel(null)}}><b>{readableName(n,lang)}</b><small>{readableType(n.type)}</small></button>}</div>;return render(history.tree,0)})()}</div></>}</aside>
      <main ref={canvasRef} className="studio-canvas" onClickCapture={e=>{if(!previewOnly)return;const a=(e.target as HTMLElement).closest('a');if(a){e.preventDefault();e.stopPropagation();void followDraftLink(a.getAttribute('href')??'')}}} onClick={e=>{if(previewOnly)return;const chrome=(e.target as HTMLElement).closest('.mz-site-header,.mz-site-footer');if(chrome){setChromeTarget({part:chrome.classList.contains('mz-site-footer')?'footer':'header'});setPanel('chrome')}}}><div className="canvas-bar">{previewOnly&&<button className="private-preview-exit" onClick={()=>setPreviewOnly(false)}>{t('رجوع للتعديل')}</button>}{previewTheme&&<span className="scope-chip" role="status">{t('معاينة تصميم مؤقتة · لم تُحفظ')}</span>}<span className="canvas-page-name">{previewOnly?t('معاينة مسودة خاصة · الروابط بتفتح المسودات المحفوظة'):''}</span><span className="mz-seg canvas-zoom" role="group" aria-label={t('تكبير المعاينة')}><button className={zoomMode==='fit'?'on':''} aria-pressed={zoomMode==='fit'} onClick={()=>setZoomMode('fit')}>{t('ملاءمة')}</button><button className={zoomMode==='full'?'on':''} aria-pressed={zoomMode==='full'} onClick={()=>setZoomMode('full')}>100%</button></span>{zoomMode==='fit'&&zoom<0.999&&<span className="canvas-zoom-pct" role="status">{Math.round(zoom*100)}%</span>}<label><span className="canvas-language-label">{t('اللغة')}</span> <select aria-label={t("لغة المحتوى")} value={lang} onChange={e=>setLang(e.target.value as 'en'|'ar')}><option value="ar">{t('العربية')}</option><option value="en">English</option></select></label></div>{node&&history&&node.id!==history.tree.id&&<div className="context-toolbar" role="toolbar" aria-label={t("أدوات العنصر المحدد")} style={{position:'fixed',top:tbPos?.top??-200,left:tbPos?.left??0,visibility:tbPos?'visible':'hidden'}}><strong>{arType(node.type)}</strong><button className="native-move-handle" aria-label={`${t('تحريك')} ${arType(node.type)}`} style={{touchAction:'none'}} onPointerDown={e=>{e.preventDefault();window.dispatchEvent(new CustomEvent('native-library-drag',{detail:{item:{kind:'node',id:node.id,type:node.type},x:e.clientX,y:e.clientY}}))}}>{t('⠿ تحريك')}</button><button onClick={()=>setPanel(null)}>{t('تعديل المحتوى')}</button><button onClick={()=>{setPanel(null);requestAnimationFrame(()=>{const el=document.querySelector<HTMLDetailsElement>('.layout-details');if(el){el.open=true;el.scrollIntoView({block:'nearest'})}})}}>{t('التنسيق')}</button><span className="context-divider"/><button onClick={()=>structure({kind:'move',id:node.id,direction:-1})}>{t('قدّام')}</button><button onClick={()=>structure({kind:'move',id:node.id,direction:1})}>{t('ورا')}</button><button aria-label={t("إلغاء تحديد العنصر")} onClick={()=>setSelected(history.tree.id)}>×</button></div>}{dynamic&&resolved?.key!==resolutionKey&&<p className="dynamic-preview-status" role="status">{dataError||t('بنجيب بيانات المعاينة…')}</p>}{dynamic&&listing&&resolved?.key===resolutionKey&&<div className="canvas-card-empty" role="status"><strong>{getUILang()==='ar'?`الكتالوج كله: صفحة ${listing.page} من ${listing.pages}`:`Whole catalogue: page ${listing.page} of ${listing.pages}`}</strong><p>{listing.pages===1?(getUILang()==='ar'?'الكتالوج كله في صفحة واحدة.':'The whole catalogue fits on one page.'):(getUILang()==='ar'?'الكانفس بيعرض الصفحة الأولى. الزوار بيتنقلوا بين الصفحات من نفس القسم.':'The canvas shows page one. Visitors page through the same section.')}</p></div>}{emptyCards.length>0&&<div className="canvas-card-empty" role="status"><strong>{t('كارت متصل مستني منتجات')}</strong><p>{emptyCards.length===1?t('الكارت ده متصل بالكتالوج، بس مفيش منتجات ظاهرة دلوقتي، فبيرسم العيّنة. بيستنى منتجات معتمدة في بيانات الموديول، وبعد كده نشر الصفحة.'):`${emptyCards.length} كروت متصلة بالكتالوج، بس مفيش منتجات ظاهرة دلوقتي. بتستنى منتجات معتمدة في بيانات الموديول، وبعد كده نشر الصفحة.`}</p></div>}{history&&<div className={`preview-frame ${device}`} style={{zoom}} onPointerDownCapture={e=>{if(previewOnly)e.stopPropagation()}}>{previewOnly?<TreePreview tree={dynamic?(resolved?.key===resolutionKey?resolved.tree:({...history.tree,children:[]})):history.tree} lang={lang} device={device} theme={previewTheme?mergeSiteSettings(themeBase,previewTheme):theme} page={canvasPage}/>:<NativeDragCanvas lang={lang} tree={history.tree} projectionMap={dynamic&&resolved?.key===resolutionKey?nativeProjectionMap(history.tree,resolved.tree,lang):undefined} selected={selected} onSelect={id=>{setSelected(id);setPanel(null)}} onChange={structure} device={device} zoom={zoom} onSetting={(id,field,value)=>edit({kind:'setting',id,device,field,value})}><TreePreview tree={dynamic?(resolved?.key===resolutionKey?resolved.tree:({...history.tree,children:[]})):history.tree} lang={lang} device={device} theme={previewTheme?mergeSiteSettings(themeBase,previewTheme):theme} page={canvasPage}/></NativeDragCanvas>}</div>}{!previewOnly&&!hintDismissed&&!(node&&history&&node.id!==history.tree.id)&&<div className="mz-stagehint"><span>{t('اضغط على أي حاجة عشان تعدّلها')}</span><button className="mz-stagehint-dismiss" aria-label={t('إخفاء التلميح')} onClick={()=>setHintDismissed(true)}>×</button></div>}</main>
      <aside className="studio-inspector" hidden={!!panel||!node}><div className="simple-panel-head"><strong>{node?(node.id===history?.tree.id?t('إعدادات الصفحة'):arType(node.type)):t('تحرير')}</strong><button aria-label={t("قفل إعدادات العنصر")} onClick={()=>setSelected('')}>×</button></div>{node&&<><p className="scope-hint">{t('خليه على ذوقك. التغييرات بتأثر على الصفحة دي بس.')}</p><details className="native-advanced"><summary>{t('تفاصيل متقدمة للعنصر')}</summary><code className="native-id">{node.id}</code><p>{t('هوية ثابتة في المصدر. مب تتغيرش بالتحرير.')}</p></details>{cardColumn&&<NativeCardHint onSelectParent={()=>setSelected(cardColumn.id)}/>} {node.type==='column'&&!node.repeat&&<NativeCardControls key={node.id+lang} node={node} language={lang} apiBase={apiBase} routePage={page?.slug==='product'} soloRow={cardSoloRow} onSoloRow={()=>soloCardRow(node.id)} onChange={cardChange}/>} {node.type==='column'&&!node.card&&<NativeCardRepeatControls key={'r'+node.id+lang} node={node} language={lang} apiBase={apiBase} discover={api.discoverData} onChange={cardRepeatChange}/>} {node.type==='heading'&&<>{!node.repeat&&node.bindings?.schema!==itemBindingSchema&&node.bindings?.schema!==itemRouteBindingSchema&&<NativeDataControls node={node} language={lang} discover={api.discoverData} onChange={bindingChange}/>}<NativeRepeatControls key={node.id+lang} node={node} language={lang} discover={api.discoverData} onChange={repeatChange}/></>} {itemBindingNodeTypes.includes(node.type)&&!node.repeat&&!node.card&&!(cardColumn&&!node.bindings)&&(node.bindings===undefined||node.bindings.schema===itemBindingSchema||node.bindings.schema===itemRouteBindingSchema)&&<NativeItemControls key={'i'+node.id+lang} node={node} language={lang} apiBase={apiBase} onChange={itemBindingChange}/>}<fieldset disabled={!!node.bindings?.content[lang]||!!node.repeat?.content[lang]} style={{border:0,padding:0,margin:0}}><NativeContentControls node={node} lang={lang} onEdit={(field,value)=>edit({kind:'content',id:node.id,lang,field,value})} onEditItems={(items)=>edit({kind:'icons',id:node.id,lang,items})}/></fieldset><details className="simple-more"><summary>{t('ترتيب أو حذف')}</summary><fieldset className="link-group"><legend>{t('الهيكل')}</legend>{childTypes(node.type).map(type=><button className="add-link" key={type} onClick={()=>{if(history)structure({kind:'insert',parentId:node.id,type,id:newNativeId(history.tree)})}}>+ {t('إضافة')} {arType(type)}</button>)}{history&&node.id!==history.tree.id&&<><div className="link-order"><button onClick={()=>structure({kind:'move',id:node.id,direction:-1})}>{t('قدّم')}</button><button onClick={()=>structure({kind:'move',id:node.id,direction:1})}>{t('أخّر')}</button></div><button className="native-remove" onClick={async()=>{if(await confirmAction(t('تحذف العنصر ده وكل اللي جواه من المسودة؟ التراجع متاح قبل ما تسيب الصفحة.')))structure({kind:'remove',id:node.id})}}>{t('حذف العنصر')}</button></>}</fieldset></details><details className="simple-more layout-details"><summary>{t('التنسيق وإعدادات الجهاز')}</summary><div className="inspector-divider"/><div className="panel-title">{device==='desktop'?t('إعدادات الكمبيوتر'):device==='tablet'?t('إعدادات التابلت'):t('إعدادات الموبايل')}</div>{Object.entries(nativeSettingChoices(node.type)).map(([field,choices])=>{const explicit=node.settings[device]?.[field];return <label key={field}>{settingLabel(field,uiLang)}<select aria-label={settingLabel(field,uiLang)} value={explicit===undefined?'__inherit':String(explicit)} onChange={e=>{if(e.target.value==='__inherit'){if(explicit!==undefined)edit({kind:'setting',id:node.id,device,field,value:null});return}const value=choices.find(v=>String(v)===e.target.value);if(value!==undefined)edit({kind:'setting',id:node.id,device,field,value})}}><option value="__inherit">{device==='desktop'?t('مش محدد (افتراضي العارض)'):t('موروث من الكمبيوتر')}</option>{choices.map(v=><option key={String(v)} value={String(v)}>{tokenLabel(String(v),uiLang)}</option>)}</select></label>})}{nativeSettingUrls(node.type).map(field=>{const explicit=node.settings[device]?.[field];return <label key={field}>{t('صورة الخلفية')}<input aria-label={settingLabel(field,uiLang)} type="text" dir="ltr" defaultValue={typeof explicit==='string'?explicit:''} placeholder="https://…" onBlur={e=>{const value=e.target.value.trim();if(value!==(typeof explicit==='string'?explicit:''))edit({kind:'setting',id:node.id,device,field,value})}}/></label>})}<p className="hint">{t('النص بيستخدم شريط تنسيق صغير. الصور والروابط بتستخدم حقول عناوين، والصور ليها مكتبة رفع. الأنواع غير المدعومة بتمنع التحميل ومش بتختفي بهدوء. ده مش دعم كامل لتنسيق الصفحات.')}</p></details></>}</aside>{publishOpen&&page&&<div className="mz-publish-overlay" onClick={e=>{if(e.target===e.currentTarget&&!pubBusy)setPublishOpen(false)}}><div ref={pubCardRef} className="mz-publish-card" role="dialog" aria-modal="true" aria-label={t("نشر الصفحة")}>
      <PublishStatus done={pubDone} refusal={pubRefusal} publishedBefore={!!page.published} busy={pubBusy} onClose={()=>setPublishOpen(false)}/>
      {pubApprove&&!pubDone&&<div className="mz-publish-actions"><button className="mz-btn primary" disabled={pubBusy} onClick={()=>void approveAndPublish()}>{pubBusy?t('بنعتمد…'):t('أوافق، خلّي البيانات دي عامة')}</button></div>}
      {connectedSection}
      {!pubDone&&<>
      <div className="mz-publish-address"><span>{t('عنوان الصفحة')}</span><b>{urlLine(pubAccess?.url??(`/${page.slug}`))}</b><small>{pubAccess?.enabled?t('العنوان متاح للناس دلوقتي.'):t('العنوان مش متاح للناس لسه. النشر بيحفظ نسخة عامة، والإتاحة ليها زرار لوحدها بعد النشر.')}</small></div>
      <ul className="mz-publish-checks">
      <li className={!dirty&&!moduleDirty&&!sharedDirty?'ok':'warn'}>{!dirty&&!moduleDirty&&!sharedDirty?t('كل التغييرات محفوظة'):<>{t('في تغييرات لسه مش محفوظة. النشر بياخد آخر نسخة محفوظة بس.')} <button className="mz-inline" disabled={busy} onClick={()=>void save()}>{t('احفظ دلوقتي')}</button></>}</li>
      <li className={Object.values(titles).some(x=>typeof x==='string'&&x.trim())?'ok':'warn'}>{Object.values(titles).some(x=>typeof x==='string'&&x.trim())?t('الصفحة ليها عنوان'):t('الصفحة محتاجة عنوان قبل النشر')}</li>
      {(()=>{const dup=duplicateTitle(history?.tree??page.draft_tree,uiLang);return dup&&<li className="warn mz-publish-duptitle"><span>{t('العنوان ظاهر مرتين:')} <b dir="auto">«{dup.pageTitle}»</b> {t('وتحته على طول')} <b dir="auto">«{dup.blockTitle}»</b>. <button className="mz-inline" disabled={busy||pubBusy||conflict} onClick={()=>void dropDuplicateTitle()}>{t('احذف العنوان المكرر')}</button><small>{t('عنوان الصفحة بيفضل، وعنوان البلوك اللي تحته بيتشال من النسختين وبيتحفظ. «تراجع» بيرجّعه.')}</small></span></li>})()}
      {formsWithoutPhone(history?.tree??page.draft_tree).length>0&&<li className="warn mz-publish-phone"><span>{t('فورم التواصل مفيهوش خانة موبايل: ضيفها؟')} <button className="mz-inline" disabled={busy||pubBusy||conflict} onClick={()=>void addContactPhone()}>{t('ضيف خانة الموبايل')}</button><small>{t('من غيرها متقدرش ترد على رسايل الموقع على واتساب. الخانة اختيارية للعميل، وبتتحفظ، و«تراجع» بيشيلها.')}</small></span></li>}
      <li className="info">{page.published?t('الصفحة منشورة قبل كده. النشر بيحدّث النسخة العامة وبيحفظ نسخة جديدة.'):t('أول نشرة للصفحة دي. كل نشر بيتحفظ كنسخة تقدر ترجع لها.')}</li>
      </ul>
      {(() => {
        const tree = history?.tree ?? page.draft_tree;
        const rows = (['ar', 'en'] as const).map(lang => ({
          lang,
          count: missingCopyCounts(tree)[lang] ?? 0,
          items: missingCopyElements(tree, lang, lang === 'ar' ? 'en' : 'ar'),
        })).filter(row => row.count > 0);
        if (!rows.length) return null;
        return <div className="mz-publish-missing">
          {rows.map(row => <p key={row.lang}>{`قبل النشر: ${row.count} عنصر ناقصه النسخة ${row.lang === 'ar' ? 'العربية' : 'الإنجليزية'}. ${row.lang === 'ar' ? 'مش هيظهر في النسخة دي' : 'هيظهر بالعربي في النسخة دي'}: ${row.items.map(item => item.label).join('، ')}.`}</p>)}
          <p>{t('الصفحة بتنشر عادي. الناقص في الإنجليزي بيظهر بالعربي في الصفحة الإنجليزي، والناقص في العربي بيختفي من الصفحة العربي.')}</p>
        </div>;
      })()}
      <CardLanguageGaps tree={page.draft_tree} gaps={page.card_language_gaps}/>
      {(() => {
        const dead = deadLinkCount(history?.tree ?? page.draft_tree, theme, pubPages);
        if (!dead) return null;
        return <p className="mz-publish-missing">{`قبل النشر: ${dead} لينك مش وراه صفحة. الصفحة بتنشر عادي.`}</p>;
      })()}
      {page.published&&pubAccess&&!publishedBound&&<div className="mz-publish-actions"><button className="mz-btn ghost" disabled={pubBusy} onClick={()=>void togglePublic()}>{pubAccess.enabled?t('وقّف الإتاحة'):t('خلّيها متاحة للناس')}</button></div>}
      {pubError&&<p role="alert" className="mz-publish-error">{pubError}</p>}
      <div className="mz-publish-actions"><button className="mz-btn primary" disabled={pubBusy||dirty||moduleDirty||sharedDirty||!Object.values(titles).some(x=>typeof x==='string'&&x.trim())} onClick={()=>void doPublish()}>{pubBusy?t('بننشر…'):t('انشر الصفحة')}</button><button className="mz-btn ghost" disabled={pubBusy} onClick={()=>setPublishOpen(false)}>{t('كمان مراجعة')}</button></div>
      </>}
      {pubDone&&<>
      {pubAccess?.url?<div className="mz-publish-linkrow"><a className="mz-publish-link" href={pubAccess.url} target="_blank" rel="noreferrer">{urlLine(pubAccess.url)}</a><button className="mz-inline" onClick={()=>{const u=pubAccess.url??'';if(navigator.clipboard)void navigator.clipboard.writeText(u).then(()=>setPubError(''),()=>setPubError(t('تعذّر نسخ العنوان.')))}}>{t('نسخ العنوان')}</button></div>:<p>{t('الصفحة اتنشرت كنسخة عامة محفوظة.')}</p>}
      <p className="motion-note">{pubAccess?.enabled?t('الصفحة متاحة للناس على العنوان ده.'):publishedBound?t('الصفحة لسه خاصة. الإتاحة بتتفعّل بالموافقة على عرض البيانات من فوق.'):t('الصفحة لسه خاصة. فعّل الإتاحة عشان العنوان يفتح للناس.')}</p>
      {pubAccess&&!publishedBound&&<button className="mz-btn ghost" disabled={pubBusy} onClick={()=>void togglePublic()}>{pubAccess.enabled?t('وقّف الإتاحة'):t('خلّيها متاحة للناس')}</button>}
      {pubError&&<p role="alert" className="mz-publish-error">{pubError}</p>}
      <details className="mz-publish-revisions"><summary>{t('المسودات المحفوظة')} ({snapshots.length})</summary>{snapshots.length?snapshots.map(sn=><div className="mz-revision" key={sn.id}><span>{sn.created_at?new Date(sn.created_at).toLocaleString('ar-EG'):t('مسودة')}</span><button className="mz-inline" disabled={pubBusy} onClick={()=>void doRestoreSnapshot(sn.id,sn.created_at?new Date(sn.created_at).toLocaleString('ar-EG'):'')}>{t('رجّع المسودة دي')}</button></div>):<p className="hint">{t('مفيش مسودات محفوظة لسه. كل حفظ بيسجّل الحالة اللي قبله.')}</p>}</details>
      <details className="mz-publish-revisions"><summary>{t('النسخ المنشورة')} ({revisions.length})</summary>{revisions.map(r=><div className="mz-revision" key={r.id}><span>{t('نسخة')} {r.number}{r.created_at?` · ${new Date(r.created_at).toLocaleString('ar-EG')}`:''}</span><button className="mz-inline" disabled={pubBusy} onClick={()=>void doRollback(r.id)}>{t('رجّع النسخة دي')}</button></div>)}</details>
      <div className="mz-publish-actions"><button className="mz-btn primary" onClick={()=>setPublishOpen(false)}>{t('رجوع للتعديل')}</button></div>
      </>}
      </div></div>}
    </div>
  </div>;
                                                                                                                                                                                                                                                                                                                                                                                                                                                 }

