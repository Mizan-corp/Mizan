import {describe,it,expect} from 'vitest';
import fixtures from './nativeCards.fixture.json';
import {assertNativeTree,editNativeTree} from './nativeTree';
import {validResolvedTree,hasBindings} from './nativeBindings';
import {changeCard,cardProblem,projectionNodeTypes} from './nativeCards';
import type {PageNode} from './pagetree';
const f=fixtures as unknown as Record<string,PageNode>;
describe('native editable product cards',()=>{
 it('accepts actual Python projections for full, missing fields and no records',()=>{assertNativeTree(f.source);expect(hasBindings(f.source)).toBe(true);for(const key of ['full','optional','empty']){assertNativeTree(f[key]);expect(validResolvedTree(f.source,f[key],'en'),key).toBe(true);expect(hasBindings(f[key])).toBe(false)}});
 it('retains template content and editing styles',()=>{const changed=editNativeTree(f.source,{kind:'setting',id:'n_heading',device:'desktop',field:'level',value:2});expect(changed.children![0].children![0].children![0].settings.desktop.level).toBe(2);expect(changed.children![0].children![0].card).toEqual(f.source.children![0].children![0].card)});
 it('refuses arbitrary metadata, price, image, source and replacement structure',()=>{
  for(const mutate of [(x:PageNode)=>x.children![0].settings.desktop!.columns=6,(x:PageNode)=>x.children![0].children![0].children![1].content.en.html='<p>0.00 COST</p>',(x:PageNode)=>x.children![0].children![0].children![2].content.en.src='https://evil.invalid/a.png',(x:PageNode)=>x.children![0].children![0].children![0].content.ar={text:'Changed other language'},(x:PageNode)=>x.children![0].children![0].children!.push(structuredClone(x.children![0].children![0].children![0]))]){const changed=structuredClone(f.full);mutate(changed);expect(validResolvedTree(f.source,changed,'en')).toBe(false)}
 });
 it('refuses missing language and invalid source',()=>{expect(validResolvedTree(f.source,f.full,'ar')).toBe(false);const t=structuredClone(f.source);(t.children![0].children![0].card!.content.en as unknown as {source:string}).source='private';expect(()=>assertNativeTree(t)).toThrow();expect(cardProblem(null,'column')).toBe(true)});
 it('caps card tracks at the designed column count',()=>{
  const source=structuredClone(f.source);source.children![0].settings={desktop:{columns:3}};
  const two=structuredClone(f.full);two.children![0].settings={desktop:{columns:2}};
  expect(validResolvedTree(source,two,'en')).toBe(true);
  const squeezed=structuredClone(two);squeezed.children![0].settings={desktop:{columns:3}};
  expect(validResolvedTree(source,squeezed,'en')).toBe(false);
 });
 it('accepts the projection entries the storefront appends and refuses anything else',()=>{
  const card=(tree:PageNode)=>tree.children![0].children![0];
  expect(card(f.full).children!.map(n=>n.type)).toEqual(['heading','text','image','add_to_cart','wishlist_toggle']);
  const drop=structuredClone(f.full);drop.children![0].children![0].children!.pop();expect(validResolvedTree(f.source,drop,'en')).toBe(false);
  const blank=structuredClone(f.full);blank.children![0].children![0].children![4].content.en={label:'',product:'one'};expect(validResolvedTree(f.source,blank,'en')).toBe(false);
  const swop=structuredClone(f.full);const kids=swop.children![0].children![0].children!;kids[3]=kids[4];kids[4]={...kids[4],type:'add_to_cart'};expect(validResolvedTree(f.source,swop,'en')).toBe(false);
  const extra=structuredClone(f.full);extra.children![0].children![0].children!.push({id:'n_0123456789abcdef',type:'button',settings:{},content:{en:{label:'Buy',href:'/x'}}});expect(validResolvedTree(f.source,extra,'en')).toBe(false);
 });
 it('names every type the projection appends',()=>{expect([...projectionNodeTypes]).toEqual(['add_to_cart','wishlist_toggle'])});
 it('disconnects only current language without changing static content',()=>{const out=changeCard(f.source,'n_col00','en',null);expect(hasBindings(out)).toBe(false);expect(out.children![0].children![0].content).toEqual(f.source.children![0].children![0].content)});
});
