// Moving a website order on day one (owner trial round 6): where its goods leave from, and the
// plain reason when a change is refused. Shared by «النهارده» and the ERP's Website tab, so both
// offer the same one tap and never revert silently. Pure apart from the two calls.
import {SiteApiError} from '../studio/sitePages';
import {getUILang} from '../studio/uiStrings';
import {t,tf} from './simpleStrings';

export type WarehouseOption={id:string;name:string};
/** GET /site/orders/stock-warehouse */
export type StockWarehouse={warehouse:WarehouseOption|null;warehouses:WarehouseOption[];any_warehouse:boolean;can_create:boolean;suggested_name:string};
export type StockWarehouseChoice={create:true;name:string}|{warehouse_id:string};

type Call=<T>(method:string,path:string,body?:unknown)=>Promise<T>;
export function stockWarehouseCalls(call:Call){
 return {
  stockWarehouse:()=>call<StockWarehouse>('GET','/site/orders/stock-warehouse'),
  setStockWarehouse:(choice:StockWarehouseChoice)=>call<StockWarehouse>('POST','/site/orders/stock-warehouse',choice),
 };
}

/** The server's word for "no warehouse known for this change" (storefront/service.NEEDS_WAREHOUSE).
 * Other 409s are a move the order's stages refuse (ERP-GAPS G3): they're said as they are. */
export const NEEDS_WAREHOUSE='حدد المخزن اللي بضاعة طلبات الموقع بتطلع منه الأول';
export function needsWarehouse(e:unknown):boolean{return e instanceof SiteApiError&&e.status===409&&e.detail===NEEDS_WAREHOUSE}

/** What the screen offers when an order needs a warehouse first. */
export type WarehouseFix=
 |{kind:'create';name:string;label:string;text:string}
 |{kind:'pick';options:WarehouseOption[];text:string}
 |{kind:'ask';text:string};

export function warehouseFix(s:StockWarehouse):WarehouseFix{
 if(s.can_create){
  const name=getUILang()==='en'?'Shop':(s.suggested_name||'المحل');
  return {kind:'create',name,label:tf('اعمل مخزن «{name}» واستخدمه',{name}),
   text:t('لسه مفيش مخزن في حسابك. بضاعة الطلب لازم تطلع من مخزن عشان المخزون يفضل مظبوط.')};
 }
 if(s.warehouses.length)return {kind:'pick',options:s.warehouses,text:t('اختار المخزن اللي بضاعة طلبات الموقع بتطلع منه. أي طلب تأكّده بعد كده بضاعته هتطلع منه.')};
 return {kind:'ask',text:s.any_warehouse?t('مفيش مخزن متاح لحسابك. اطلب من صاحب المحل يحدد لك مخزن.')
  :t('لسه مفيش مخزن، وإضافة مخزن محتاجة صلاحية الإعدادات. اطلب من صاحب المحل يعمل مخزن أو يحدد لك واحد.')};
}

const ARABIC=/[\u0600-\u06FF]/;
/** The plain reason an order change was refused, in the screen's language. Never empty. */
export function orderErrorText(e:unknown):string{
 const err=e instanceof SiteApiError?e:null;
 const ar=getUILang()==='ar';
 if(!err)return t('مفيش اتصال بميزان دلوقتي. اتأكد من النت وجرّب تاني.');
 if(err.status===401)return t('خرجت من حسابك. ادخل تاني وجرّب.');
 if(err.status===403){
  if(/csrf/i.test(err.detail))return t('الجلسة مش متأكدة إنها إنت. حدّث الصفحة وجرّب تاني.');
  // A read-only or suspended workspace says why in Arabic; the permission refusal is generic.
  if(ar&&ARABIC.test(err.detail)&&!err.detail.startsWith('ليس لديك صلاحية'))return err.detail;
  return t('الحساب ده مش من حقه يغيّر حالة طلبات الموقع. اطلب من صاحب المحل صلاحية الموقع.');
 }
 if(/الرصيد غير كاف|المخزون غير كافي/.test(err.detail))return t('المخزون مش مكفّي المنتج ده في المخزن. زوّد المخزون في ميزان، أو الغِ الطلب.');
 if(ar&&ARABIC.test(err.detail))return err.detail;
 if(!ar&&err.detailEn)return err.detailEn;
 return t('مقدرناش نغيّر الحالة. جرّب تاني.');
}
