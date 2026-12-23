import {describe,it,expect} from 'vitest';
import {duplicateTitle,withoutBlockTitle} from './duplicateTitle';
import {assertNativeTree} from './nativeTree';
import {missingCopyCounts} from './contentLang';
import type {PageNode} from './pagetree';

const n=(raw:string,type:string,content:PageNode['content']={},settings:PageNode['settings']={},children?:PageNode[]):PageNode=>({id:'n_'+raw.toLowerCase().replace(/[^a-z0-9]/g,'')+'0000',type,settings,content,...(children?{children}:{})});
const band=(id:string,kids:PageNode[])=>n(id+'r','columns',{},{desktop:{columns:1}},[n(id+'c','column',{},{},kids)]);
const h1=(ar:string,en:string)=>n('h1','heading',{ar:{text:ar},en:{text:en}},{desktop:{level:1}});
const cart=(content:PageNode['content'])=>n('cart','cart',content);
const page=(...rows:PageNode[])=>n('root','section',{},{},rows);
const CART={ar:{title:'سلة التسوق',empty_message:'السلة فارغة.'},en:{title:'Shopping cart',empty_message:'Your cart is empty.'}};

describe('a page title printed twice',()=>{
 it('finds the level-1 title followed by a titled cart, as on the Wirya cart page',()=>{
  const tree=page(band('a',[h1('السلة','Cart')]),band('b',[cart(CART)]));
  assertNativeTree(tree);
  expect(duplicateTitle(tree,'ar')).toEqual({blockId:'n_cart0000',blockType:'cart',pageTitle:'السلة',blockTitle:'سلة التسوق'});
  expect(duplicateTitle(tree,'en')).toEqual({blockId:'n_cart0000',blockType:'cart',pageTitle:'Cart',blockTitle:'Shopping cart'});
 });

 it('finds "Checkout" then "Checkout", and reads a missing language the way the page falls back',()=>{
  const tree=page(band('a',[n('h1','heading',{en:{text:'Checkout'}},{desktop:{level:1}}),n('co','checkout',{en:{title:'Checkout'}})]));
  expect(duplicateTitle(tree,'en')).toMatchObject({blockId:'n_co0000',pageTitle:'Checkout',blockTitle:'Checkout'});
  // An Arabic visitor reads the heading's English (it has no Arabic) and the block's preset title in
  // Arabic (render.py prints an untouched preset line in the page's language): quoted as they read.
  expect(duplicateTitle(tree,'ar')).toMatchObject({blockId:'n_co0000',pageTitle:'Checkout',blockTitle:'إتمام الطلب'});
 });

 it('quotes an untouched English preset title in Arabic, as the Arabic page prints it (round 5)',()=>{
  const tree=page(band('a',[n('h1','heading',{ar:{text:'السلة'}},{desktop:{level:1}}),n('cart','cart',{en:{title:'Shopping cart'}})]));
  expect(duplicateTitle(tree,'ar')).toMatchObject({pageTitle:'السلة',blockTitle:'سلة التسوق'});
  // The owner's own English title is their copy: it is quoted as written.
  const own=page(band('a',[n('h1','heading',{ar:{text:'السلة'}},{desktop:{level:1}}),n('cart','cart',{en:{title:'Your bag'}})]));
  expect(duplicateTitle(own,'ar')).toMatchObject({blockTitle:'Your bag'});
 });

 it('says nothing when something stands between them, the block has no title, or the page has no level-1 title',()=>{
  expect(duplicateTitle(page(band('a',[h1('السلة','Cart'),n('t','text',{ar:{html:'<p>مقدمة</p>'}})]),band('b',[cart(CART)])),'ar')).toBeNull();
  expect(duplicateTitle(page(band('a',[h1('السلة','Cart')]),band('b',[cart({ar:{title:''},en:{}})])),'ar')).toBeNull();
  // The Simple kit's cart page: no level-1 heading, the block's title is the only one.
  expect(duplicateTitle(page(band('b',[cart(CART)])),'ar')).toBeNull();
  expect(duplicateTitle(page(band('a',[n('h','heading',{ar:{text:'السلة'}},{desktop:{level:2}})]),band('b',[cart(CART)])),'ar')).toBeNull();
  expect(duplicateTitle(null,'ar')).toBeNull();
 });

 it('clears the block title in both languages and keeps everything else',()=>{
  const tree=page(band('a',[h1('السلة','Cart')]),band('b',[cart(CART)]));
  const next=withoutBlockTitle(tree,'n_cart0000');
  assertNativeTree(next);
  const block=next.children![1].children![0].children![0];
  expect(block.content).toEqual({ar:{title:'',empty_message:'السلة فارغة.'},en:{title:'',empty_message:'Your cart is empty.'}});
  expect(next.children![0]).toEqual(tree.children![0]);
  expect(duplicateTitle(next,'ar')).toBeNull();
  expect(missingCopyCounts(next)).toEqual(missingCopyCounts(tree));
  expect(()=>withoutBlockTitle(tree,'nope')).toThrow();
 });
});
