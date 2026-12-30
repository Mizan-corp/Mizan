// «اعمل جولة» (owner trial round 6): five first steps on the Simple Studio's home, each ticked off
// by the shop's real state, never by a click on the list itself. Pure, so the rules are tested.
import type {ShopView} from './menuModel';
import type {ProductSwitches} from './simpleApi';
import type {PublishState} from './publishModel';

export type TourStep='shop'|'logo'|'products'|'publish'|'share';
export type TourItem={id:TourStep;done:boolean;title:string;detail:string;action:string};

const SHARED_KEY='mizan.simple.shared';
const HIDDEN_KEY='mizan.simple.tour.hidden';
function store():Storage|null{try{return typeof localStorage==='undefined'?null:localStorage}catch{return null}}

/** Sharing leaves no trace on the server: the Studio remembers the owner copied or sent the link. */
export function markShared(){try{store()?.setItem(SHARED_KEY,'1')}catch{/* private mode */}}
export function wasShared():boolean{try{return store()?.getItem(SHARED_KEY)==='1'}catch{return false}}
export function tourHidden():boolean{try{return store()?.getItem(HIDDEN_KEY)==='1'}catch{return false}}
export function hideTour(){try{store()?.setItem(HIDDEN_KEY,'1')}catch{/* private mode */}}

export type TourFacts={shop:ShopView|null;languages:('ar'|'en')[];switches:ProductSwitches|null;hasInventory:boolean;publish:PublishState|null;live:boolean;shared:boolean};

/** The five steps, in order, each from real state. */
export function tourItems(f:TourFacts):TourItem[]{
 const langs=f.languages.length?f.languages:['ar' as const];
 const unnamed=langs.filter(l=>!f.shop?.name[l]?.trim()),named=!!f.shop&&!unnamed.length;
 // Written in one language only: say which one is missing, not that there is no name.
 const half=!!f.shop&&unnamed.length>0&&unnamed.length<langs.length;
 const onSite=f.switches?.counts.on_site??0;
 const published=!!f.publish?.published||f.live;
 const allOut=published&&!!f.publish&&!f.publish.pending.some(p=>!p.private);
 const items:TourItem[]=[
  {id:'shop',done:named,title:'اسم المحل',action:half?unnamed[0]==='en'?'اكتبه بالإنجليزي':'اكتبه بالعربي':'اكتب الاسم',
   detail:half?unnamed[0]==='en'?'مكتوب بالعربي، وفاضل الإنجليزي':'مكتوب بالإنجليزي، وفاضل العربي':langs.length>1?'اسم محلك بالعربي والإنجليزي، فوق كل صفحة':'اسم محلك فوق كل صفحة'},
  {id:'logo',done:!!f.shop?.logo,title:'الشعار',action:'حط الشعار',detail:'صورة شعارك جنب الاسم أو مكانه'},
  {id:'products',done:onSite>0,title:'المنتجات',action:'افتح المنتجات',detail:'منتجاتك في الموقع بأسعارها وصورها'},
  {id:'publish',done:allOut,title:'انشر',action:'راجع وانشر',detail:'موقعك مفتوح للناس بآخر تعديلاتك'},
  {id:'share',done:f.shared,title:'شارك',action:'ابعته على واتساب',detail:'ابعت لينك موقعك لعملائك'},
 ];
 return f.hasInventory?items:items.filter(i=>i.id!=='products');
}
