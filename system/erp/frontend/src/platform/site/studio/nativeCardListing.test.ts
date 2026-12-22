import {describe,it,expect} from 'vitest';
import fixtures from './nativeCards.fixture.json';
import {assertNativeTree} from './nativeTree';
import {validResolvedTree} from './nativeBindings';
import {cardProblem,isListPlan,planBound,hasListing,emptyListingText,assertCardScope} from './nativeCards';
import type {CardListPlan,CardConnection} from './nativeCards';
import type {PageNode} from './pagetree';
import {syncUILang} from './uiStrings';
// These assertions read the Studio in English; the Studio's own default follows the owner (Arabic here).
syncUILang('en');
const f=fixtures as unknown as Record<string,PageNode>;

/** The authored card column, switched to listing mode for one language. */
function listingSource(patch:Partial<CardListPlan>={},lang:'en'|'ar'='en'):PageNode{
 const tree=structuredClone(f.source) as PageNode;
 const column=tree.children![0].children![0];
 const targets=column.card!.content.en!.targets;
 (column.card!.content as Record<string,CardConnection>)[lang]={module:'inventory',source:'website_cards',mode:'list',per_page:12,targets,...patch};
 return tree;
}
/** What the storefront renders for an empty catalogue: the row and its column stay, the
    column holds one heading with the author's sentence, and the row settles on one track. */
function emptyResolved(text:string,lang:'en'|'ar'='en'):PageNode{
 const tree=structuredClone(f.source) as PageNode;
 const row=tree.children![0],column=row.children![0];
 delete column.card;
 column.children=[{id:'n_'+'a1b2c3d4e5f6a7b8',type:'heading',settings:{},content:{[lang]:{text}}}];
 row.settings={...row.settings,desktop:{...(row.settings?.desktop??{}),columns:1}};
 return tree;
}

describe('listing mode is a mode of the card connection',()=>{
 it('accepts a listing plan and refuses anything the platform would refuse',()=>{
  const ok=listingSource();
  expect(cardProblem(ok.children![0].children![0].card,'column')).toBe(false);
  for(const patch of [{per_page:7},{per_page:25},{per_page:'12'},{products:[]},{limit:3},{empty:'   '},{empty:'x'.repeat(201)},{mode:'grid'}] as unknown as Array<Partial<CardListPlan>>){
   expect(cardProblem(listingSource(patch).children![0].children![0].card,'column'),JSON.stringify(patch)).toBe(true);
  }
  expect(cardProblem(listingSource({empty:'مفيش منتجات'}).children![0].children![0].card,'column')).toBe(false);
 });
 it('counts a listing by its page size, not by the twelve-card section cap',()=>{
  // 24 a page is legal for a listing and would have been refused as a fixed section.
  expect(()=>assertCardScope(listingSource({per_page:24}))).not.toThrow();
  const section=structuredClone(f.source) as PageNode;
  (section.children![0].children![0].card!.content.en as unknown as {limit:number}).limit=13;
  expect(()=>assertCardScope(section)).toThrow();
 });
 it('bounds one render by the page size and knows the empty state',()=>{
  const plan={module:'inventory',source:'website_cards',mode:'list',per_page:24,targets:{name:'n_a',price:'n_b',image:'n_c'}} as CardListPlan;
  expect(isListPlan(plan)).toBe(true);
  expect(planBound(plan)).toBe(24);
  expect(planBound({module:'inventory',source:'website_cards',limit:3,targets:plan.targets})).toBe(3);
  expect(hasListing(listingSource())).toBe(true);
  expect(hasListing(f.source)).toBe(false);
  expect(emptyListingText(plan,'ar')).toBe('مفيش منتجات معروضة دلوقتي.');
  expect(emptyListingText(plan,'en')).toBe('No products are listed right now.');
  expect(emptyListingText({...plan,empty:'لا يوجد'},'ar')).toBe('لا يوجد');
 });
 it('accepts the empty catalogue the storefront actually renders',()=>{
  const authored=listingSource({empty:'مفيش منتجات'});
  assertNativeTree(authored);
  const resolved=emptyResolved('مفيش منتجات');
  assertNativeTree(resolved);
  expect(validResolvedTree(authored,resolved,'en')).toBe(true);
  // Any other sentence is not the empty state, so the canvas keeps refusing it.
  expect(validResolvedTree(authored,emptyResolved('منتجات تانية'),'en')).toBe(false);
  // A section (fixed selection) never gets this allowance: it keeps the hidden-row rule.
  const section=structuredClone(f.source) as PageNode;
  expect(validResolvedTree(section,emptyResolved('No products are listed right now.'),'en')).toBe(false);
 });
});

describe('the two card limits name themselves',()=>{
 it('a full page says the page is full, not that a section is too big',()=>{
  // The owner's real page is 95 hand-built cards beside the card column. What runs out there
  // is the page budget, and the fix is to take something off the page, not to shrink a section.
  const tree=listingSource();
  // 300 plain nodes stand in for the hand-built content: what matters is the page budget,
  // not what fills it.
  const filler:PageNode[]=[];
  for(let i=0;i<500;i++)filler.push({id:`n_fill${i}`,type:'text',content:{en:{html:'<p>x</p>'}},settings:{},children:[]});
  (tree.children as PageNode[]).push(...filler);
  let message='';
  try{assertCardScope(tree)}catch(e){message=e instanceof Error?e.message:''}
  expect(message).toMatch(/500/);
  expect(message).not.toMatch(/12 product cards/);
 });
});
