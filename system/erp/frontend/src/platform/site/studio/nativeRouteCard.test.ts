import {describe,it,expect} from 'vitest';
import fixture from './nativeRouteCard.fixture.json';
import {assertNativeTree} from './nativeTree';
import {changeCard,cardProblem,assertCardScope,type CardRoutePlan} from './nativeCards';
import {changeItemBinding,dropElementBindingsInside,validResolvedTree,itemRouteBindingSchema,type NativeRouteItemBinding} from './nativeBindings';
import {missingCopyCounts,missingCopyElements} from './contentLang';
import type {PageNode} from './pagetree';

// The fixture's `source` is what this file proves the Studio writes, and its `projected` trees
// are what card_runtime.resolve_cards lays out for it (test_card_route_studio_plan.py checks
// both against the backend), so the two sides cannot drift apart on the route card.
const f=fixture as unknown as {seed:PageNode;plan:CardRoutePlan;source:PageNode;projected:Record<'en'|'ar',PageNode>};
const column=(t:PageNode)=>t.children![0].children![0];
const route:NativeRouteItemBinding={mode:'route',module:'inventory',source:'products',field:'name',on_missing:'hide'};

describe('product from the page link, on a card column',()=>{
 it('saves in both languages and writes exactly the plan the backend checks',()=>{
  const en=changeCard(f.seed,'n_card0001','en',f.plan);
  const both=changeCard(en,'n_card0001','ar',f.plan);
  assertNativeTree(both);assertCardScope(both);
  expect(both).toEqual(f.source);
  expect(column(both).card!.content.ar).toEqual({module:'inventory',source:'website_cards',mode:'route',targets:{name:'n_name0001',price:'n_price001',image:'n_image001'}});
 });
 it('refuses a loose route plan, the same way checked_card_template does',()=>{
  const card=(plan:unknown)=>({schema:'mizan.page-card.experimental.v0',content:{ar:plan}});
  expect(cardProblem(card(f.plan),'column')).toBe(false);
  for(const loose of [{...f.plan,limit:1},{...f.plan,per_page:6},{...f.plan,products:[]},{...f.plan,module:'helpdesk'},{...f.plan,source:'products'},{...f.plan,mode:'item'},{...f.plan,targets:{name:'n_name0001',price:'n_name0001',image:'n_image001'}}])
   expect(cardProblem(card(loose),'column'),JSON.stringify(loose)).toBe(true);
 });
 it('accepts the backend layout of the sample product in both languages',()=>{
  for(const lang of ['en','ar'] as const){assertNativeTree(f.projected[lang]);expect(validResolvedTree(f.source,f.projected[lang],lang),lang).toBe(true)}
  // A row the backend removed because no product could be read is accepted as well.
  const empty=structuredClone(f.projected.ar);empty.children=[];
  expect(validResolvedTree(f.source,empty,'ar')).toBe(true);
 });
 it('refuses a projected price that is not the money format of its language',()=>{
  const wrong=structuredClone(f.projected.ar);column(wrong).children![1].content.ar={html:'<p>37495.00 EGP</p>'};
  expect(validResolvedTree(f.source,wrong,'ar')).toBe(false);
 });
 it('drops element connections inside the column, in both languages, so the card can be saved',()=>{
  let bound=f.seed;
  for(const [id,field] of [['n_name0001','name'],['n_price001','price'],['n_image001','image']] as const)
   for(const lang of ['en','ar'] as const)bound=changeItemBinding(bound,id,lang,{...route,field});
  expect(()=>changeCard(bound,'n_card0001','ar',f.plan)).toThrow('Product-card item scope cannot contain other data bindings.');
  const {tree,dropped}=dropElementBindingsInside(bound,'n_card0001');
  expect(dropped).toBe(3);expect(tree).toEqual(f.seed);
  expect(changeCard(changeCard(tree,'n_card0001','en',f.plan),'n_card0001','ar',f.plan)).toEqual(f.source);
 });
});

describe('elements connected to the page link, on the canvas',()=>{
 const g=fixture as unknown as {bound:PageNode;bound_projected:Record<'en'|'ar',PageNode>};
 it('accepts the sample product the backend fills in, add to cart included',()=>{
  assertNativeTree(g.bound);
  for(const lang of ['en','ar'] as const){assertNativeTree(g.bound_projected[lang]);expect(validResolvedTree(g.bound,g.bound_projected[lang],lang),lang).toBe(true)}
 });
 it('refuses an add-to-cart product that is not a product identity',()=>{
  const wrong=structuredClone(g.bound_projected.en);column(wrong).children![3].content.en={label:'Add to cart',product:'../admin'};
  expect(validResolvedTree(g.bound,wrong,'en')).toBe(false);
 });
});

describe('switching a page-link element back to Static',()=>{
 it('works in either language when the element is bound in both',()=>{
  const both=changeItemBinding(changeItemBinding(f.seed,'n_name0001','en',route),'n_name0001','ar',route);
  for(const lang of ['ar','en'] as const){
   const other=lang==='ar'?'en':'ar';
   const one=changeItemBinding(both,'n_name0001',lang,null);
   assertNativeTree(one);
   const heading=column(one).children![0];
   expect(heading.bindings!.schema).toBe(itemRouteBindingSchema);
   expect(Object.keys(heading.bindings!.content)).toEqual([other]);
   expect(changeItemBinding(one,'n_name0001',other,null)).toEqual(f.seed);
  }
 });
});

describe('missing-translation warning before publish',()=>{
 const oneLanguage=(t:PageNode)=>{const out=structuredClone(t);for(const n of column(out).children!)delete n.content.ar;return out};
 it('does not count card fields the product fills',()=>{
  const tree=oneLanguage(f.source);
  expect(missingCopyCounts(tree)).toEqual({ar:0,en:0});
  expect(missingCopyElements(tree,'ar','en')).toEqual([]);
  // A card section set up in one language still fills both: the storefront falls back to it.
  const enOnly=structuredClone(tree);delete column(enOnly).card!.content.ar;
  expect(missingCopyCounts(enOnly)).toEqual({ar:0,en:0});
 });
 it('does not count elements connected to the page link in that language',()=>{
  let tree=oneLanguage(f.seed);
  for(const [id,field] of [['n_name0001','name'],['n_price001','price'],['n_image001','image']] as const)
   for(const lang of ['en','ar'] as const)tree=changeItemBinding(tree,id,lang,{...route,field});
  expect(missingCopyCounts(tree)).toEqual({ar:0,en:0});
  // Connected in English only: the Arabic page shows the English placeholder, a real gap.
  const enOnly=changeItemBinding(tree,'n_name0001','ar',null);
  expect(missingCopyCounts(enOnly)).toEqual({ar:1,en:0});
  expect(missingCopyElements(enOnly,'ar','en').map(x=>x.id)).toEqual(['n_name0001']);
 });
 it('still counts a plain element written in one language',()=>{
  const tree=oneLanguage(f.seed);
  expect(missingCopyCounts(tree)).toEqual({ar:3,en:0});
 });
});

// Product pages had no h1: the product name sat in the card template's h3. When the card takes
// the product from the page link, its name heading becomes the page's h1 (medium size unless the
// owner sized it), in the tree, so the canvas shows what visitors get.
describe('the product name is the product page heading',()=>{
 const name=(tree:PageNode)=>column(tree).children!.find(c=>c.id==='n_name0001')!;
 it('becomes level 1 when the card reads the product from the page link',()=>{
  const tree=changeCard(f.seed,'n_card0001','ar',f.plan);
  expect(name(tree).settings.desktop).toEqual({level:1,size:'m'});
 });
 it('keeps a size the owner chose',()=>{
  const sized=structuredClone(f.seed);name(sized).settings={desktop:{level:3,size:'l'}};
  expect(name(changeCard(sized,'n_card0001','ar',f.plan)).settings.desktop).toEqual({level:1,size:'l'});
 });
 it('leaves a repeating card alone',()=>{
  const tree=changeCard(f.seed,'n_card0001','ar',{module:'inventory',source:'website_cards',limit:3,targets:f.plan.targets});
  expect(name(tree).settings).toEqual({});
 });
});
