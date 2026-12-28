// «اللي وصلك من موقعك» (ADR-017 A1; first called «النهارده في موقعك»): the shapes of
// GET /site/simple/today, the existing ERP endpoints its one-tap actions call, and the plain words
// the screen shows. Pure, so the wording, the WhatsApp replies and the next step are tested
// without a browser.
import {SiteApiError,siteRequestHeaders} from '../studio/sitePages';
import {getUILang} from '../studio/uiStrings';
import {t,tf} from './simpleStrings';
import {countForm} from './count';
import {moneyText} from '../money';
import {stockWarehouseCalls} from './orderWarehouse';

export type TodayKind='order'|'request'|'message'|'tracking';

export type Lang='ar'|'en';
/** `lang`: the language the customer wrote in (today.customer_lang), null when they wrote no letters. */
type Base={id:string;ref:string|null;at:string|null;new:boolean;status:string;next:string|null;waiting:boolean;name:string;phone:string;wa:string|null;lang?:Lang|null};
/** Money is the API's exact decimal text ("265.00"; sf5). */
export type OrderItem=Base&{kind:'order';amount:string;payment:string;paid:boolean;address:string|null;note:string|null;lines:OrderLine[];delivery?:string;
 /** ADR-020 P2-D4: the subtotal, the delivery fee and the zone the visitor chose. */
 subtotal?:string;fee?:string;zone?:string|null;zone_en?:string|null;
 /** ERP-GAPS G3: the stages tap after tap takes it through (hidden ones skipped), and the shop's
     names for the stages these words can't name (renamed in Settings › Stages, or the activity's own). */
 path?:string[];names?:Record<string,{name:string;name_en:string|null}>;
 /** The team's note on the move into the current stage (a cancel's reason), from the stage history. */
 stage_note?:string|null};
export type RequestItem=Base&{kind:'request';service:string;note:string};
export type MessageItem=Base&{kind:'message';email:string;message:string;page:string|null};
export type TrackingItem=Base&{kind:'tracking';device:string;times:number;request_id:string;
 /** The shop's names for the repair stages the ladder's words can't name (renamed, or the activity's own). */
 names?:Record<string,{name:string;name_en:string|null}>};
export type TodayItem=OrderItem|RequestItem|MessageItem|TrackingItem;

export type Section={allowed:boolean;can_act?:boolean;new?:number;waiting?:number;module?:boolean};
export type SectionName='orders'|'requests'|'messages'|'tracking';
/** «فورم التواصل مفيهوش خانة موبايل» (simple/contact_phone.py): `draft` when the field is on in the
    draft and waits for «انشر». */
export type Suggestion={id:'contact_phone';count:number;pages:number;draft:boolean;page:Partial<Record<Lang,string>>};
export type Today={now:string;since:string|null;window_days:number;sections:Partial<Record<SectionName,Section>>;items:TodayItem[]|null;suggestions?:Suggestion[]};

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
  /** The Website tab's own order lifecycle (`/site/orders`, site.orders). */
  orderStatus:(id:string,status:string,note?:string)=>call<{ok:boolean;status:string;payment_status:string;below_zero?:BelowZero[]}>('POST',`/site/orders/${encodeURIComponent(id)}/status`,note?{status,internal_note:note}:{status}),
  /** Where this account's website orders take stock from; the first warehouse on day one. */
  ...stockWarehouseCalls(call),
  /** Help Desk's own enquiry status (`helpdesk:manage`). */
  requestStatus:(id:string,status:'contacted'|'closed')=>call<{status:string}>('PATCH',`/helpdesk/enquiries/${encodeURIComponent(id)}/status`,{status}),
  /** The Website tab's messages inbox. */
  messageRead:(id:string)=>call<{read_at:string|null}>('POST',`/site/forms/submissions/${encodeURIComponent(id)}/read`),
  /** «ضيف خانة الموبايل»: the phone field on in every contact form's draft (public after «انشر»). */
  contactPhone:()=>call<unknown>('POST','/site/simple/contact-phone',{}),
 };
}
export type TodayClient=ReturnType<typeof createTodayClient>;

/** Where each kind already lives in the ERP (opened in a new tab). */
export const ERP_PATH:Record<TodayKind,string>={order:'/website/orders',request:'/helpdesk',message:'/website/messages',tracking:'/repairs'};

const ORDER_STATUS:Record<string,string>={pending:'مستني تأكيدك',confirmed:'مؤكد',preparing:'بيتحضّر',out_for_delivery:'في الطريق',completed:'اتسلّم',cancelled:'ملغي'};
const REQUEST_STATUS:Record<string,string>={new:'مستني تكلمه',contacted:'اتكلمنا معاه',closed:'مقفول'};
const MESSAGE_STATUS:Record<string,string>={unread:'لسه ما اتقرتش',read:'اتقرت'};
// The visitor's own words on the tracking page (render.TRACK_STEP_LABELS).
const TRACK_STEP:Record<string,string>={received:'تم الاستلام',diagnosis:'الفحص والتشخيص',waiting_parts:'بانتظار قطع غيار',repairing:'جارٍ الإصلاح',ready:'جاهز للاستلام',delivered:'تم التسليم',cancelled:'ملغي'};
const ORDER_NEXT:Record<string,string>={confirmed:'أكّد الطلب',preparing:'ابدأ التحضير',out_for_delivery:'خرج للتوصيل',completed:'العميل استلمه'};
const NEXT_DONE:Record<string,string>={cancelled:'اتلغى الطلب',confirmed:'اتأكد الطلب',preparing:'الطلب بيتحضّر',out_for_delivery:'الطلب خرج للتوصيل',completed:'الطلب اتسلّم',contacted:'اتسجّل إنك كلمته',read:'اتعلّمت إنها اتقرت'};
/** The card's «جديد» agrees with what it names: «رسالة تواصل جديدة», «متابعة جهاز جديدة». */
export const NEW_BADGE:Record<TodayKind,string>={order:'جديد',request:'جديد',message:'جديدة',tracking:'جديدة'};
export const KIND_LABEL:Record<TodayKind,string>={order:'طلب',request:'طلب خدمة',message:'رسالة تواصل',tracking:'متابعة جهاز'};
export const SECTION_LABEL:Record<SectionName,string>={orders:'الطلبات',requests:'طلبات الخدمة',messages:'الرسايل',tracking:'متابعة الصيانة'};
/** Who to ask when a kind is hidden from this account (never an error). */
export const ASK_OWNER:Record<SectionName,string>={
 orders:'طلبات الموقع مش ظاهرة للحساب ده. اطلب من صاحب المحل.',
 requests:'طلبات الخدمة مش ظاهرة للحساب ده. اطلب من صاحب المحل صلاحية الدعم الفني.',
 messages:'رسايل الموقع مش ظاهرة للحساب ده. اطلب من صاحب المحل.',
 tracking:'متابعة الصيانة مش ظاهرة للحساب ده. اطلب من صاحب المحل.',
};

/** A stage's name as the shop set it, in the screen's language; null when these words name it. */
function shopName(i:OrderItem|TrackingItem,id:string):string|null{
 const n=i.names?.[id];
 return n?(getUILang()==='en'&&n.name_en)||n.name:null;
}

export function statusText(i:TodayItem):string{
 if(i.kind==='order'||i.kind==='tracking'){const own=shopName(i,i.status);if(own)return own;}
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
 if(i.kind==='order'&&shopName(i,i.next))return {to:i.next,label:tf('انقله لـ «{stage}»',{stage:shopName(i,i.next)!}),done:'اتنقل الطلب'};
 if(i.kind==='request'&&i.next==='contacted')return {to:'contacted',label:t('اتكلمت معاه'),done:NEXT_DONE.contacted};
 if(i.kind==='message'&&i.next==='read')return {to:'read',label:t('علّمها اتقرت'),done:NEXT_DONE.read};
 return null;
}

/** An order may still be cancelled until the customer has it. */
export function canCancel(i:TodayItem):boolean{return i.kind==='order'&&i.status!=='completed'&&i.status!=='cancelled'}

/** A product an order left below zero in stock (POST /site/orders/{id}/status `below_zero`). */
export type BelowZero={product_id:string;name:string;qty:number};

/** One line for the owner when taking an order on left products below zero: which, and by how
    much. Empty when none did. */
export function belowZeroLine(list:BelowZero[]|undefined):string{
 if(!list?.length)return '';
 const minus=(q:number)=>'\u2212'+Math.abs(q).toLocaleString('en-US');
 return tf('المخزون بقى بالسالب: {items}. صحّح الكمية في المخزن.',{items:list.map(b=>`${b.name} (${minus(b.qty)})`).join('، ')});
}

/** The item after its step is done, without waiting for the list to come back. The owner has
    dealt with it, so it is no longer counted as new. */
export function afterStep(i:TodayItem,to:string,note?:string):TodayItem{
 if(i.kind==='order'){
  const after:Record<string,string|null>={confirmed:'preparing',preparing:i.delivery&&i.delivery!=='delivery'?'completed':'out_for_delivery',out_for_delivery:'completed',completed:null};
  const rest=i.path?(i.path.includes(to)?i.path.slice(i.path.indexOf(to)+1):[]):undefined;
  return {...i,new:false,status:to,next:rest?rest[0]??null:after[to]??null,path:rest,waiting:to!=='completed'&&to!=='cancelled',paid:i.paid||(to==='completed'&&i.payment==='cod'),stage_note:note||null};
 }
 if(i.kind==='request')return {...i,new:false,status:to,next:null,waiting:false};
 if(i.kind==='message')return {...i,new:false,status:'read',next:null,waiting:false};
 return i;
}

/** Still waiting on the owner: an order to confirm, a request to call back, a message to read. */
export function needsYou(i:TodayItem):boolean{
 return i.kind==='order'?i.status==='pending':i.kind==='request'?i.status==='new':i.kind==='message'?i.status==='unread':false;
}

/** The counts as the list stands now: they drop as the owner works through it, with no reload. */
export function countsOf(today:Pick<Today,'sections'|'items'>):Pick<Today,'sections'>{
 const sections:Today['sections']={};
 for(const s of SECTIONS){
  const sec=today.sections[s];
  if(!sec?.allowed){sections[s]=sec;continue}
  const mine=(today.items??[]).filter(i=>SECTION_OF[i.kind]===s);
  sections[s]={...sec,new:mine.filter(i=>i.new).length,waiting:mine.filter(needsYou).length};
 }
 return {sections};
}

/** How the order reaches the customer and what that added (ADR-020 P2-D4): «التوصيل لـ «السويس»: 50 ج.م»,
    «استلام من المحل», or nothing for an order placed before zones (delivery with no fee). */
export function deliveryText(i:OrderItem,lang:'ar'|'en'):string{
 if(i.delivery==='pickup')return t('استلام من المحل');
 if(!i.zone)return '';
 const fee=i.fee&&Number(i.fee)>0?money(i.fee,lang):t('التوصيل مجاني');
 // The zone in the screen's language: its English name on an English screen when it has one. The
 // name is isolated (FSI…PDI): an Arabic one in an English line took the fee into its run (sf5).
 const zone=lang==='en'&&i.zone_en?i.zone_en:i.zone;
 return tf('التوصيل لـ «{zone}»: {fee}',{zone:`\u2068${zone}\u2069`,fee});
}

/** As the shop writes money: «1,855 ج.م», "265.50 EGP". */
export function money(amount:string|number,lang:'ar'|'en'):string{return moneyText(amount,lang)}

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
/** An order line: the product's name and its English name, as the order kept them (E1-06). */
export type OrderLine={name:string;name_en?:string|null;qty:number};
export function linesText(lines:OrderLine[],max=3):string{
 const en=getUILang()==='en';
 const shown=lines.slice(0,max).map(l=>{const name=en&&l.name_en?l.name_en:l.name;return l.qty>1?`${name} × ${l.qty}`:name}).join(en?', ':'، ');
 return lines.length>max?tf('{items} و{n} كمان',{items:shown,n:lines.length-max}):shown;
}

/** Ready replies the owner picks before WhatsApp opens. */
export type ReplyId='about'|'confirmed'|'out'|'pickup'|'received'|'call'|'thanks'|'ready';
export const REPLY_LABEL:Record<ReplyId,string>={about:'تواصل عادي',confirmed:'اتأكد الطلب',out:'خرج للتوصيل',pickup:'جاهز للاستلام',
 received:'وصلنا الطلب',call:'هنكلمك',thanks:'شكراً على رسالتك',ready:'الجهاز جاهز'};
export function replyIds(i:TodayItem):ReplyId[]{
 if(i.kind==='order')return ['received','confirmed','out','pickup','about'];
 if(i.kind==='request')return ['about','received','call'];
 if(i.kind==='message')return ['about','thanks'];
 return ['about','ready'];
}
/** The reply that fits where the item stands. */
export function defaultReply(i:TodayItem):ReplyId{
 if(i.kind==='order'&&i.status==='pending')return 'received';
 if(i.kind==='order')return i.status==='confirmed'||i.status==='preparing'?'confirmed':i.status==='out_for_delivery'?(i.delivery&&i.delivery!=='delivery'?'pickup':'out'):'about';
 if(i.kind==='request')return i.status==='new'?'received':i.status==='contacted'?'call':'about';
 if(i.kind==='tracking')return i.status==='ready'?'ready':'about';
 return 'about';
}
/** The customer's language for the message: theirs when they wrote any letters, else the site's first. */
export function replyLang(i:TodayItem,siteArabic:boolean):Lang{return i.lang??(siteArabic?'ar':'en')}

export type ShopName=string|Partial<Record<Lang,string>>;
function shopIn(shop:ShopName,lang:Lang):string{
 if(typeof shop==='string')return shop.trim();
 return (shop[lang]||shop[lang==='ar'?'en':'ar']||'').trim();
}

/** The message itself, in `lang`, naming the order, request or device and its code. */
export function replyText(i:TodayItem,reply:ReplyId,lang:Lang,shop:ShopName):string{
 const name=i.name.trim(),who=shopIn(shop,lang),ref=i.ref??'';
 const due=i.kind==='order'&&i.payment==='cod'&&!i.paid?money(i.amount,lang):'';
 const svc=i.kind==='request'&&i.service?` (${i.service})`:'';
 if(lang==='ar'){
  const hi=`${name?`أهلاً ${name}`:'أهلاً'}${who?`، معاك ${who}`:''}.`;
  if(i.kind==='order'){
   if(reply==='received')return `${hi} طلبك وصلنا، ورقمه ${ref}${due?`، والمطلوب عند الاستلام ${due}`:''}. هنراجعه ونأكّده معاك قريب.`;
   if(reply==='confirmed')return `${hi} طلبك رقم ${ref} اتأكد وبنجهّزه، وهنبلّغك أول ما يخرج.`;
   if(reply==='out')return `${hi} طلبك رقم ${ref} خرج للتوصيل وهيوصلك قريب.${due?` المطلوب عند الاستلام ${due}.`:''}`;
   if(reply==='pickup')return `${hi} طلبك رقم ${ref} جاهز، تقدر تيجي تستلمه في الوقت اللي يناسبك.${due?` المطلوب عند الاستلام ${due}.`:''}`;
   return `${hi} بخصوص طلبك رقم ${ref} من موقعنا.`;
  }
  if(i.kind==='request'){
   if(reply==='received')return `${hi} وصلنا طلبك ${ref}${svc} من موقعنا، وهنراجعه ونرد عليك.`;
   if(reply==='call')return `${hi} بخصوص طلبك ${ref}${svc}: هنكلمك في أقرب وقت. إمتى يناسبك؟`;
   return `${hi} بخصوص طلبك ${ref}${svc} من موقعنا.`;
  }
  if(i.kind==='tracking'){
   if(reply==='ready')return `${hi} جهازك ${i.device} (كود المتابعة ${ref}) جاهز، تقدر تيجي تستلمه.`;
   return `${hi} بخصوص جهازك ${i.device} (كود المتابعة ${ref}).`;
  }
  if(reply==='thanks')return `${hi} شكراً على رسالتك من موقعنا، وده ردنا عليك:`;
  return `${hi} وصلتنا رسالتك من موقعنا.`;
 }
 const hi=`${name?`Hello ${name}`:'Hello'}${who?`, this is ${who}`:''}.`;
 if(i.kind==='order'){
  if(reply==='received')return `${hi} We got your order ${ref}.${due?` Amount due when you receive it: ${due}.`:''} We will review it and confirm it with you soon.`;
  if(reply==='confirmed')return `${hi} Your order ${ref} is confirmed and we are preparing it. We will let you know as soon as it leaves.`;
  if(reply==='out')return `${hi} Your order ${ref} is out for delivery and will reach you soon.${due?` Amount due on delivery: ${due}.`:''}`;
  if(reply==='pickup')return `${hi} Your order ${ref} is ready. You can pick it up whenever suits you.${due?` Amount due on pickup: ${due}.`:''}`;
  return `${hi} About your order ${ref} from our website.`;
 }
 if(i.kind==='request'){
  if(reply==='received')return `${hi} We received your request ${ref}${svc} from our website. We will look at it and get back to you.`;
  if(reply==='call')return `${hi} About your request ${ref}${svc}: we will call you soon. When suits you?`;
  return `${hi} About your request ${ref}${svc} from our website.`;
 }
 if(i.kind==='tracking'){
  if(reply==='ready')return `${hi} Your device ${i.device} (tracking code ${ref}) is ready. You can come and pick it up.`;
  return `${hi} About your device ${i.device} (tracking code ${ref}).`;
 }
 if(reply==='thanks')return `${hi} Thank you for your message on our website. Here is our answer:`;
 return `${hi} We got your message from our website.`;
}

/** The WhatsApp chat with the customer, the reply already written. */
export function waLink(i:TodayItem,shop:ShopName,lang:Lang,reply:ReplyId=defaultReply(i)):string|null{
 if(!i.wa)return null;
 return `https://wa.me/${i.wa}?text=${encodeURIComponent(replyText(i,reply,lang,shop))}`;
}

/** Counted phrases in the owner's Arabic: [one, two, three to ten, eleven up]. */
export const TODAY_COUNTS={
 orders:['طلب جديد','طلبين جداد','{n} طلبات جديدة','{n} طلب جديد'],
 requests:['طلب خدمة جديد','طلبين خدمة جداد','{n} طلبات خدمة جديدة','{n} طلب خدمة جديد'],
 messages:['رسالة جديدة','رسالتين جداد','{n} رسايل جديدة','{n} رسالة جديدة'],
 tracking:['عميل سأل على جهازه','عميلين سألوا على أجهزتهم','{n} عملاء سألوا على أجهزتهم','{n} عميل سألوا على أجهزتهم'],
 minutes:['من دقيقة','من دقيقتين','من {n} دقايق','من {n} دقيقة'],
 waiting:['طلب مستني تأكيدك','طلبين مستنيين تأكيدك','{n} طلبات مستنية تأكيدك','{n} طلب مستني تأكيدك'],
 waiting_requests:['طلب خدمة مستني مكالمتك','طلبين خدمة مستنيين مكالمتك','{n} طلبات خدمة مستنية مكالمتك','{n} طلب خدمة مستني مكالمتك'],
 waiting_messages:['رسالة لسه ما اتقرتش','رسالتين لسه ما اتقروش','{n} رسايل لسه ما اتقروش','{n} رسالة لسه ما اتقروش'],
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
/** What still waits on the owner: orders to confirm, requests to call back, messages to read. */
export function waitingLines(today:Pick<Today,'sections'>):string[]{
 const out:string[]=[];
 const add=(s:SectionName,name:keyof typeof TODAY_COUNTS)=>{const n=today.sections[s]?.allowed?today.sections[s]?.waiting??0:0;if(n>0)out.push(todayCount(n,name))};
 add('orders','waiting');add('requests','waiting_requests');add('messages','waiting_messages');
 return out;
}
export function sinceText(today:Pick<Today,'since'|'window_days'>):string{
 return today.since?t('من آخر مرة فتحت'):tf('في آخر {n} أيام',{n:today.window_days});
}
/** What the list covers, said plainly: it is not just today. */
export function coverText(today:Pick<Today,'window_days'>):string{
 return tf('آخر {n} أيام، واللي لسه مستنيك',{n:today.window_days});
}
