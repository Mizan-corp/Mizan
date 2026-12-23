// «النهارده في موقعك» (ADR-017 A1): the shapes of GET /site/simple/today, the existing ERP
// endpoints its one-tap actions call, and the plain words the screen shows. Pure, so the wording,
// the WhatsApp message and the next step are tested without a browser.
import {SiteApiError,siteRequestHeaders} from '../studio/sitePages';
import {getUILang} from '../studio/uiStrings';
import {t,tf} from './simpleStrings';
import {countForm} from './count';
import {stockWarehouseCalls} from './orderWarehouse';

export type TodayKind='order'|'request'|'message'|'tracking';

type Base={id:string;ref:string|null;at:string|null;new:boolean;status:string;next:string|null;waiting:boolean;name:string;phone:string;wa:string|null};
export type OrderItem=Base&{kind:'order';amount:number;payment:string;paid:boolean;address:string|null;note:string|null;lines:{name:string;qty:number}[]};
export type RequestItem=Base&{kind:'request';service:string;note:string};
export type MessageItem=Base&{kind:'message';email:string;message:string;page:string|null};
export type TrackingItem=Base&{kind:'tracking';device:string;times:number;request_id:string};
export type TodayItem=OrderItem|RequestItem|MessageItem|TrackingItem;

export type Section={allowed:boolean;can_act?:boolean;new?:number;waiting?:number;module?:boolean};
export type SectionName='orders'|'requests'|'messages'|'tracking';
export type Today={now:string;since:string|null;window_days:number;sections:Partial<Record<SectionName,Section>>;items:TodayItem[]|null};

export const SECTION_OF:Record<TodayKind,SectionName>={order:'orders',request:'requests',message:'messages',tracking:'tracking'};
export const SECTIONS:SectionName[]=['orders','requests','messages','tracking'];

type FetchLike=(input:string,init?:RequestInit)=>Promise<Response>;

export function createTodayClient(options:{baseUrl:string;fetchImpl?:FetchLike}){
 const {baseUrl}=options;
 const fetchImpl:FetchLike=options.fetchImpl??((input,init)=>fetch(input,init));
 async function call<T>(method:string,path:string,body?:unknown):Promise<T>{
  const headers=siteRequestHeaders(baseUrl,method,body!==undefined,typeof document==='undefined'?'':document.cookie);
  const response=await fetchImpl(`${baseUrl}${path}`,{method,credentials:'include',cache:'no-store',headers,body:body===undefined?undefined:JSON.stringify(body)});
  if(!response.ok){
   let detail='';
   try{const data:unknown=await response.json();const d=data&&typeof data==='object'?(data as {detail?:unknown}).detail:undefined;if(typeof d==='string')detail=d}catch{/* not JSON */}
   throw new SiteApiError(response.status,detail);
  }
  return (await response.json()) as T;
 }
 return {
  today:()=>call<Today>('GET','/site/simple/today'),
  counts:()=>call<Today>('GET','/site/simple/today?items=false'),
  seen:(at:string)=>call<{since:string|null}>('POST','/site/simple/today/seen',{at}),
  /** The Website tab's own order lifecycle (`/site/orders`, site.manage). */
  orderStatus:(id:string,status:string)=>call<{ok:boolean;status:string;payment_status:string}>('POST',`/site/orders/${encodeURIComponent(id)}/status`,{status}),
  /** Where this account's website orders take stock from; the first warehouse on day one. */
  ...stockWarehouseCalls(call),
  /** Help Desk's own enquiry status (`helpdesk:manage`). */
  requestStatus:(id:string,status:'contacted'|'closed')=>call<{status:string}>('PATCH',`/helpdesk/enquiries/${encodeURIComponent(id)}/status`,{status}),
  /** The Website tab's messages inbox. */
  messageRead:(id:string)=>call<{read_at:string|null}>('POST',`/site/forms/submissions/${encodeURIComponent(id)}/read`),
 };
}
export type TodayClient=ReturnType<typeof createTodayClient>;

/** Where each kind already lives in the ERP (opened in a new tab). */
export const ERP_PATH:Record<TodayKind,string>={order:'/website',request:'/helpdesk',message:'/website',tracking:'/website'};

const ORDER_STATUS:Record<string,string>={pending:'مستني تأكيدك',confirmed:'مؤكد',preparing:'بيتحضّر',out_for_delivery:'في الطريق',completed:'اتسلّم',cancelled:'ملغي'};
const REQUEST_STATUS:Record<string,string>={new:'مستني تكلمه',contacted:'اتكلمنا معاه',closed:'مقفول'};
const MESSAGE_STATUS:Record<string,string>={unread:'لسه ما اتقرتش',read:'اتقرت'};
// The visitor's own words on the tracking page (render.TRACK_STEP_LABELS).
const TRACK_STEP:Record<string,string>={received:'تم الاستلام',diagnosis:'الفحص والتشخيص',waiting_parts:'بانتظار قطع غيار',repairing:'جارٍ الإصلاح',ready:'جاهز للاستلام',delivered:'تم التسليم',cancelled:'ملغي'};
const ORDER_NEXT:Record<string,string>={confirmed:'أكّد الطلب',preparing:'ابدأ التحضير',out_for_delivery:'خرج للتوصيل',completed:'العميل استلمه'};
const NEXT_DONE:Record<string,string>={cancelled:'اتلغى الطلب',confirmed:'اتأكد الطلب',preparing:'الطلب بيتحضّر',out_for_delivery:'الطلب خرج للتوصيل',completed:'الطلب اتسلّم',contacted:'اتسجّل إنك كلمته',read:'اتعلّمت إنها اتقرت'};
export const KIND_LABEL:Record<TodayKind,string>={order:'طلب',request:'طلب خدمة',message:'رسالة تواصل',tracking:'متابعة جهاز'};
export const SECTION_LABEL:Record<SectionName,string>={orders:'الطلبات',requests:'طلبات الخدمة',messages:'الرسايل',tracking:'متابعة الصيانة'};
/** Who to ask when a kind is hidden from this account (never an error). */
export const ASK_OWNER:Record<SectionName,string>={
 orders:'طلبات الموقع مش ظاهرة للحساب ده. اطلب من صاحب المحل.',
 requests:'طلبات الخدمة مش ظاهرة للحساب ده. اطلب من صاحب المحل صلاحية الدعم الفني.',
 messages:'رسايل الموقع مش ظاهرة للحساب ده. اطلب من صاحب المحل.',
 tracking:'متابعة الصيانة مش ظاهرة للحساب ده. اطلب من صاحب المحل.',
};

export function statusText(i:TodayItem):string{
 const map=i.kind==='order'?ORDER_STATUS:i.kind==='request'?REQUEST_STATUS:i.kind==='message'?MESSAGE_STATUS:TRACK_STEP;
 return map[i.status]?t(map[i.status]):i.status;
}
export function statusTone(i:TodayItem):'act'|'busy'|'done'|'off'{
 if(i.status==='cancelled'||i.status==='closed')return 'off';
 if(i.kind==='order')return i.status==='pending'?'act':i.status==='completed'?'done':'busy';
 if(i.kind==='request')return i.status==='new'?'act':'done';
 if(i.kind==='message')return i.status==='unread'?'act':'done';
 return i.status==='ready'||i.status==='delivered'?'done':'busy';
}

/** The one-tap step this item offers: its button, and the note after it (a key, so it follows the language switch). */
export function nextAction(i:TodayItem):{to:string;label:string;done:string}|null{
 if(!i.next)return null;
 if(i.kind==='order'&&ORDER_NEXT[i.next])return {to:i.next,label:t(ORDER_NEXT[i.next]),done:NEXT_DONE[i.next]};
 if(i.kind==='request'&&i.next==='contacted')return {to:'contacted',label:t('اتكلمت معاه'),done:NEXT_DONE.contacted};
 if(i.kind==='message'&&i.next==='read')return {to:'read',label:t('علّمها اتقرت'),done:NEXT_DONE.read};
 return null;
}

/** An order may still be cancelled until the customer has it. */
export function canCancel(i:TodayItem):boolean{return i.kind==='order'&&i.status!=='completed'&&i.status!=='cancelled'}

/** The item after its step is done, without waiting for the list to come back. */
export function afterStep(i:TodayItem,to:string):TodayItem{
 if(i.kind==='order'){
  const after:Record<string,string|null>={confirmed:'preparing',preparing:'out_for_delivery',out_for_delivery:'completed',completed:null};
  return {...i,status:to,next:after[to]??null,waiting:to!=='completed'&&to!=='cancelled',paid:i.paid||(to==='completed'&&i.payment==='cod')};
 }
 if(i.kind==='request')return {...i,status:to,next:null,waiting:false};
 if(i.kind==='message')return {...i,status:'read',next:null,waiting:false};
 return i;
}

export function money(amount:number,lang:'ar'|'en'):string{
 const v=amount.toLocaleString('en-US',{maximumFractionDigits:2});
 return lang==='ar'?`${v} ج.م`:`EGP ${v}`;
}

/** «من 5 دقايق», «النهارده 3:15 م», «امبارح», or the date; Latin digits like the rest of the Studio. */
export function whenText(at:string|null,now:Date,lang:'ar'|'en'):string{
 if(!at)return '';
 const d=new Date(at);
 if(Number.isNaN(d.getTime()))return '';
 const min=Math.floor((now.getTime()-d.getTime())/60000);
 if(min<1)return t('دلوقتي');
 if(min<60)return todayCount(min,'minutes');
 const loc=lang==='ar'?'ar-EG-u-nu-latn':'en-GB';
 const time=d.toLocaleTimeString(loc,{hour:'numeric',minute:'2-digit'});
 const day=(x:Date)=>new Date(x.getFullYear(),x.getMonth(),x.getDate()).getTime();
 const days=Math.round((day(now)-day(d))/86400000);
 if(days===0)return tf('النهارده {time}',{time});
 if(days===1)return tf('امبارح {time}',{time});
 return d.toLocaleDateString(loc,{day:'numeric',month:'short'})+' · '+time;
}

/** What one order holds, short: «رامة 8 جيجا، ماوس M90 × 2». */
export function linesText(lines:{name:string;qty:number}[],max=3):string{
 const shown=lines.slice(0,max).map(l=>l.qty>1?`${l.name} × ${l.qty}`:l.name).join(getUILang()==='ar'?'، ':', ');
 return lines.length>max?tf('{items} و{n} كمان',{items:shown,n:lines.length-max}):shown;
}

/** The WhatsApp chat with the customer, the message already written and naming what it is about.
    Arabic unless the site speaks English only. */
export function waLink(i:TodayItem,shop:string,arabic:boolean):string|null{
 if(!i.wa)return null;
 const name=i.name.trim(),who=shop.trim();
 const ar=(()=>{
  const hi=name?`أهلاً ${name}`:'أهلاً';
  const me=who?`، معاك ${who}`:'';
  if(i.kind==='order')return `${hi}${me}. بخصوص طلبك رقم ${i.ref} من موقعنا.`;
  if(i.kind==='request')return `${hi}${me}. بخصوص طلبك ${i.ref}${i.service?` (${i.service})`:''} من موقعنا.`;
  if(i.kind==='tracking')return `${hi}${me}. بخصوص جهازك ${i.device} (كود المتابعة ${i.ref}).`;
  return `${hi}${me}. وصلتنا رسالتك من موقعنا.`;
 })();
 const en=(()=>{
  const hi=name?`Hello ${name}`:'Hello';
  const me=who?`, this is ${who}`:'';
  if(i.kind==='order')return `${hi}${me}. About your order ${i.ref} from our website.`;
  if(i.kind==='request')return `${hi}${me}. About your request ${i.ref}${i.service?` (${i.service})`:''} from our website.`;
  if(i.kind==='tracking')return `${hi}${me}. About your device ${i.device} (tracking code ${i.ref}).`;
  return `${hi}${me}. We got your message from our website.`;
 })();
 return `https://wa.me/${i.wa}?text=${encodeURIComponent(arabic?ar:en)}`;
}

/** Counted phrases in the owner's Arabic: [one, two, three to ten, eleven up]. */
export const TODAY_COUNTS={
 orders:['طلب جديد','طلبين جداد','{n} طلبات جديدة','{n} طلب جديد'],
 requests:['طلب خدمة جديد','طلبين خدمة جداد','{n} طلبات خدمة جديدة','{n} طلب خدمة جديد'],
 messages:['رسالة جديدة','رسالتين جداد','{n} رسايل جديدة','{n} رسالة جديدة'],
 tracking:['عميل سأل على جهازه','عميلين سألوا على أجهزتهم','{n} عملاء سألوا على أجهزتهم','{n} عميل سألوا على أجهزتهم'],
 minutes:['من دقيقة','من دقيقتين','من {n} دقايق','من {n} دقيقة'],
 waiting:['طلب مستني تأكيدك','طلبين مستنيين تأكيدك','{n} طلبات مستنية تأكيدك','{n} طلب مستني تأكيدك'],
} as const;
export function todayCount(n:number,name:keyof typeof TODAY_COUNTS):string{return tf(TODAY_COUNTS[name][countForm(n)],{n})}

/** The home card's lines: what is new since the last visit, then orders still waiting. */
export function newLines(today:Pick<Today,'sections'>):string[]{
 const out:string[]=[];
 for(const s of SECTIONS){const n=today.sections[s]?.new??0;if(today.sections[s]?.allowed&&n>0)out.push(todayCount(n,s))}
 return out;
}
export function newTotal(today:Pick<Today,'sections'>|null):number{
 if(!today)return 0;
 return SECTIONS.reduce((sum,s)=>sum+(today.sections[s]?.allowed?today.sections[s]?.new??0:0),0);
}
export function waitingLine(today:Pick<Today,'sections'>):string{
 const n=today.sections.orders?.allowed?today.sections.orders.waiting??0:0;
 return n>0?todayCount(n,'waiting'):'';
}
export function sinceText(today:Pick<Today,'since'|'window_days'>):string{
 return today.since?t('من آخر مرة فتحت'):tf('في آخر {n} أيام',{n:today.window_days});
}
