// The Simple Studio's «المنتجات» screen (products.html): the product form's rules and the body it
// writes through Inventory's own endpoints. Pure, so the rules are tested without a browser.
import {parsePrice,type Lang} from './editModel';
import type {ProductBody} from './editApi';

export type ProductForm={name:string;name_en:string;price:string;category_id:string;on_site:boolean};
export const NAME_MAX=256;

/** What stops «احفظ», in plain words; null when the form can be saved. */
export function formProblem(f:ProductForm):string|null{
 if(!f.name.trim())return 'اكتب اسم المنتج بالعربي.';
 if(f.name.trim().length>NAME_MAX||f.name_en.trim().length>NAME_MAX)return 'الاسم أطول من اللازم.';
 if(parsePrice(f.price)===null)return 'اكتب السعر بالأرقام، زي 265 أو 99.50';
 return null;
}

/** The body for a new product. */
export function createBody(f:ProductForm):ProductBody{
 return {name:f.name.trim(),name_en:f.name_en.trim()||null,retail_price:parsePrice(f.price)!,
  ...(f.category_id?{category_id:f.category_id}:{})};
}

/** Only what changed, so an edit here never rewrites what the ERP form set. */
export function updateBody(f:ProductForm,was:ProductForm):Partial<ProductBody>{
 const out:Partial<ProductBody>={};
 if(f.name.trim()!==was.name.trim())out.name=f.name.trim();
 // An empty English name is sent as "", which the ERP reads as «clear it».
 if(f.name_en.trim()!==was.name_en.trim())out.name_en=f.name_en.trim();
 const price=parsePrice(f.price);
 if(price!==null&&Number(price)!==Number(parsePrice(was.price)??NaN))out.retail_price=price;
 if(f.category_id!==was.category_id){
  if(f.category_id)out.category_id=f.category_id;else out.clear_category=true;
 }
 return out;
}

export function priceLabel(price:string|number|null,lang:Lang):string{
 const n=Number(price);
 if(price===null||price===''||!Number.isFinite(n))return '';
 const v=n.toLocaleString('en-US',{maximumFractionDigits:2});
 return lang==='ar'?`${v} ج.م`:`EGP ${v}`;
}

export function priceInput(price:string|number|null):string{
 const n=Number(price);
 if(price===null||price===''||!Number.isFinite(n))return '';
 return String(Math.round(n*100)/100);
}

/** «غيّر أسعار كتير»: a price typed in one row, with the price it had. Nothing is written while
    typing; «احفظ الأسعار» writes them together (see Products.tsx for why). */
export type PriceEdit={id:string;was:string;typed:string;name:string};
export type PriceChange={id:string;was:string;value:string;name:string};

/** The rows «احفظ الأسعار» would write, and the rows whose typing is not a price. A row typed back
    to its old price is no change. */
export function priceChanges(edits:Record<string,PriceEdit>):{ready:PriceChange[];bad:string[]}{
 const ready:PriceChange[]=[],bad:string[]=[];
 for(const e of Object.values(edits)){
  const value=parsePrice(e.typed);
  if(value===null){if(e.typed.trim()!==e.was.trim())bad.push(e.id);continue}
  if(Number(value)!==Number(parsePrice(e.was)??NaN))ready.push({id:e.id,was:e.was,value,name:e.name});
 }
 return {ready,bad};
}
