// Delivery zones, fees and pickup (ADR-020 P2-D4): the API shapes of /site/delivery and the pure
// checks both owner screens use (the ERP's Website tab and the Simple Studio's «التوصيل» card).
// The checkout prices every order on the server from these rows; nothing here is a price a visitor
// pays.
import {latinDigits,readAmount} from '@/lib/format';
import {SiteApiError,siteRequestHeaders} from '../studio/sitePages';
import {getUILang} from '../studio/uiStrings';
import {t,tf} from './simpleStrings';

export type DeliveryZone={id:string;name:string;name_en:string|null;fee:string;free_above:string|null;active:boolean;position:number;
 /** The governorate the zone is: the country profile's id ("EG-SUZ"); null for the owner's own area. */
 region?:string|null;
 /** How long a delivery there takes, in days (both null: not said; 0: the same day). */
 days_min?:number|null;days_max?:number|null};
export type Pickup={enabled:boolean;address:string|null;address_en:string|null;
 /** «اعرض مدة التجهيز للاستلام»: off, pickup says «هنبلغك لما طلبك يجهز» (absent: on). */
 show_ready?:boolean};
/** The weekdays the shop doesn't deliver, as the API names them. */
export type Weekday='mon'|'tue'|'wed'|'thu'|'fri'|'sat'|'sun';
/** Saturday first, as an Egyptian week reads. */
export const WEEK:Weekday[]=['sat','sun','mon','tue','wed','thu','fri'];
export const WEEKDAY_NAMES:Record<Weekday,string>={sat:'السبت',sun:'الأحد',mon:'الاتنين',tue:'التلات',wed:'الأربع',thu:'الخميس',fri:'الجمعة'};
export type DeliveryView={zones:DeliveryZone[];pickup:Pickup;closed_days?:Weekday[]};
/** The shop's warranty and returns lines on every product page (empty: not shown). */
export type Promises={warranty:string|null;warranty_en:string|null;returns:string|null;returns_en:string|null};
export const PROMISE_MAX=160;
export type ZoneDraft={name:string;name_en:string;fee:string;free_above:string;active:boolean;days_min?:string;days_max?:string;region?:string};
export const EMPTY_ZONE:ZoneDraft={name:'',name_en:'',fee:'',free_above:'',active:true,days_min:'',days_max:'',region:''};
/** One region of the workspace's country profile (GET /settings/country, E1-03). */
export type Region={id:string;ar:string;en:string};
export type CountryProfile={code:string;regions:Region[];regions_label:{ar:string;en:string}};
const DAYS=/^\d{1,2}$/;


export function zoneDraft(z:DeliveryZone):ZoneDraft{
 return {name:z.name,name_en:z.name_en??'',fee:trimMoney(z.fee),free_above:z.free_above?trimMoney(z.free_above):'',active:z.active,
  days_min:z.days_min==null?'':String(z.days_min),days_max:z.days_max==null?'':String(z.days_max),region:z.region??''};
}

function trimMoney(v:string):string{return v.endsWith('.00')?v.slice(0,-3):v}

/** Why this zone can't be saved, in the owner's words; null when it can. */
export function zoneProblem(d:ZoneDraft):string|null{
 if(!d.name.trim())return t('اكتب اسم المنطقة.');
 const fee=d.fee.trim();
 if(!fee)return t('اكتب مصاريف التوصيل، أو 0 لو التوصيل مجاني.');
 if(!readAmount(fee,2))return t('مصاريف التوصيل رقم، والكسور لحد قرشين.');
 if(d.free_above.trim()&&!readAmount(d.free_above,2)?.gt(0))return t('«مجاني من» رقم أكبر من صفر، أو سيبه فاضي.');
 const lo=latinDigits(d.days_min??'').trim(),hi=latinDigits(d.days_max??'').trim();
 if((lo&&(!DAYS.test(lo)||Number(lo)>60))||(hi&&(!DAYS.test(hi)||Number(hi)>60)))return t('مدة التوصيل عدد أيام من 0 لـ 60، أو سيبها فاضية.');
 if(lo&&hi&&Number(hi)<Number(lo))return t('أقل مدة توصيل لازم تكون أقل من أو قد أطول مدة.');
 return null;
}

export function zoneBody(d:ZoneDraft){
 const lo=latinDigits(d.days_min??'').trim(),hi=latinDigits(d.days_max??'').trim();
 return {name:d.name.trim(),name_en:d.name_en.trim()||null,fee:readAmount(d.fee,2)!.toString(),
  free_above:readAmount(d.free_above,2)?.toString()??null,active:d.active,
  days_min:lo?Number(lo):hi?Number(hi):null,days_max:hi?Number(hi):lo?Number(lo):null,
  ...(d.region?{region:d.region}:{})};
}

export function feeText(z:Pick<DeliveryZone,'fee'|'free_above'>):string{
 const fee=Number(z.fee);
 const base=fee>0?tf('{fee} ج.م',{fee:trimMoney(z.fee)}):t('التوصيل مجاني');
 return z.free_above&&fee>0?tf('{base} · مجاني من {above} ج.م',{base,above:trimMoney(z.free_above)}):base;
}

/** How long a delivery takes, the way the shop's pages say it (site/delivery.py days_text): «يصلك خلال
    1–2 أيام», "Arrives in 1–2 days"; '' when the zone doesn't say. */
export function daysText(min:number|null|undefined,max:number|null|undefined,lang:'ar'|'en'=getUILang()==='en'?'en':'ar'):string{
 let lo=min??max,hi=max??min;
 if(lo==null||hi==null)return '';
 const ar=lang==='ar';
 if(hi===0)return ar?'يصلك في نفس اليوم':'Arrives the same day';
 if(lo===0&&hi===1)return ar?'يصلك في نفس اليوم أو تاني يوم':'Arrives the same or the next day';
 if(lo===0)lo=hi;
 if(!ar)return lo!==hi?`Arrives in ${lo}\u2013${hi} days`:hi===1?'Arrives in 1 day':`Arrives in ${hi} days`;
 if(lo===hi)return hi===1?'يصلك خلال يوم':hi===2?'يصلك خلال يومين':hi<=10?`يصلك خلال ${hi} أيام`:`يصلك خلال ${hi} يوم`;
 return `يصلك خلال ${lo}\u2013${hi} `+(hi<=10?'أيام':'يوم');
}

/** One line about what visitors get at checkout. */
export function summaryText(v:DeliveryView):string{
 const on=v.zones.filter(z=>z.active);
 if(!on.length&&!v.pickup.enabled)return t('التوصيل مش متظبط: الموقع بيقول للعميل إنكم هتتفقوا معاه على التوصيل.');
 const parts:string[]=[];
 if(on.length===1)parts.push(tf('التوصيل لـ «{zone}»',{zone:(getUILang()==='en'&&on[0].name_en)||on[0].name}));
 else if(on.length>1)parts.push(tf('التوصيل لـ {n} مناطق',{n:on.length}));
 if(v.pickup.enabled)parts.push(t('الاستلام من المحل'));
 return parts.join(' · ');
}

type FetchLike=(input:string,init?:RequestInit)=>Promise<Response>;

export function createDeliveryClient(options:{baseUrl:string;fetchImpl?:FetchLike}){
 const {baseUrl}=options;
 const fetchImpl:FetchLike=options.fetchImpl??((input,init)=>fetch(input,init));
 async function call<T>(method:string,path:string,body?:unknown):Promise<T>{
  const headers=siteRequestHeaders(baseUrl,method,body!==undefined,typeof document==='undefined'?'':document.cookie);
  const r=await fetchImpl(`${baseUrl}${path}`,{method,credentials:'include',cache:'no-store',headers,body:body===undefined?undefined:JSON.stringify(body)});
  if(!r.ok){
   let detail='';
   try{const d=await r.json() as {detail?:unknown};if(typeof d?.detail==='string')detail=d.detail}catch{/* not JSON */}
   throw new SiteApiError(r.status,detail);
  }
  return await r.json() as T;
 }
 return {
  get:()=>call<DeliveryView>('GET','/site/delivery'),
  addZone:(d:ZoneDraft)=>call<DeliveryView>('POST','/site/delivery/zones',zoneBody(d)),
  updateZone:(id:string,d:ZoneDraft)=>call<DeliveryView>('PUT',`/site/delivery/zones/${id}`,zoneBody(d)),
  deleteZone:(id:string)=>call<DeliveryView>('DELETE',`/site/delivery/zones/${id}`),
  orderZones:(ids:string[])=>call<DeliveryView>('PUT','/site/delivery/zones/order',{ids}),
  putPickup:(p:Pickup)=>call<DeliveryView>('PUT','/site/delivery/pickup',{enabled:p.enabled,address:p.address||null,address_en:p.address_en||null,
   show_ready:p.show_ready!==false}),
  putClosedDays:(days:Weekday[])=>call<DeliveryView>('PUT','/site/delivery/calendar',{closed_days:days}),
  country:()=>call<CountryProfile>('GET','/settings/country'),
  promises:()=>call<Promises>('GET','/site/delivery/promises'),
  putPromises:(p:Promises)=>call<Promises>('PUT','/site/delivery/promises',{warranty:p.warranty?.trim()||null,
   warranty_en:p.warranty_en?.trim()||null,returns:p.returns?.trim()||null,returns_en:p.returns_en?.trim()||null}),
 };
}
export type DeliveryClient=ReturnType<typeof createDeliveryClient>;
