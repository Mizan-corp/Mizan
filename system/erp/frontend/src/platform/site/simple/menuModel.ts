// The menu and page bottom (ADR-017 Phase 3): the API shapes of /site/simple/menu and the rows
// the screen edits. A list is the links that show, in order, then the ones that do not: the
// site's pages that are not in it, the categories not in the bar, and links the owner took out.
import {SiteApiError,siteRequestHeaders} from '../studio/sitePages';

export type Labels={ar?:string;en?:string};
export type MenuLink={href:string;labels:Labels};
export type MenuPage={id:string;slug:string;titles:Labels;status:string;is_home:boolean};
/** «المحل»: the name each language's visitors read in the header, the logo, and whether the name
    shows next to the logo (without a logo the name is the header's, always). */
/** `storefront`: «شكل المتجر الجديد» (ADR-020) is on in the chrome visitors get after «انشر».
    `google`: «يظهر في جوجل» is on likewise (search engines may index the site; off by default). */
export type ShopView={name:Labels;logo:string|null;show_name:boolean;storefront?:boolean;google?:boolean};
export type MenuView={
 live:boolean;built:boolean;draft:boolean;conflict:boolean;token:string;languages:('ar'|'en')[];
 shop?:ShopView;
 header:{links:MenuLink[];bar_links:MenuLink[]};
 /** `follows` («زي القائمة»): the page bottom shows the menu's links first, and `links` are its own after them. */
 footer:{lines:Labels[];links:MenuLink[];groups:{title:Labels;links:MenuLink[]}[];follows?:boolean};
 parked:{header:MenuLink[];bar:MenuLink[];footer:MenuLink[]};
 pages:MenuPage[];categories:{id:string;name:string}[];whatsapp:string|null;
 limits:{header:number;bar:number;footer:number;groups:number;group_links:number;lines:number};
 outcome?:'draft'|'saved'|'unchanged';
};

export type RowKind='home'|'page'|'category'|'whatsapp'|'link';
export type Row={key:string;href:string;labels:Labels;on:boolean;kind:RowKind;derived?:boolean};
export type Group={key:string;title:Labels;rows:Row[]};
export type MenuModel={top:Row[];bar:Row[];bottom:Row[];lines:Labels[];groups:Group[];follows:boolean};
export type ListName='top'|'bar'|'bottom';

// Pages that only make sense with something after their address (a product, a category) or
// in the middle of an order never offer themselves as a menu row.
const NOT_LINKED=new Set(['product','category','checkout']);
const ARABIC=/[\u0600-\u06FF]/;
let seq=0;
const key=()=>'r'+(++seq);

export function rowKind(href:string):RowKind{
 const path=href.split(/[?#]/)[0];
 if(path==='/'||path==='')return 'home';
 if(path.startsWith('/category/c/'))return 'category';
 if(href.startsWith('https://wa.me/'))return 'whatsapp';
 if(href.startsWith('/'))return 'page';
 return 'link';
}

// The kit links the home page as `/`, also before it is marked as the home (it is marked on the
// first «انشر»).
export function pagePath(p:MenuPage):string{return p.is_home||p.slug==='home'?'/':'/'+p.slug}
function same(a:string,b:string){return a.replace(/\/+$/,'')===b.replace(/\/+$/,'')||(a==='/'&&b==='/')}
type More=MenuLink&{also?:string};
export function nameLabels(name:string):Labels{return ARABIC.test(name)?{ar:name}:{en:name}}
function pageLabels(p:MenuPage):Labels{
 const out:Labels={};
 if(p.titles.ar)out.ar=p.titles.ar.slice(0,40);
 if(p.titles.en)out.en=p.titles.en.slice(0,40);
 return out;
}

function rows(on:MenuLink[],parked:MenuLink[],more:More[]):Row[]{
 const out:Row[]=on.map(l=>({key:key(),href:l.href,labels:{...l.labels},on:true,kind:rowKind(l.href)}));
 for(const l of parked){
  if(out.some(r=>same(r.href,l.href)))continue;
  out.push({key:key(),href:l.href,labels:{...l.labels},on:false,kind:rowKind(l.href)});
 }
 for(const l of more){
  // The home page is `/`, and also its own address (/home) when a menu links it that way.
  if(out.some(r=>same(r.href,l.href)||(l.also!==undefined&&same(r.href,l.also))))continue;
  out.push({key:key(),href:l.href,labels:{...l.labels},on:false,kind:rowKind(l.href),derived:true});
 }
 return out;
}

export function fromView(v:MenuView):MenuModel{
 const pages:More[]=v.pages.filter(p=>p.status!=='archived'&&!NOT_LINKED.has(p.slug)).map(p=>({href:pagePath(p),labels:pageLabels(p),...(pagePath(p)==='/'?{also:'/'+p.slug}:{})}));
 const cats=v.categories.map(c=>({href:'/category/c/'+c.id,labels:nameLabels(c.name)}));
 return {
  top:rows(v.header.links,v.parked.header,pages),
  bar:rows(v.header.bar_links,v.parked.bar,cats),
  bottom:rows(v.footer.links,v.parked.footer,pages),
  lines:v.footer.lines.map(l=>({...l})),
  groups:v.footer.groups.map(g=>({key:key(),title:{...g.title},rows:g.links.map(l=>({key:key(),href:l.href,labels:{...l.labels},on:true,kind:rowKind(l.href)}))})),
  follows:!!v.footer.follows,
 };
}

const link=(r:Row):MenuLink=>({href:r.href,labels:clean(r.labels)});
function clean(l:Labels):Labels{
 const out:Labels={};
 if(l.ar&&l.ar.trim())out.ar=l.ar.trim();
 if(l.en&&l.en.trim())out.en=l.en.trim();
 return out;
}

export type MenuBody={token:string;header:{links:MenuLink[];bar_links:MenuLink[]};footer:{lines:Labels[];links:MenuLink[];groups:{title:Labels;links:MenuLink[]}[];follows:boolean};parked:{header:MenuLink[];bar:MenuLink[];footer:MenuLink[]}};

/** The page bottom's links as visitors get them: with «زي القائمة», the menu's then its own. */
export function footerLinks(m:MenuModel):Row[]{
 const own=m.bottom.filter(r=>r.on);
 if(!m.follows)return own;
 const top=m.top.filter(r=>r.on);
 return [...top,...own.filter(r=>!top.some(x=>same(x.href,r.href)))];
}

/** «زي القائمة» off: the page bottom keeps every link it showed, as its own list from now on. */
export function stopFollowing(m:MenuModel):MenuModel{
 if(!m.follows)return m;
 const shown=footerLinks(m).map(r=>({...r,key:key()}));
 return {...m,follows:false,bottom:[...shown,...m.bottom.filter(r=>!r.on&&!shown.some(x=>same(x.href,r.href)))]};
}

/** The page bottom's own rows while it follows the menu: the menu's links are not listed twice. */
export function ownRows(m:MenuModel):Row[]{
 if(!m.follows)return m.bottom;
 const top=m.top.filter(r=>r.on);
 return m.bottom.filter(r=>!top.some(x=>same(x.href,r.href)));
}

/** The addresses the screen rebuilds as hidden rows by itself: the site's pages and categories. */
export function derivable(v:MenuView):Set<string>{
 return new Set([...v.pages.map(pagePath),...v.categories.map(c=>'/category/c/'+c.id)]);
}

export function toBody(m:MenuModel,token:string,known:Set<string>=new Set()):MenuBody{
 // A hidden row the screen cannot rebuild from the pages or categories is kept in the record.
 const parkable=(r:Row)=>!r.on&&!r.derived&&!known.has(r.href);
 return {
  token,
  header:{links:m.top.filter(r=>r.on).map(link),bar_links:m.bar.filter(r=>r.on).map(link)},
  footer:{lines:m.lines.map(clean).filter(l=>l.ar||l.en),links:ownRows(m).filter(r=>r.on).map(link),
          groups:m.groups.map(g=>({title:clean(g.title),links:g.rows.map(link)})),follows:m.follows},
  parked:{header:m.top.filter(parkable).map(link),bar:m.bar.filter(parkable).map(link),footer:m.bottom.filter(parkable).map(link)},
 };
}

/** What stops a save: a row that shows with no name in any language, a list past its limit. */
export function problems(m:MenuModel,limits:MenuView['limits']):string[]{
 const out:string[]=[];
 const unnamed=(r:Row)=>r.on&&!(r.labels.ar?.trim()||r.labels.en?.trim());
 if([...m.top,...m.bar,...m.bottom,...m.groups.flatMap(g=>g.rows)].some(unnamed))out.push('unnamed');
 if(m.groups.some(g=>!(g.title.ar?.trim()||g.title.en?.trim())))out.push('untitled');
 if(m.top.filter(r=>r.on).length>limits.header)out.push('top_full');
 if(m.bar.filter(r=>r.on).length>limits.bar)out.push('bar_full');
 if(footerLinks(m).length>limits.footer)out.push('bottom_full');
 return out;
}

/** Move a row; the shown rows stay above the hidden ones, so a move never hides or shows one. */
export function move(list:Row[],from:number,to:number):Row[]{
 if(from===to||from<0||to<0||from>=list.length||to>=list.length)return list;
 const next=[...list];
 const [row]=next.splice(from,1);
 next.splice(to,0,row);
 return next;
}

/** Ticking a row moves it to the end of the shown ones; unticking moves it to the top of the hidden. */
export function toggle(list:Row[],index:number,on:boolean):Row[]{
 const row={...list[index],on};
 const rest=list.filter((_,i)=>i!==index);
 return [...rest.filter(r=>r.on),row,...rest.filter(r=>!r.on)];
}

export function canonical(m:MenuModel,known?:Set<string>):string{return JSON.stringify(toBody(m,'',known))}

type FetchLike=(input:string,init?:RequestInit)=>Promise<Response>;

export function createMenuClient(options:{baseUrl:string;fetchImpl?:FetchLike}){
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
  get:()=>call<MenuView>('GET','/site/simple/menu'),
  put:(body:MenuBody)=>call<MenuView>('PUT','/site/simple/menu',body),
  shop:(body:ShopBody)=>call<MenuView>('PUT','/site/simple/shop',body),
  discard:()=>call<MenuView>('POST','/site/simple/menu/discard'),
  translations:()=>call<TranslationsView>('GET','/site/simple/translations'),
  translate:(token:string,changes:{id:string;value:string}[])=>call<TranslationsView&{saved:number}>('PUT','/site/simple/translations',{token,changes}),
 };
}
export type MenuClient=ReturnType<typeof createMenuClient>;
export type ShopBody={token:string;name:Labels;logo:string|null;show_name:boolean;storefront?:boolean;google?:boolean};

/** The header's brand as render.py draws it: the language's name, the logo, and the name next to
    the logo only when asked (without a logo the name always shows). */
export function brandFor(shop:ShopView|undefined,lang:'ar'|'en'):{name:string;logo:string|null;showName:boolean}{
 const name=(shop?.name[lang]||shop?.name.ar||shop?.name.en||'').trim();
 const logo=shop?.logo||null;
 return {name,logo,showName:!!name&&(!logo||!!shop?.show_name)};
}

export type TranslationItem={id:string;kind:'node'|'title'|'chrome';page_id:string|null;page:{slug:string;titles:Labels}|null;
 type:string;key:string;from:'ar'|'en';to:'ar'|'en';source:string;html:boolean;path?:string;node_id?:string};
export type TranslationsView={languages:('ar'|'en')[];items:TranslationItem[];token:string;live:boolean};
