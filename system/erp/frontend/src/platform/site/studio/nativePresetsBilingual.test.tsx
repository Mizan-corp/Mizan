// @vitest-environment jsdom
// A block a visitor uses starts bilingual. The presets used to save their copy in English only,
// so a newly inserted services, cart, checkout or contact block showed English (or nothing) on
// the Arabic page until someone translated every line. Mirrors
// system/core/backend/tests/test_arabic_storefront_pages.py on the published side.
import {describe,expect,it} from 'vitest';
import {renderToStaticMarkup} from 'react-dom/server';
import {createElement} from 'react';
import TreePreview from './treerender';
import {toPageTree,type PageNode} from './pagetree';
import {initialProject} from './model';
import {changeStructure} from './nativeStructure';
import {assertNativeTree,nativeNodes} from './nativeTree';
import {createPreset,type PresetKind} from './nativePresets';

const FUNCTION_PRESETS:[PresetKind,string][]=[
 ['cart','cart'],['checkout','checkout'],['maintenance_track','maintenance_track'],['account','account'],
 ['account_addresses','account_addresses'],['account_orders','account_orders'],['account_wishlist','account_wishlist'],
 ['services_catalog','services_catalog'],['service_request','service_request'],['contact_form','form'],['add_to_cart','add_to_cart'],
];

const inserted=(preset:PresetKind)=>{
 const tree=toPageTree(initialProject);
 const state=changeStructure({tree,past:[] as typeof tree[],future:[] as typeof tree[]},{kind:'preset',preset});
 assertNativeTree(state.tree);
 return state.tree;
};

describe('the function presets start bilingual',()=>{
 for(const [preset,type] of FUNCTION_PRESETS){
  it(`${preset} writes every line in Arabic and English`,()=>{
   const block=nativeNodes(inserted(preset)).find(n=>n.type===type)!;
   const {en,ar}=block.content as Record<string,Record<string,unknown>>;
   expect(en&&ar).toBeTruthy();
   expect(Object.keys(ar).sort()).toEqual(Object.keys(en).sort());
   for(const key of Object.keys(ar)){
    expect(typeof ar[key]==='string'&&(ar[key] as string).trim()).toBeTruthy();
    expect(ar[key]).not.toBe(en[key]);
    expect(ar[key] as string).toMatch(/[\u0600-\u06FF]/);
   }
  });
 }

 it('uses the Arabic the published page already prints',()=>{
  const ar=(preset:PresetKind,type:string)=>nativeNodes(inserted(preset)).find(n=>n.type===type)!.content.ar!;
  expect(ar('services_catalog','services_catalog')).toMatchObject({starting_price_label:'يبدأ من',empty_message:'لا توجد خدمات متاحة حاليًا.'});
  expect(ar('cart','cart')).toMatchObject({qty_label:'الكمية',update_label:'تحديث',remove_label:'إزالة',total_label:'الإجمالي',empty_message:'السلة فارغة.'});
  expect(ar('checkout','checkout')).toMatchObject({name_label:'الاسم',phone_label:'رقم الهاتف',address_label:'العنوان',notes_label:'ملاحظات',submit_label:'تأكيد الطلب'});
  expect(ar('service_request','service_request')).toMatchObject({submit_label:'إرسال الطلب',note_label:'ما الذي تحتاجه؟'});
  expect(ar('contact_form','form')).toMatchObject({title:'تواصل معنا',phone_label:'رقم الموبايل',submit_label:'إرسال'});
 });

 it('the contact preset heading and line come in both languages too',()=>{
  const made=createPreset(toPageTree(initialProject),'contact_form');
  for(const n of nativeNodes(made).filter(n=>n.type==='heading'||n.type==='text')){
   expect(Object.keys(n.content).sort()).toEqual(['ar','en']);
  }
 });
});

describe('the canvas prints the published price label',()=>{
 const page=(content:PageNode['content']):PageNode=>({id:'n_root1',type:'section',settings:{desktop:{}},content:{},
  children:[{id:'n_cols1',type:'columns',settings:{desktop:{}},content:{},
   children:[{id:'n_col01',type:'column',settings:{},content:{},
    children:[{id:'n_svc01',type:'services_catalog',settings:{desktop:{}},content}]}]}]} as PageNode);
 const render=(tree:PageNode,lang:string)=>renderToStaticMarkup(createElement(TreePreview,{tree,lang,device:'desktop' as const}));

 it('reads «يبدأ من» on an Arabic canvas with no Arabic label written',()=>{
  const html=render(page({en:{starting_price_label:'Starting from'}}),'ar');
  expect(html).toContain('يبدأ من: 100 ج.م');
  expect(html).not.toContain('Starting from');
 });
 it('keeps the English default and the author label',()=>{
  expect(render(page({}),'en')).toContain('Starting from: 100 EGP');
  expect(render(page({ar:{starting_price_label:'ابتداءً من'}}),'ar')).toContain('ابتداءً من: 100 ج.م');
 });
});

// «السلة» + «سلة التسوق»: a new page arrives with its title as a level-1 heading (newPage.ts),
// and the cart and checkout presets brought a title of their own on top of it. On a page that
// already has its title they come without one; on a page without, they bring theirs.
describe('the cart and checkout pages print one title',()=>{
 const page=(withTitle:boolean):PageNode=>({id:'n_page000000000001',type:'section',settings:{},content:{},children:withTitle?[
  {id:'n_cols000000000001',type:'columns',settings:{},content:{},children:[{id:'n_col0000000000001',type:'column',settings:{},content:{},children:[
   {id:'n_head000000000001',type:'heading',settings:{desktop:{level:1}},content:{ar:{text:'السلة'},en:{text:'Cart'}}}]}]}]:[]});
 for(const [kind,title] of [['cart',['سلة التسوق','Shopping cart']],['checkout',['إتمام الطلب','Checkout']]] as const){
  it(`${kind} on a page that already has its title comes without its own`,()=>{
   const block=nativeNodes(createPreset(page(true),kind)).find(n=>n.type===kind)!;
   expect(block.content.ar?.title).toBeUndefined();
   expect(block.content.en?.title).toBeUndefined();
   // Everything else still arrives in both languages.
   expect(Object.keys(block.content.ar!).length).toBeGreaterThan(3);
   expect(Object.keys(block.content.ar!).sort()).toEqual(Object.keys(block.content.en!).sort());
  });
  it(`${kind} on a page with no title brings its own`,()=>{
   const block=nativeNodes(createPreset(page(false),kind)).find(n=>n.type===kind)!;
   expect(block.content.ar?.title).toBe(title[0]);
   expect(block.content.en?.title).toBe(title[1]);
  });
 }
 it('only the cart and checkout drop the title: a services list under a page title keeps its heading',()=>{
  const block=nativeNodes(createPreset(page(true),'services_catalog')).find(n=>n.type==='services_catalog')!;
  expect(block.content.ar?.title).toBe('خدماتنا');
 });
});
