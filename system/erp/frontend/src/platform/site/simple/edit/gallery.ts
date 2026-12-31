// «+ أضف قسم» (ADR-017 D5, Phase 4): the gallery's kinds, the plain choices each one takes, and the
// engine's limits on the page being edited. The server builds the section (POST
// /site/simple/sections/{kind}) and checks it again; this only says before the tap what fits.
import type {PageNode} from '../../studio/pagetree';
import {walk,type Lang} from './editModel';
import {googleMapsLink} from '../../studio/outsideLinks';
import {moneyText} from '../../money';

export type SectionKind='products'|'category'|'categories'|'services'|'banner'|'why'|'reviews'|'faq'|'ask'|'hours'|'whatsapp'|`module:${string}`;
export type GalleryGroup='yours'|'about'|'reach';
type Pair={ar:string;en:string};
export type GProduct={id:string;name:string;name_en:string|null;price:string|null;image_url:string|null;category_id:string|null};
export type GCategory={id:string;name:string;count:number};
export type GService={name:string;name_en:string|null;price:string;currency:string};
export type Gallery={
 /** A strip a module brings has its own words: its title, one line, and why there is nothing to show yet. */
 kinds:{kind:SectionKind;group:GalleryGroup;reason:string|null;name?:Pair;line?:Pair;empty?:Pair}[];
 data:{languages:Lang[];products:GProduct[];categories:GCategory[];services:GService[];whatsapp:string|null;pages:string[];header_whatsapp?:boolean;ask?:Record<Lang,string>};
 limits:{card_sections:number;fixed_cards:number;counts:number[]};
 starter:string[];
};
export type SectionOptions={
 count?:number;pick?:string[];category_id?:string;ids?:string[];button?:boolean;
 background?:'photo'|'brand'|'dark';photo?:string;link?:string;address?:string;hours?:string;map?:string;number?:string;
};
export type Added={rows:PageNode[];kind:SectionKind};

/** The kinds in gallery order, with their names and one line each (the mockup's words). */
export const KINDS:{kind:SectionKind;group:GalleryGroup;name:string;line:string}[]=[
 {kind:'products',group:'yours',name:'منتجات مختارة',line:'أحدث منتجاتك أو منتجات تختارها'},
 {kind:'category',group:'yours',name:'منتجات فئة واحدة',line:'مثلًا: كل الشاشات'},
 {kind:'categories',group:'yours',name:'الفئات',line:'كل فئة وزرار يفتحها'},
 {kind:'services',group:'yours',name:'الخدمات',line:'من الدعم الفني، بأسعارها'},
 {kind:'banner',group:'about',name:'بانر بصورة',line:'صورة وجملة وزرار'},
 {kind:'why',group:'about',name:'ليه تشتري مننا',line:'3 أسباب بكلامك'},
 {kind:'reviews',group:'about',name:'آراء العملاء',line:'آراء حقيقية تنقلها بنفسك'},
 {kind:'faq',group:'about',name:'أسئلة متكررة',line:'الأسئلة اللي بتتسأل كل يوم'},
 {kind:'ask',group:'reach',name:'اطلب أي حاجة',line:'العميل يكتب اللي عايزه ويسيب رقمه'},
 {kind:'hours',group:'reach',name:'العنوان والمواعيد',line:'مكان المحل ومواعيده وزرار الخريطة'},
 {kind:'whatsapp',group:'reach',name:'واتساب',line:'زرار يفتح المحادثة على رقمك'},
];
/** What the sheet offers, in the owner's language: the ten above, then what the shop's modules bring. */
export function offered(g:Gallery,uiLang:Lang,t:(s:string)=>string,tree?:PageNode|null):{kind:SectionKind;group:GalleryGroup;name:string;line:string;why:string|null}[]{
 const say=(p:Pair|undefined)=>p?(uiLang==='en'&&p.en)||p.ar:'';
 return [...KINDS.map(k=>{const why=blocked(k.kind,g,tree);return {...k,name:t(k.name),line:t(k.line),why:why&&t(why)}}),
  ...g.kinds.filter(k=>k.name).map(k=>({kind:k.kind,group:k.group,name:say(k.name),line:say(k.line),why:k.reason&&say(k.empty)}))];
}
export const GROUP_NAMES:Record<GalleryGroup,string>={yours:'من منتجاتك وخدماتك',about:'يعرّف بيك',reach:'يوصّل العميل ليك'};
export const LINK_NAMES:Record<string,string>={'/':'الرئيسية','/home':'الرئيسية','/shop':'المتجر','/services':'الخدمات','/contact':'تواصل معنا','/policies':'السياسات','/track':'تتبع جهازك','/account':'حسابي'};

const PRODUCT_KINDS:SectionKind[]=['products','category'];

/** Room for one more product section on this page, the way the server counts it: at most four
    card sections and twelve fixed cards, and none on a category page (its products repeat). */
export function productRoom(tree:PageNode|null|undefined,limits={card_sections:4,fixed_cards:12}):{sections:number;cards:number;why:'repeat'|'sections'|'cards'|null}{
 const nodes=walk(tree);
 if(nodes.some(n=>n.repeat))return {sections:0,cards:0,why:'repeat'};
 const plans=nodes.filter(n=>n.card).map(n=>Object.values(n.card!.content??{})[0] as {mode?:string;limit?:number}|undefined);
 const fixed=plans.reduce((sum,p)=>sum+(p&&p.mode!=='list'&&p.mode!=='route'&&typeof p.limit==='number'?p.limit:0),0);
 const sections=limits.card_sections-plans.length,cards=limits.fixed_cards-fixed;
 return {sections,cards,why:sections<=0?'sections':cards<1?'cards':null};
}
export const ROOM_REASON:Record<'repeat'|'sections'|'cards',string>={
 repeat:'صفحة الفئة بتعرض منتجات الفئة لوحدها، ومينفعش يتحط معاها قسم منتجات تاني.',
 sections:'الصفحة دي فيها 4 أقسام منتجات، ودي أقصى حاجة. امسح واحد الأول.',
 cards:'الصفحة دي فيها 12 منتج ثابت، ودي أقصى حاجة. قلّل عدد المنتجات في قسم تاني الأول.',
};

/** Why a kind cannot go on this page now (the workspace's reason first), or null. */
export function blocked(kind:SectionKind,g:Gallery,tree:PageNode|null|undefined):string|null{
 const own=g.kinds.find(k=>k.kind===kind)?.reason;
 if(own)return own;
 if(PRODUCT_KINDS.includes(kind)){const room=productRoom(tree,g.limits);if(room.why)return ROOM_REASON[room.why]}
 return null;
}

/** The choices a kind starts with, from the shop's own data. */
export function defaults(kind:SectionKind,g:Gallery,tree?:PageNode|null):SectionOptions{
 const d=g.data;
 const cards=productRoom(tree,g.limits).cards;
 const fit=(n:number)=>Math.max(2,Math.min(n,cards>=2?cards-(cards%2):2));
 switch(kind){
  case 'products':return {count:fit(4),pick:[]};
  case 'category':return {count:fit(4),category_id:d.categories[0]?.id};
  case 'categories':return {ids:d.categories.slice(0,6).map(c=>c.id)};
  case 'services':return {button:d.pages.includes('/services')};
  case 'banner':return {background:'brand',link:d.pages.includes('/shop')?'/shop':'/contact'};
  case 'reviews':return {count:2};
  case 'faq':return {count:3};
  case 'hours':return {address:'',hours:'',map:''};
  case 'whatsapp':return {number:d.whatsapp??''};
  default:return {};
 }
}

/** The body the server takes for a kind: only the choices that kind has. */
export function optionsBody(kind:SectionKind,o:SectionOptions):Record<string,unknown>{
 switch(kind){
  case 'products':return o.pick?.length?{count:Math.min(6,Math.max(2,o.pick.length%2?o.pick.length+1:o.pick.length)),pick:o.pick}:{count:o.count??4};
  case 'category':return {count:o.count??4,...(o.category_id?{category_id:o.category_id}:{})};
  case 'categories':return {ids:o.ids??[]};
  case 'services':return {button:!!o.button};
  case 'banner':return {background:o.background??'brand',...(o.background==='photo'&&o.photo?{photo:o.photo}:{}),link:o.link??'/shop'};
  case 'reviews':case 'faq':return {count:o.count};
  case 'hours':return {address:o.address??'',hours:o.hours??'',...(o.map?.trim()?{map:o.map.trim()}:{})};
  case 'whatsapp':return {number:o.number??''};
  default:return {};
 }
}

/** What stops «أضف» on the options step, in plain words. */
export function optionsProblem(kind:SectionKind,o:SectionOptions):string|null{
 if(kind==='banner'&&o.background==='photo'&&!o.photo)return 'اختار صورة للبانر، أو خلي الخلفية لون المحل.';
 if(kind==='categories'&&!(o.ids??[]).length)return 'اختار فئة واحدة على الأقل.';
 if(kind==='whatsapp'&&(o.number??'').replace(/\D/g,'').length<8)return 'اكتب رقم الواتساب زي 01012345678.';
 if(kind==='hours'&&o.map?.trim()&&!googleMapsLink(o.map.trim()))return 'حط لينك المحل من خرايط جوجل، زي https://maps.app.goo.gl/…';
 if(kind==='products'&&(o.pick?.length??0)>6)return 'اختار لحد 6 منتجات.';
 return null;
}

export function money(price:string|null,lang:Lang):string{
 return moneyText(price,lang);
}
