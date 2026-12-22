// @vitest-environment jsdom
// The card block in the studio: the tree rules, the structure rules, the inspector's setting
// surface and the preview renderer. Mirrors system/core/backend/tests/test_card_block.py.
import {describe,expect,it} from 'vitest';
import {readFileSync} from 'node:fs';
import {join} from 'node:path';
import {renderToStaticMarkup} from 'react-dom/server';
import {createElement} from 'react';
import TreePreview from './treerender';
import {assertNativeTree,editNativeTree,nativeSettingChoices,nativeContentFields} from './nativeTree';
import {changeStructure,childTypes} from './nativeStructure';
import {createPreset} from './nativePresets';
import {nativeNodes} from './nativeTree';
import type {PageNode} from './pagetree';

const finished:PageNode={id:'n_crd1',type:'card',
  settings:{desktop:{border:'hairline',background:'card',rounded:true,padding:'m',hover:'lift'}},
  content:{en:{href:'/services'}},
  children:[{id:'n_hd01',type:'heading',settings:{desktop:{level:3}},content:{en:{text:'Repairs'}}},
            {id:'n_tx01',type:'text',settings:{},content:{en:{html:'<p>Same day</p>'}}}]};
const card=(over:Partial<PageNode>={}):PageNode=>({...finished,...over});

const page=(node:PageNode=card()):PageNode=>({id:'n_root1',type:'section',settings:{desktop:{}},content:{},
  children:[{id:'n_cols1',type:'columns',settings:{desktop:{columns:2}},content:{},
    children:[{id:'n_col01',type:'column',settings:{},content:{},children:[node]},
              {id:'n_col02',type:'column',settings:{},content:{},children:[{id:'n_hd02',type:'heading',settings:{},content:{en:{text:'Other'}}}]}]}]} as PageNode);

const render=(tree:PageNode)=>renderToStaticMarkup(createElement(TreePreview,{tree,lang:'en',device:'desktop' as const}));

describe('the card block in the studio tree',()=>{
 it('accepts a card in a column and refuses one where a row belongs',()=>{
  expect(()=>assertNativeTree(page())).not.toThrow();
  expect(()=>assertNativeTree({...page(),children:[card()]} as PageNode)).toThrow();
 });

 it('refuses a card inside a card',()=>{
  const nested=page(card({children:[card({id:'n_crd2'})]}));
  expect(()=>assertNativeTree(nested)).toThrow();
 });

 it('refuses a linked card that also holds a button',()=>{
  const button:PageNode={id:'n_bt01',type:'button',settings:{},content:{en:{label:'Book',href:'/book'}}} as PageNode;
  expect(()=>assertNativeTree(page(card({children:[button]})))).toThrow();
  const unlinked=page(card({content:{en:{}},children:[button]}));
  expect(()=>assertNativeTree(unlinked)).not.toThrow();
 });

 it('refuses a linked card that also holds a form or an add-to-cart block',()=>{
  const form:PageNode={id:'n_fm01',type:'form',settings:{},content:{en:{}}} as PageNode;
  const add:PageNode={id:'n_ac01',type:'add_to_cart',settings:{},content:{en:{}}} as PageNode;
  for(const child of [form,add]){
   expect(()=>assertNativeTree(page(card({children:[child]})))).toThrow(/one link/);
   expect(()=>assertNativeTree(page(card({content:{en:{}},children:[child]})))).not.toThrow();
  }
 });

 it('takes a resting shadow from the same tokens as a column',()=>{
  expect(nativeSettingChoices('card').shadow).toEqual(['s','m','l']);
  const shadowed=page(card({settings:{desktop:{border:'hairline',background:'card',rounded:true,padding:'m',hover:'lift',shadow:'m'}}}));
  expect(()=>assertNativeTree(shadowed)).not.toThrow();
  expect(render(shadowed)).toContain('mz-shadow-m');
  expect(()=>editNativeTree(page(),{kind:'setting',id:'n_crd1',device:'desktop',field:'shadow',value:'0 2px 4px red'})).toThrow();
 });

 it('stretches the column through its padded wrapper in the preview stylesheet',()=>{
  const css=readFileSync(join(__dirname,'studio.css'),'utf8');
  expect(css).toContain('.preview-frame .mz-node:has(>.mz-column > .mz-node > .mz-card){display:flex;flex-direction:column}');
  expect(css).toContain('.preview-frame .mz-node:has(>.mz-column > .mz-node > .mz-card)>.mz-column{flex:1 0 auto;min-height:0}');
  expect(css).toContain('.preview-frame .mz-node.mz-shadow-m>:first-child{box-shadow:0 6px 16px rgb(0 0 0/.12),0 2px 6px rgb(0 0 0/.08)}');
 });

 it('keeps the border to its tokens and the href to a safe link',()=>{
  expect(nativeSettingChoices('card').border).toEqual(['none','hairline','strong','brand']);
  expect(nativeContentFields('card').href).toBe(2000);
  for(const token of ['none','hairline','strong','brand'])
   expect(()=>editNativeTree(page(),{kind:'setting',id:'n_crd1',device:'desktop',field:'border',value:token})).not.toThrow();
  expect(()=>editNativeTree(page(),{kind:'setting',id:'n_crd1',device:'desktop',field:'border',value:'4px solid red'})).toThrow();
  expect(()=>editNativeTree(page(),{kind:'content',id:'n_crd1',lang:'en',field:'href',value:'javascript:alert(1)'})).toThrow();
 });

 it('offers a card under a column and the basic blocks under a card',()=>{
  expect(childTypes('column')).toContain('card');
  expect(childTypes('card')).toContain('heading');
  expect(childTypes('card')).not.toContain('column');
 });

 it('wraps a card dropped on a section into the row and column it needs',()=>{
  const tree=page();
  const next=changeStructure({tree,past:[],future:[]},{kind:'insert',parentId:'n_root1',type:'card',id:'n_newcard'});
  const row=next.tree.children!.at(-1)!;
  expect(row.type).toBe('columns');
  expect(row.children![0].type).toBe('column');
  expect(row.children![0].children![0].type).toBe('card');
  expect(row.children![0].children![0].settings.desktop!.border).toBe('hairline');
  assertNativeTree(next.tree);
 });

 it('adds a row of three finished cards from the library',()=>{
  const tree=page();
  const next={...tree,children:[...tree.children!,createPreset(tree,'card_row')]} as PageNode;
  const cards=nativeNodes(next).filter(n=>n.type==='card');
  expect(cards.length).toBe(4); // the page's own card plus the three the preset adds
  expect(cards.every(c=>c.settings.desktop!.border==='hairline')).toBe(true);
  assertNativeTree(next);
 });
});

describe('the card in the studio preview',()=>{
 it('draws the surface on the element inside the wrapper and links the whole card',()=>{
  const html=render(page());
  expect(html).toContain('<a class="mz-card mz-background-card mz-rounded mz-padding-m mz-border-hairline" href="/services"');
  const wrapper=html.split('<div id="n_crd1"')[1].split('>')[0];
  expect(wrapper).toContain('mz-hover-lift');
  for(const token of ['mz-padding-','mz-background-','mz-rounded','mz-border-'])expect(wrapper).not.toContain(token);
 });

 it('draws a plain surface when the card is not a link',()=>{
  const html=render(page(card({content:{en:{}}})));
  expect(html).toContain('<div class="mz-card mz-background-card mz-rounded mz-padding-m mz-border-hairline">');
  expect(html).not.toContain('<a class="mz-card');
 });
});
