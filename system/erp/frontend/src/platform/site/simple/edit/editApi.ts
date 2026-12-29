// The on-page editor's calls beyond the pages, media and switches clients it shares with the rest
// of the Studio: the drawn page (POST /site/simple/preview with the tree being edited) and the
// product sheet's writes, through Inventory's own product endpoints, which need `inventory`.
import {SiteApiError,siteRequestHeaders} from '../../studio/sitePages';
import type {PageNode} from '../../studio/pagetree';
import type {Lang} from './editModel';
import type {Added,Gallery,SectionKind} from './gallery';
import {t} from './editStrings';
import {NOT_A_PICTURE,opensAsPicture} from '@app/lib/pictures';

export type Drawn={html:string;status:'draft'|'published'|'archived';draft:boolean;products:Record<string,string>};
/** The fields of GET /products/{id} the product sheet uses. */
export type StockProduct={id:string;name:string;name_en?:string|null;retail_price:string|number|null;image_url:string|null;is_active?:boolean;category_id?:string|null};

/** What the Simple Studio's product form writes: the name in both languages, the till's price and
    the category. Everything else stays as the ERP form left it. */
export type ProductBody={name:string;name_en?:string|null;retail_price:string;category_id?:string|null;clear_category?:boolean};

type FetchLike=(input:string,init?:RequestInit)=>Promise<Response>;

async function detail(response:Response):Promise<string>{
 try{
  const data:unknown=await response.json();
  const d=data&&typeof data==='object'?(data as {detail?:unknown}).detail:undefined;
  return typeof d==='string'?d:'';
 }catch{return ''}
}

export function createEditClient(options:{baseUrl:string;fetchImpl?:FetchLike}){
 const {baseUrl}=options;
 const fetchImpl:FetchLike=options.fetchImpl??((input,init)=>fetch(input,init));
 const cookies=()=>typeof document==='undefined'?'':document.cookie;
 async function call<T>(method:string,path:string,body?:unknown):Promise<T>{
  const response=await fetchImpl(`${baseUrl}${path}`,{method,credentials:'include',cache:'no-store',
   headers:siteRequestHeaders(baseUrl,method,body!==undefined,cookies()),body:body===undefined?undefined:JSON.stringify(body)});
  if(!response.ok)throw new SiteApiError(response.status,await detail(response));
  return await response.json() as T;
 }
 return {
  /** The page as a visitor gets it, drawn from the tree being edited (written nowhere). */
  draw:(pageId:string,language:Lang,device:'desktop'|'mobile',tree:PageNode)=>
   call<Drawn>('POST','/site/simple/preview',{page_id:pageId,language,device,tree}),
  /** «+ أضف قسم»: the kinds this workspace can add and the shop's data their previews draw. */
  gallery:()=>call<Gallery>('GET','/site/simple/sections'),
  /** One ready section's rows, built by the server and checked inside the page (written nowhere). */
  addSection:(kind:SectionKind,body:{page_id:string;tree:PageNode;at:number;lang:Lang;options:Record<string,unknown>})=>
   call<Added>('POST',`/site/simple/sections/${kind}`,body),
  product:(id:string)=>call<StockProduct>('GET',`/products/${encodeURIComponent(id)}`),
  /** The selling price: the same one the till uses. */
  setPrice:(id:string,price:string)=>call<StockProduct>('PUT',`/products/${encodeURIComponent(id)}`,{retail_price:price}),
  /** The shop's categories (Inventory's own list). */
  categories:()=>call<{id:string;name:string}[]>('GET','/categories'),
  /** A new product in stock, the ERP's own endpoint and checks (`inventory`). */
  createProduct:(body:ProductBody)=>call<StockProduct>('POST','/products',body),
  updateProduct:(id:string,body:Partial<ProductBody>)=>call<StockProduct>('PUT',`/products/${encodeURIComponent(id)}`,body),
  async setProductImage(id:string,file:File):Promise<{image_url:string}>{
   const body=new FormData();
   body.append('file',file);
   const response=await fetchImpl(`${baseUrl}/products/${encodeURIComponent(id)}/image`,{method:'POST',credentials:'include',
    headers:siteRequestHeaders(baseUrl,'POST',false,cookies()),body});
   if(!response.ok)throw new SiteApiError(response.status,await detail(response));
   return await response.json() as {image_url:string};
  },
 };
}
export type EditClient=ReturnType<typeof createEditClient>;

export const PICTURE_TYPES=['image/png','image/jpeg','image/gif','image/webp'];
export const PICTURE_MAX=5*1024*1024;
/** The plain reason a picture cannot be used, before it is sent (the server says the same). */
export async function pictureProblem(file:File):Promise<string|null>{
 if(!PICTURE_TYPES.includes(file.type))return t('الصورة لازم تكون PNG أو JPEG أو GIF أو WebP.');
 if(file.size>PICTURE_MAX)return t('الصورة أكبر من 5 ميجا. اختار صورة أصغر.');
 return await opensAsPicture(file)?null:t(NOT_A_PICTURE);
}
