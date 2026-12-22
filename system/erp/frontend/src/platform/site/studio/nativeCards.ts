import type {PageNode} from './pagetree';
import {t} from './uiStrings';
export const cardSchema='mizan.page-card.experimental.v0';
export type CardPlan={module:'inventory';source:'website_cards';limit:number;products?:string[];targets:{name:string;price:string;image:string}};
/** Listing mode: the same card connection, paging the whole consented catalogue. The page
    size is an allowlist the platform enforces too (manifest.PAGE_CARD_LIST_PER_PAGE), and
    `empty` is the author's own sentence for a catalogue with nothing to show. */
export type CardListPlan={module:'inventory';source:'website_cards';mode:'list';per_page:number;empty?:string;targets:{name:string;price:string;image:string}};
export type CardRoutePlan={module:'inventory';source:'website_cards';mode:'route';targets:{name:string;price:string;image:string}};
export type CardConnection=CardPlan|CardListPlan|CardRoutePlan;
export type NativeCard={schema:typeof cardSchema;content:Partial<Record<'en'|'ar',CardConnection>>};
export const listPerPage=(v:unknown):v is number=>v===6||v===12||v===24;
export const isListPlan=(p:unknown):p is CardListPlan=>!!p&&typeof p==='object'&&(p as {mode?:unknown}).mode==='list';
/** The card reads the product the visitor's address names (/product/<slug>), not a list. */
export const isRoutePlan=(p:unknown):p is CardRoutePlan=>!!p&&typeof p==='object'&&(p as {mode?:unknown}).mode==='route';
/** How many cards one render of this connection may lay out. */
export const planBound=(p:CardConnection):number=>isListPlan(p)?p.per_page:isRoutePlan(p)?1:(p as CardPlan).limit;
/** The sentence a listing shows when the catalogue has nothing to offer. Mirrors
    card_projection.empty_listing, so the studio and the storefront agree on the copy. */
export function emptyListingText(plan:CardListPlan,lang:'en'|'ar'):string{
 return typeof plan.empty==='string'&&plan.empty.trim()?plan.empty:(lang==='ar'?'مفيش منتجات معروضة دلوقتي.':'No products are listed right now.');
}
/** Whether any card column on the page lists the catalogue rather than a fixed selection.
    The publish approval names the catalogue when this is true. */
export function hasListing(tree:PageNode):boolean{
 const visit=(n:PageNode):boolean=>(!!n.card&&Object.values(n.card.content).some(p=>isListPlan(p)))||(n.children??[]).some(visit);
 return visit(tree);
}
const id=(v:unknown)=>typeof v==='string'&&/^n_[a-z0-9]{4,16}$/.test(v);
/** Exactly the three card connections the platform accepts: a fixed section, a listing
    of the catalogue, or the product the page link names. Anything else is refused here
    before it is saved. */
function cardTargets(t:unknown):boolean{
 return !!t&&typeof t==='object'&&!Array.isArray(t)&&Object.keys(t as object).sort().join()==='image,name,price'&&Object.values(t as Record<string,unknown>).every(id)&&new Set(Object.values(t as Record<string,unknown>)).size===3;
}
function planProblem(p:unknown):boolean{
 if(!p||typeof p!=='object'||Array.isArray(p))return true;
 const plan=p as Record<string,unknown>;
 if(isListPlan(p))return !['mode,module,per_page,source,targets','empty,mode,module,per_page,source,targets'].includes(Object.keys(plan).sort().join())||plan.module!=='inventory'||plan.source!=='website_cards'||!listPerPage(plan.per_page)||('empty' in plan&&(typeof plan.empty!=='string'||!plan.empty.trim()||plan.empty.length>200))||!cardTargets(plan.targets);
 // The product page's card: exactly the keys card_projection.checked_card_template and
 // manifest.page_card_problems accept for mode 'route', no bound and no product list.
 if(isRoutePlan(p))return Object.keys(plan).sort().join()!=='mode,module,source,targets'||plan.module!=='inventory'||plan.source!=='website_cards'||!cardTargets(plan.targets);
 const q=p as CardPlan;
 return !['limit,module,source,targets','limit,module,products,source,targets'].includes(Object.keys(plan).sort().join())||q.module!=='inventory'||q.source!=='website_cards'||!Number.isInteger(q.limit)||q.limit<1||q.limit>6||('products' in q&&(!Array.isArray(q.products)||q.products.length>6||q.products.some(x=>typeof x!=='string'||!/^([a-f0-9]{8}-)([a-f0-9]{4}-){3}[a-f0-9]{12}$/.test(x))||new Set(q.products).size!==q.products.length))||!cardTargets(plan.targets);
}
export function cardProblem(value:unknown,type:string):boolean{
 if(!value||typeof value!=='object'||Array.isArray(value))return true;const v=value as NativeCard;
 if(type!=='column'||Object.keys(v).sort().join()!=='content,schema'||v.schema!==cardSchema||!v.content||Array.isArray(v.content)||!Object.keys(v.content).length||Object.keys(v.content).length>2)return true;
 return Object.entries(v.content).some(([lang,p])=>!['en','ar'].includes(lang)||planProblem(p));
}
/** The grid a row of product cards resolves to. Mirrors manifest.page_card_grid_columns: a
    template row's one-column shape is not a layout choice, so anything other than
    an explicit 2..6 is the three-across product grid, never one card per row. */
export function cardGridColumns(designed:unknown,itemCount:number):number{
 if(typeof designed==='number'&&Number.isInteger(designed)&&designed>=2&&designed<=6)return designed;
 return itemCount>1?Math.min(3,itemCount):1;
}
const nodes=(n:PageNode):PageNode[]=>[n,...(n.children??[]).flatMap(nodes)];
/** The types the storefront's card projection appends after an author's own children on
    every rendered product card: an add-to-cart entry and a save-for-later entry, in this
    order (card_projection.py). The studio never authors them, so the resolved-tree check
    below accepts exactly the ones the template does not already carry, and only when each
    one is the shape the storefront writes. Keep this list in step with
    system/core/backend/app/platform/site/storefront/card_projection.py; the platform test
    test_projection_types_are_known_to_the_studio fails when the projection grows a type
    the studio's node map does not know. */
export const projectionNodeTypes = ['add_to_cart','wishlist_toggle'] as const;
/** A projection-appended per-card control: a generated id, no authoring settings, no
    children, and exactly the one label/product pair the storefront renders. */
function projectionEntry(n:PageNode,type:string,lang:'en'|'ar'):boolean{
 if(!n||n.type!==type||!/^n_[a-f0-9]{16}$/.test(n.id))return false;
 if(n.children)return false;
 if(!n.settings||typeof n.settings!=='object'||Array.isArray(n.settings)||Object.keys(n.settings).length)return false;
 const c=n.content?.[lang];if(!c||typeof c!=='object'||Array.isArray(c))return false;
 if(Object.keys(c).sort().join()!=='label,product')return false;
 const label=(c as Record<string,unknown>).label,product=(c as Record<string,unknown>).product;
 return typeof label==='string'&&label.length>=1&&label.length<=80&&typeof product==='string'&&product.length>=1&&product.length<=80;
}
export function assertCardScope(tree:PageNode){
 const all=nodes(tree),cards=all.filter(n=>n.card);if(!cards.length)return;
 if(cards.length>4||all.some(n=>n.repeat))throw Error('Use up to four product-card sections, without heading repeats.');
 const totals={en:all.length,ar:all.length},counts={en:0,ar:0};
 for(const t of cards){
  const row=all.find(n=>n.children?.includes(t));if(row?.type!=='columns'||row.children?.length!==1)throw Error('Product card needs its own one-column row.');
  if(nodes(t).some(n=>n.bindings||n.repeat||(n!==t&&n.card)))throw Error('Product-card item scope cannot contain other data bindings.');
  for(const [language,plan] of Object.entries(t.card!.content)){
   if(!plan||cardProblem(t.card,t.type))throw Error('Invalid card plan.');
   for(const [field,type] of [['name','heading'],['price','text'],['image','image']] as const)if(!t.children?.some(n=>n.id===plan.targets[field]&&n.type===type))throw Error('Map direct heading, text and image children.');
   const lang=language as 'en'|'ar';totals[lang]+=(planBound(plan)-1)*nodes(t).length;counts[lang]+=isListPlan(plan)?0:planBound(plan);
  }
 }
 // Two different limits with two different fixes. One says this page is full and something
 // has to come off it; the other says this section alone is too big. Naming the wrong one
 // sends the owner to a control that cannot help, so each gets its own sentence.
 if(Math.max(...Object.values(totals))>500)throw Error(t('الصفحة وصلت حد ٥٠٠ عنصر. القائمة بتتوسّع ١٢ كارت في الصفحة، فشيل كروت أو أقسام قبل ما تحوّل الكارت لقائمة.'));
 if(Math.max(...Object.values(counts))>12)throw Error(t('القسم ده هياخد أكتر من ١٢ كارت منتج. قلّل العدد أو قسّمه قبل الحفظ.'));
}
/** A product-card column has to be the only child of its row: the card expands into
    repeated columns there, so a row shared with other columns can never host it. The
    panel asks this before it offers the commit, instead of letting a filled-in form be
    refused after the fact. */
export function cardRowIsSolo(tree:PageNode,columnId:string):boolean{
 const row=nodes(tree).find(n=>n.children?.some(c=>c.id===columnId));
 return row?.type==='columns'&&row.children?.length===1;
}
export function changeCard(tree:PageNode,nodeId:string,language:'en'|'ar',plan:CardConnection|null):PageNode{
 const next=structuredClone(tree),n=nodes(next).find(n=>n.id===nodeId);if(!n||n.type!=='column')throw Error('Select a native product column.');
 const content={...n.card?.content};if(plan)content[language]=structuredClone(plan);else delete content[language];if(Object.keys(content).length)n.card={schema:cardSchema,content};else delete n.card;
 if(plan&&isRoutePlan(plan))routeNameIsPageHeading(n,plan);
 assertCardScope(next);return next;
}
/** On the product page the product's name is what the page is about, so it is the page's
    main heading (h1) rather than a card title (h3). Set once, when the card takes the
    product from the page link, so the canvas shows exactly what visitors get and the
    owner can still change the level afterwards. A heading with no size of its own takes
    the medium size, so a long product name does not jump to the hero size h1 has. */
function routeNameIsPageHeading(column:PageNode,plan:CardRoutePlan){
 const heading=column.children?.find(c=>c.id===plan.targets.name&&c.type==='heading');
 if(!heading)return;
 const desktop=heading.settings.desktop??{};
 heading.settings={...heading.settings,desktop:{...desktop,level:1,...(desktop.size===undefined?{size:'m'}:{})}};
}
const same=(a:unknown,b:unknown)=>JSON.stringify(a)===JSON.stringify(b);
export function validCardMedia(src:unknown):src is string{
 if(typeof src!=='string'||/[\x00-\x20\x7f\\%?#]/.test(src)||src.includes('..'))return false;
 const path=/^\/uploads\/t\/[a-f0-9-]{36}\/product_image\/[A-Za-z0-9._/-]+\.(png|jpe?g|gif|webp)$/i;
 if(path.test(src))return true;
 try{const u=new URL(src);return u.protocol==='https:'&&!u.username&&!u.password&&!u.port&&u.hostname.endsWith('.public.blob.vercel-storage.com')&&/^\/t\/[a-f0-9-]{36}\/product_image\/[A-Za-z0-9._/-]+\.(png|jpe?g|gif|webp)$/i.test(u.pathname)}catch{return false}
}
/** A card's price as storefront_values.money_display writes it: English keeps the exact amount
    and ISO code ("37495.00 EGP"); Arabic groups thousands, drops a whole pound's ".00" and
    names the currency in Arabic ("37,495 ج.م"). */
const cardPrice:Record<'en'|'ar',RegExp>={
 en:/^<p>(0|[1-9]\d{0,9})\.\d{2} (EGP|USD|EUR|GBP|SAR|AED)<\/p>$/,
 ar:/^<p>(0|[1-9]\d{0,2}(,\d{3}){0,3})(\.\d{2})? (ج\.م|دولار|يورو|جنيه إسترليني|ر\.س|د\.إ)<\/p>$/,
};
/** Exact native render-copy verification, with bounded mapped fields only. */
/** The product address the storefront writes on a card's name and picture when the workspace
    publishes a product page: one bounded segment, never an off-site or query-shaped link. */
const productHref=/^\/product\/[0-9a-z\u0621-\u064a]+(?:-[0-9a-z\u0621-\u064a]+)*$/;
function linkedContent(block:Record<string,unknown>|undefined,rest:Record<string,unknown>):Record<string,unknown>{
 const href=block?.href;
 if(href===undefined)return rest;
 if(typeof href!=='string'||href.length>2000||!productHref.test(href))throw Error('Invalid product link.');
 return {...rest,href};
}
export function validResolvedCards(source:PageNode,resolved:PageNode,lang:'en'|'ar',scalars:(a:PageNode,b:PageNode,l:'en'|'ar')=>boolean):boolean{
 try{
  assertCardScope(source);const next=structuredClone(source),all=nodes(next),templates=all.filter(n=>n.card);if(!templates.length)return scalars(source,resolved,lang);
  // The scalar pass compares the author's tree against the resolved one node for node, so
  // the projection's own per-card controls are checked here and then left out of it.
  const authoredResolved=structuredClone(resolved);
  for(const t of templates){
  const plan=t.card!.content[lang];if(!plan)return false;
  const parent=all.find(n=>n.children?.some(c=>c.id===t.id))!,out=nodes(resolved).find(n=>n.id===parent.id);
  if(!out){const root=all.find(n=>n.children?.some(c=>c.id===parent.id));if(!root)return false;root.children=root.children!.filter(n=>n.id!==parent.id);continue}
  const cards=out.children??[];
  const authoredCards:PageNode[]=[];
  // A listing whose catalogue is empty keeps the row and puts the author's sentence where
  // the cards would be (card_projection.empty_listing). Accept exactly that shape: one
  // column, one heading, the expected copy, nothing appended.
  const emptyState=isListPlan(plan)&&cards.length===1&&(()=>{
   const only=cards[0],kids=only.children??[];
   return only.id===t.id&&kids.length===1&&kids[0].type==='heading'&&kids[0].content[lang]?.text===emptyListingText(plan,lang);
  })();
  if(emptyState){
   // The rendered column is the template without its plan, exactly as a rendered card is;
   // the layout step below then agrees with the server, which also settles the row on one track.
   authoredCards.push(structuredClone(cards[0]));
  }else{
  if(cards.length<1||cards.length>planBound(plan))return false
  for(const generated of cards){
   const clone=structuredClone(t);delete clone.card;
   const templateNodes=nodes(clone),generatedNodes=nodes(generated);let index=0;
   const visit=(n:PageNode):boolean=>{
    const g=generatedNodes[index++];if(!g||!/^n_[a-f0-9]{16}$/.test(g.id)||g.type!==n.type)return false;
    const old=n.id;n.id=g.id;n.content[lang]={...n.content[lang]};
    if(old===plan.targets.name){const value=g.content[lang]?.text;if(typeof value!=='string'||!value.trim()||value.length>200)return false;n.content[lang]=linkedContent(g.content[lang],{...n.content[lang],text:value})}
    if(old===plan.targets.price){const value=g.content[lang]?.html;if(typeof value!=='string'||!cardPrice[lang].test(value))return false;n.content[lang]={...n.content[lang],html:value}}
    if(old===plan.targets.image){const value=g.content[lang];if(!value||!validCardMedia(value.src)||typeof value.alt!=='string'||value.alt.length>200)return false;n.content[lang]=linkedContent(value,{...n.content[lang],src:value.src,alt:value.alt})}
    if(n.children){const kept:PageNode[]=[];for(const child of n.children){const optional=child.id===plan.targets.price||child.id===plan.targets.image;if(optional&&generatedNodes[index]?.type!==child.type)continue;if(!visit(child))return false;kept.push(child)}n.children=kept;}
    return true;
   };
   if(!templateNodes.length||!visit(clone))return false
   // The storefront appends its own controls after the authored children, so the exact
   // match is made against the card without them, and each appended entry is checked
   // against the shape the projection writes rather than accepted as arbitrary extras.
   const appended=generatedNodes.slice(index);
   const expected=projectionNodeTypes.filter(kind=>!templateNodes.some(n=>n.type===kind));
   if(appended.length!==expected.length||!appended.every((n,i)=>projectionEntry(n,expected[i],lang)))return false
   const kids=generated.children??[],authored=kids.slice(0,kids.length-appended.length);
   if(!same(clone,{...generated,children:authored}))return false
   authoredCards.push({...generated,children:authored});
  }
  }
  const projected=nodes(authoredResolved).find(n=>n.id===out.id);if(!projected)return false;projected.children=structuredClone(authoredCards);
  parent.children=structuredClone(authoredCards);const designed=parent.settings?.desktop?.columns;const explicit=typeof designed==='number'&&Number.isInteger(designed)&&designed>=2&&designed<=6;const count=explicit?Math.min(cards.length,designed):cardGridColumns(designed,cards.length);parent.settings={...parent.settings,desktop:{...parent.settings.desktop,columns:count}};
  }
  return scalars(next,authoredResolved,lang);
 }catch{return false}
}
