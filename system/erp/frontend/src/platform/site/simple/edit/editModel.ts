// The on-page editor's model (ADR-017 D5, Phase 4): what a tap on the drawn page means, and the
// edits it makes to the page's own tree. Pure, so every rule is tested without a browser. The
// tree is the saved draft's; every write still goes through PUT /site/pages/{id}/draft, which
// runs the same validators as the advanced Studio (check_bound_tree).
import {readAmount} from '@/lib/format';
import type {PageNode} from '../../studio/pagetree';
import {nativeContentFields} from '../../studio/nativeTree';

export type Lang='ar'|'en';
export type TextField='text'|'html'|'label'|'title';

/** What the owner tapped. */
export type Target=
 | {kind:'text';id:string;field:TextField;type:string}
 | {kind:'icon';id:string;index:number}
 | {kind:'image';id:string}
 | {kind:'background';id:string}
 | {kind:'product';productId:string}
 | {kind:'data'}
 | {kind:'none'};

const TEXT_FIELDS:Record<string,TextField>={heading:'text',text:'html',button:'label'};
// Interactive blocks: their own words (labels, empty states) are fixed, their title is the owner's.
const TITLE_BLOCKS=new Set(['form','cart','checkout','maintenance_track','account','account_orders','account_addresses','account_wishlist','services_catalog','service_request']);
/** «اطلب أي حاجة»: the form in its one-line layout, not a page's contact form (contact_phone.py has the same rule). */
const requestForm=(n:PageNode)=>n.type==='form'&&(n.settings?.desktop as Record<string,unknown>|undefined)?.layout==='inline';
// A section holding one of these is a working part of its page (the cart, the checkout, the form
// that sends messages): it can move, but deleting it would break the page, so it stays.
const WORKING_BLOCKS=new Set(['cart','checkout','form','service_request','maintenance_track','account','account_orders','account_addresses','account_wishlist']);

export function walk(tree:PageNode|null|undefined):PageNode[]{
 if(!tree)return [];
 return [tree,...(tree.children??[]).flatMap(walk)];
}

export function findNode(tree:PageNode,id:string):PageNode|null{
 return walk(tree).find(n=>n.id===id)??null;
}

/** The page's sections, as the owner sees them: the rows directly under the page. */
export function sections(tree:PageNode|null|undefined):PageNode[]{
 return tree?.children??[];
}

export function fieldMax(type:string,field:string):number{
 return nativeContentFields(type)[field]??0;
}

/** The section a tap landed in: the first id (innermost first) that is one of the page's rows,
    or an id inside one. */
export function sectionIndexOf(tree:PageNode,chain:string[]):number|null{
 const rows=sections(tree);
 for(const id of chain){
  const i=rows.findIndex(r=>r.id===id);
  if(i>=0)return i;
 }
 for(const id of chain){
  const i=rows.findIndex(r=>walk(r).some(n=>n.id===id));
  if(i>=0)return i;
 }
 return null;
}

function hasBackground(n:PageNode):boolean{
 return Object.values(n.settings??{}).some(s=>typeof (s as Record<string,unknown>)?.background_image==='string'&&!!(s as Record<string,unknown>).background_image);
}

/**
 * What a tap means. `chain` is the drawn node ids from the tapped element outwards; `products`
 * maps each drawn product card to its product (the server's preview answer); `item` is the row of
 * an icon list the tap landed on.
 */
export function resolveTap(tree:PageNode,chain:string[],products:Record<string,string>,item:number|null=null):Target{
 for(const id of chain)if(products[id])return {kind:'product',productId:products[id]};
 for(const id of chain){
  const n=findNode(tree,id);
  if(!n)continue;
  if(n.bindings)return {kind:'data'};
  const field=TEXT_FIELDS[n.type];
  if(field)return {kind:'text',id,field,type:n.type};
  if(n.type==='icon_list')return {kind:'icon',id,index:Math.max(0,item??0)};
  if(n.type==='image')return {kind:'image',id};
  // the request form's title is the heading above it: a tap on the form picks the section
  if(requestForm(n)&&!Object.values(n.content??{}).some(c=>c?.title))continue;
  if(TITLE_BLOCKS.has(n.type))return {kind:'text',id,field:'title',type:n.type};
  if((n.type==='column'||n.type==='section')&&hasBackground(n))return {kind:'background',id};
  if(n.card||n.repeat)return {kind:'data'};
 }
 return {kind:'none'};
}

// ---- text ----

const ENTITIES:Record<string,string>={amp:'&',lt:'<',gt:'>',quot:'"',apos:"'",nbsp:'\u00a0','#39':"'",'#x27':"'"};
function decode(s:string):string{
 return s.replace(/&(#x[0-9a-f]+|#\d+|[a-z]+);/gi,(m,e:string)=>{
  const k=e.toLowerCase();
  if(k in ENTITIES)return ENTITIES[k];
  if(k.startsWith('#x'))return String.fromCodePoint(parseInt(k.slice(2),16));
  if(k.startsWith('#'))return String.fromCodePoint(parseInt(k.slice(1),10));
  return m;
 });
}
export function escapeHtml(s:string):string{
 return s.replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]!));
}

/** Text written as plain paragraphs (what the kit and the Studio's text block write). Anything
    else (links, bold, lists) is formatting the plain sheet would lose. */
export function isPlainHtml(html:string):boolean{
 return !/<(?!\/?p>|br\s*\/?>)/i.test(html);
}
export function plainFromHtml(html:string):string{
 const lines=html.replace(/<br\s*\/?>/gi,'\n').split(/<\/p>/i).map(p=>p.replace(/<p>/gi,'')).filter((p,i,a)=>p.trim()||i<a.length-1);
 return decode(lines.join('\n')).replace(/\n+$/,'');
}
export function htmlFromPlain(text:string):string{
 return text.split('\n').filter(l=>l.trim()).map(l=>'<p>'+escapeHtml(l)+'</p>').join('');
}

function contentOf(n:PageNode,lang:Lang):Record<string,unknown>{
 const c=n.content?.[lang];
 return c&&typeof c==='object'?c:{};
}

/** The words of a text target in one language, as the owner types them. */
export function readText(n:PageNode,field:TextField,lang:Lang):string{
 const v=contentOf(n,lang)[field];
 if(typeof v!=='string')return '';
 return field==='html'?plainFromHtml(v):v;
}
export function textIsPlain(n:PageNode,field:TextField):boolean{
 if(field!=='html')return true;
 return (['ar','en'] as Lang[]).every(l=>{const v=contentOf(n,l).html;return typeof v!=='string'||isPlainHtml(v)});
}
/** The stored value for what the owner typed (paragraphs for a text block). */
export function storedText(field:TextField,typed:string):string{
 return field==='html'?htmlFromPlain(typed):typed;
}
/** Over the field's limit, in stored characters (a text block counts its paragraph tags). */
export function tooLong(type:string,field:TextField,typed:string):boolean{
 const max=fieldMax(type,field);
 return max>0&&storedText(field,typed).length>max;
}

function clone(tree:PageNode):PageNode{return structuredClone(tree)}

function withNode(tree:PageNode,id:string,edit:(n:PageNode)=>void):PageNode{
 const next=clone(tree);
 const n=findNode(next,id);
 if(!n)throw Error('node not found');
 edit(n);
 return next;
}

export function setText(tree:PageNode,id:string,field:TextField,lang:Lang,typed:string):PageNode{
 return withNode(tree,id,n=>{
  n.content={...n.content,[lang]:{...contentOf(n,lang),[field]:storedText(field,typed)}};
 });
}

export type IconItem={icon:string;text:string};
export function iconItems(n:PageNode,lang:Lang):IconItem[]{
 const v=contentOf(n,lang).items;
 return Array.isArray(v)?v.filter((x):x is IconItem=>!!x&&typeof x==='object'&&typeof (x as IconItem).icon==='string'):[];
}
/** One row of an icon list. A language without its own list gets the row's icons, so the rows
    line up; its other rows stay empty until the owner writes them (the English page then shows
    the Arabic). */
export function setIconText(tree:PageNode,id:string,index:number,lang:Lang,typed:string):PageNode{
 return withNode(tree,id,n=>{
  let items=iconItems(n,lang).map(x=>({icon:x.icon,text:x.text}));
  if(!items.length){
   const other=iconItems(n,lang==='ar'?'en':'ar');
   items=other.map(x=>({icon:x.icon,text:''}));
  }
  if(!items[index])return;
  items[index]={...items[index],text:typed.slice(0,120)};
  n.content={...n.content,[lang]:{...contentOf(n,lang),items}};
 });
}

// ---- pictures ----

export function imageSrc(n:PageNode,lang:Lang):string{
 const own=contentOf(n,lang).src,other=contentOf(n,lang==='ar'?'en':'ar').src;
 return typeof own==='string'&&own?own:typeof other==='string'?other:'';
}
export function imageAlt(n:PageNode,lang:Lang):string{
 const v=contentOf(n,lang).alt;
 return typeof v==='string'?v:'';
}
/** A new picture is the same in every language the page speaks; its description is per language. */
export function setImage(tree:PageNode,id:string,src:string,langs:Lang[]):PageNode{
 return withNode(tree,id,n=>{
  const content={...n.content};
  for(const l of new Set([...langs,...Object.keys(content) as Lang[]]))content[l]={...contentOf(n,l),src};
  n.content=content;
 });
}
export function setAlt(tree:PageNode,id:string,lang:Lang,alt:string):PageNode{
 return withNode(tree,id,n=>{n.content={...n.content,[lang]:{...contentOf(n,lang),alt:alt.slice(0,fieldMax('image','alt')||500)}}});
}

export function backgroundOf(n:PageNode):string{
 for(const d of ['desktop','tablet','mobile']){const v=(n.settings?.[d] as Record<string,unknown>|undefined)?.background_image;if(typeof v==='string'&&v)return v}
 return '';
}
/** A picture behind a band. The first one also darkens it, so the band's words stay readable. */
export function setBackground(tree:PageNode,id:string,src:string|null):PageNode{
 return withNode(tree,id,n=>{
  const settings={...n.settings};
  const desk={...(settings.desktop??{})} as Record<string,string|number|boolean|number[]>;
  for(const d of ['tablet','mobile'])if(settings[d]&&'background_image' in settings[d]){const s={...settings[d]};delete s.background_image;settings[d]=s}
  if(src){
   if(!desk.background_image&&!desk.background_dim)desk.background_dim='strong';
   desk.background_image=src;
  }else{delete desk.background_image;delete desk.background_dim}
  settings.desktop=desk;
  n.settings=settings;
 });
}
/** Whether a band can take a picture behind it: one with a colour of its own (the banner, the
    contact band), on its only column. */
export function backgroundSlot(row:PageNode):string|null{
 if(row.type!=='columns'||(row.children?.length??0)!==1)return null;
 const col=row.children![0];
 if(col.type!=='column'||col.card||col.repeat)return null;
 if(backgroundOf(col))return col.id;
 const bg=(col.settings?.desktop as Record<string,unknown>|undefined)?.background??(row.settings?.desktop as Record<string,unknown>|undefined)?.background;
 return bg==='dark'||bg==='primary'||bg==='dark_raised'?col.id:null;
}

// ---- sections ----

/** A section that is a working part of its page: products drawn from stock on the shop, product
    and category pages, or a cart, checkout or contact form. It moves but is never deleted here. A one-line
    request form («اطلب أي حاجة») is the owner's own section, and can go. */
export function sectionLocked(row:PageNode):boolean{
 return walk(row).some(n=>(WORKING_BLOCKS.has(n.type)&&!requestForm(n))||!!n.repeat||(!!n.card&&Object.values(n.card.content??{}).some(p=>{const m=(p as {mode?:string}|undefined)?.mode;return m==='route'||m==='list'})));
}

export function moveSection(tree:PageNode,from:number,to:number):PageNode{
 const rows=sections(tree);
 if(from===to||from<0||to<0||from>=rows.length||to>=rows.length)return tree;
 const next=clone(tree);
 const [row]=next.children!.splice(from,1);
 next.children!.splice(to,0,row);
 return next;
}

export function removeSection(tree:PageNode,index:number):PageNode{
 const rows=sections(tree);
 if(rows.length<=1||!rows[index]||sectionLocked(rows[index]))return tree;
 const next=clone(tree);
 next.children!.splice(index,1);
 return next;
}

/** A short name for a section's tag: what it holds, else its first heading. */
export function sectionKind(row:PageNode):string{
 const nodes=walk(row);
 const has=(t:string)=>nodes.some(n=>n.type===t);
 if(nodes.some(n=>n.card))return 'products';
 if(nodes.some(n=>n.repeat))return 'category';
 if(nodes.some(requestForm))return 'ask';
 for(const t of ['cart','checkout','services_catalog','service_request','form','maintenance_track'])if(has(t))return t;
 if(nodes.some(n=>n.type==='account'||n.type.startsWith('account_')))return 'account';
 if(has('icon_list'))return 'list';
 if(backgroundSlot(row))return 'banner';
 if(has('image')&&!has('heading'))return 'image';
 return 'text';
}
export function sectionHeading(row:PageNode,lang:Lang):string{
 for(const n of walk(row))if(n.type==='heading'&&!n.bindings){
  const v=readText(n,'text',lang)||readText(n,'text',lang==='ar'?'en':'ar');
  if(v.trim())return v.trim().slice(0,40);
 }
 return '';
}

// ---- sections as the owner sees them ----
// A heading band right above the cards or tiles it names is one section: they move, go and come
// back together («من منتجاتنا» + its cards, «الأقسام» + its tiles, a gallery section's two rows).

export type Group={start:number;end:number};

/** A band that only names what follows it: one column holding headings and short text. */
export function titleBand(row:PageNode):boolean{
 if(row.type!=='columns'||(row.children?.length??0)!==1)return false;
 const col=row.children![0];
 if(col.card||col.repeat||backgroundOf(col))return false;
 const kids=col.children??[];
 return kids.length>0&&kids.length<=2&&kids.some(n=>n.type==='heading')&&kids.every(n=>(n.type==='heading'||n.type==='text')&&!n.bindings);
}
function named(row:PageNode):boolean{
 return walk(row).some(n=>!!n.card)||(row.type==='columns'&&(row.children?.length??0)>=2);
}
export function groups(tree:PageNode|null|undefined):Group[]{
 const rows=sections(tree),out:Group[]=[];
 for(let i=0;i<rows.length;i++){
  if(titleBand(rows[i])&&rows[i+1]&&named(rows[i+1])){out.push({start:i,end:i+1});i++}
  else out.push({start:i,end:i});
 }
 return out;
}
export function groupRows(tree:PageNode,g:number):PageNode[]{
 const span=groups(tree)[g];
 return span?sections(tree).slice(span.start,span.end+1):[];
}
export function groupIndexOf(tree:PageNode,chain:string[]):number|null{
 const row=sectionIndexOf(tree,chain);
 if(row===null)return null;
 const i=groups(tree).findIndex(s=>s.start<=row&&row<=s.end);
 return i<0?null:i;
}
/** The rows of a group, as one node the section helpers can read. */
export function groupNode(rows:PageNode[]):PageNode{
 return rows.length===1?rows[0]:{id:rows[0]?.id??'',type:'columns',settings:{},content:{},children:rows};
}
export function groupLocked(tree:PageNode,g:number):boolean{
 return groupRows(tree,g).some(sectionLocked);
}
export function moveGroup(tree:PageNode,from:number,to:number):PageNode{
 const spans=groups(tree);
 if(from===to||from<0||to<0||from>=spans.length||to>=spans.length)return tree;
 const rows=sections(tree);
 const blocks=spans.map(s=>rows.slice(s.start,s.end+1));
 const [moved]=blocks.splice(from,1);
 blocks.splice(to,0,moved);
 const next=clone(tree);
 next.children=structuredClone(blocks.flat());
 return next;
}
export function removeGroup(tree:PageNode,g:number):PageNode{
 const spans=groups(tree),span=spans[g];
 if(!span||spans.length<=1||groupLocked(tree,g))return tree;
 const next=clone(tree);
 next.children!.splice(span.start,span.end-span.start+1);
 return next;
}
/** Where new rows go after a group (or at the end of the page). */
export function rowAfter(tree:PageNode,g:number|null):number{
 const spans=groups(tree);
 if(g===null||!spans[g])return sections(tree).length;
 return spans[g].end+1;
}
export function insertRows(tree:PageNode,at:number,rows:PageNode[]):PageNode{
 const next=clone(tree);
 next.children=[...(next.children??[]).slice(0,at),...structuredClone(rows),...(next.children??[]).slice(at)];
 return next;
}
/** The group that starts at a row. */
export function groupAt(tree:PageNode,row:number):number|null{
 const i=groups(tree).findIndex(s=>s.start===row);
 return i<0?null:i;
}

// ---- undo and redo ----

export type History={tree:PageNode;past:PageNode[];future:PageNode[];group:string|null};
const KEEP=50;

export function history(tree:PageNode):History{return {tree,past:[],future:[],group:null}}

/** One change. Typing into the same field is one step (`group`), not one step per letter. */
export function change(h:History,tree:PageNode,group:string|null=null):History{
 if(tree===h.tree)return h;
 if(group&&group===h.group)return {...h,tree,future:[]};
 return {tree,past:[...h.past.slice(-(KEEP-1)),h.tree],future:[],group};
}
export function undo(h:History):History{
 const prev=h.past.at(-1);
 return prev?{tree:prev,past:h.past.slice(0,-1),future:[h.tree,...h.future],group:null}:h;
}
export function redo(h:History):History{
 const next=h.future[0];
 return next?{tree:next,past:[...h.past,h.tree],future:h.future.slice(1),group:null}:h;
}

/** A product's price as typed, or null when it can't be read. */
export function parsePrice(typed:string):string|null{
 return readAmount(typed,2)?.toString()??null;
}
