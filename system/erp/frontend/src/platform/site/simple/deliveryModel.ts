// Delivery zones, fees and pickup (ADR-020 P2-D4): the API shapes of /site/delivery and the pure
// checks both owner screens use (the ERP's Website tab and the Simple Studio's «التوصيل» card).
// The checkout prices every order on the server from these rows; nothing here is a price a visitor
// pays.
import {SiteApiError,siteRequestHeaders} from '../studio/sitePages';
import {t,tf} from './simpleStrings';

export type DeliveryZone={id:string;name:string;name_en:string|null;fee:string;free_above:string|null;active:boolean;position:number};
export type Pickup={enabled:boolean;address:string|null;address_en:string|null};
export type DeliveryView={zones:DeliveryZone[];pickup:Pickup};
export type ZoneDraft={name:string;name_en:string;fee:string;free_above:string;active:boolean};
export const EMPTY_ZONE:ZoneDraft={name:'',name_en:'',fee:'',free_above:'',active:true};

const MONEY=/^\d{1,10}(\.\d{1,2})?$/;

export function zoneDraft(z:DeliveryZone):ZoneDraft{
 return {name:z.name,name_en:z.name_en??'',fee:trimMoney(z.fee),free_above:z.free_above?trimMoney(z.free_above):'',active:z.active};
}

function trimMoney(v:string):string{return v.endsWith('.00')?v.slice(0,-3):v}

/** Why this zone can't be saved, in the owner's words; null when it can. */
export function zoneProblem(d:ZoneDraft):string|null{
 if(!d.name.trim())return t('اكتب اسم المنطقة.');
 const fee=d.fee.trim()===''?'0':d.fee.trim();
 if(!MONEY.test(fee))return t('مصاريف التوصيل رقم، والكسور لحد قرشين.');
 if(d.free_above.trim()&&(!MONEY.test(d.free_above.trim())||Number(d.free_above)<=0))return t('«مجاني من» رقم أكبر من صفر، أو سيبه فاضي.');
 return null;
}

export function zoneBody(d:ZoneDraft){
 return {name:d.name.trim(),name_en:d.name_en.trim()||null,fee:d.fee.trim()||'0',
  free_above:d.free_above.trim()||null,active:d.active};
}

export function feeText(z:Pick<DeliveryZone,'fee'|'free_above'>):string{
 const fee=Number(z.fee);
 const base=fee>0?tf('{fee} ج.م',{fee:trimMoney(z.fee)}):t('التوصيل مجاني');
 return z.free_above&&fee>0?tf('{base} · مجاني من {above} ج.م',{base,above:trimMoney(z.free_above)}):base;
}

/** One line about what visitors get at checkout. */
export function summaryText(v:DeliveryView):string{
 const on=v.zones.filter(z=>z.active);
 if(!on.length&&!v.pickup.enabled)return t('التوصيل مش متظبط: الطلبات بتتسجل من غير مصاريف توصيل.');
 const parts:string[]=[];
 if(on.length===1)parts.push(tf('التوصيل لـ «{zone}»',{zone:on[0].name}));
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
  putPickup:(p:Pickup)=>call<DeliveryView>('PUT','/site/delivery/pickup',{enabled:p.enabled,address:p.address||null,address_en:p.address_en||null}),
 };
}
export type DeliveryClient=ReturnType<typeof createDeliveryClient>;
