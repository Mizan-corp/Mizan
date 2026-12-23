import {describe,it,expect} from 'vitest';
import type {PageNode} from '../../studio/pagetree';
import {assertNativeTree} from '../../studio/nativeTree';
import {createPreset} from '../../studio/nativePresets';
import kit from './kitPages.fixture.json';
import {findNode,sections,walk} from './editModel';
import {photoForSample,presetStarterLines,removeNode,sampleArt,starterNodes} from './starter';

const pages=kit as unknown as Record<'home'|'policies'|'checkout',PageNode>;
const node=(id:string,type:string,content:PageNode['content']={},settings:PageNode['settings']={},children?:PageNode[]):PageNode=>({id,type,settings,content,...(children?{children}:{})});
const band=(id:string,kids:PageNode[],settings:PageNode['settings']={})=>node('n_'+id+'row00000',
 'columns',{},{desktop:{columns:1}},[node('n_'+id+'col00000','column',{},settings,kids)]);

/** Wirya's home as the round-5 trial found it: the page title in a card, then a hero with the
    Studio's sample sculpture and a placeholder line, then the shop's own words. */
function wirya():PageNode{
 return node('n_root00000000001','section',{},{},[
  band('title',[node('n_titlehead000001','heading',{ar:{text:'الرئيسية'}},{desktop:{level:1}})],{desktop:{background:'card',rounded:true}}),
  node('n_herorow00000001','columns',{},{desktop:{columns:2}},[
   node('n_herotext0000001','column',{},{},[
    node('n_heroh0000000001','heading',{ar:{text:'صيانة الكمبيوتر واللابتوب في السويس'}},{desktop:{level:2}}),
    node('n_herop0000000001','text',{en:{html:'<p>Your own words go here. Select any element to make this section yours.</p>'}}),
   ]),
   node('n_heroart00000001','column',{},{},[node('n_heroimage000001','image',{en:{alt:'Sculpture'}},{desktop:{art:'sculpture',rounded:true}})]),
  ]),
  band('own',[node('n_ownline00000001','text',{ar:{html:'<p>فحص مجاني، والسعر قبل أي إصلاح.</p>'}})]),
 ]);
}

describe('starter content',()=>{
 it('knows the Studio presets\' placeholder lines and its sample art',()=>{
  const lines=presetStarterLines();
  expect(lines.has('your own words go here. select any element to make this section yours.')).toBe(true);
  expect(lines.has('section title')).toBe(true);
  // a block that starts in both languages is product copy, never a placeholder
  const root=node('n_root00000000002','section');
  const form=walk(createPreset(root,'contact_form')).filter(n=>n.type==='heading');
  for(const h of form)expect(lines.has(String(h.content.en?.text??'').toLowerCase())).toBe(false);
  expect(sampleArt(findNode(wirya(),'n_heroimage000001')!)).toBe(true);
 });
 it('finds the leftovers on Wirya\'s home, and only them',()=>{
  const found=starterNodes(wirya(),{home:true,titles:{ar:'الرئيسية',en:'Home'},lines:[]});
  expect(Object.fromEntries(found)).toEqual({n_titlehead000001:'title',n_herop0000000001:'text',n_heroimage000001:'image'});
  // on another page a heading with the page's name is the page's own title
  expect(starterNodes(wirya(),{home:false,titles:{ar:'الرئيسية'},lines:[]}).has('n_titlehead000001')).toBe(false);
 });
 it('never flags the kit\'s own pages, and flags a gallery section\'s example lines',()=>{
  for(const tree of Object.values(pages))expect(starterNodes(tree,{home:true,titles:{ar:'الرئيسية',en:'Home'},lines:[]}).size).toBe(0);
  const withReview={...pages.policies,children:[...pages.policies.children!,band('rev',[node('n_revquote0000001','text',{ar:{html:'<p>اكتب هنا كلام العميل زي ما قاله.</p>'}})])]};
  expect(starterNodes(withReview,{home:false,titles:{},lines:['اكتب هنا كلام العميل زي ما قاله.']}).get('n_revquote0000001')).toBe('text');
 });
 it('takes a node off with the boxes it leaves empty, never the page\'s last section',()=>{
  const tree=wirya();
  const noTitle=removeNode(tree,'n_titlehead000001');
  expect(sections(noTitle).map(r=>r.id)).toEqual(['n_herorow00000001','n_ownrow00000']);
  const noArt=removeNode(tree,'n_heroimage000001');
  const hero=sections(noArt)[1];
  expect(hero.children!.map(c=>c.id)).toEqual(['n_herotext0000001']);
  expect(hero.settings.desktop.columns).toBe(1);
  expect(()=>assertNativeTree(noArt)).not.toThrow();
  const one=node('n_root00000000003','section',{},{},[band('only',[node('n_onlyline0000001','text',{ar:{html:'<p>x</p>'}})])]);
  expect(removeNode(one,'n_onlyline0000001')).toBe(one);
  expect(removeNode(tree,'n_nothere00000001')).toBe(tree);
 });
 it('puts a product photo in place of the sample art, in every language, with the product\'s name',()=>{
  const next=photoForSample(wirya(),'n_heroimage000001','/uploads/t/x/product_image/m90.webp',{ar:'ماوس لوجيتك',en:'Logitech mouse'});
  const img=findNode(next,'n_heroimage000001')!;
  expect(img.content).toEqual({en:{alt:'Logitech mouse',src:'/uploads/t/x/product_image/m90.webp'},ar:{src:'/uploads/t/x/product_image/m90.webp',alt:'ماوس لوجيتك'}});
  expect(img.settings.desktop).toEqual({rounded:true});
  expect(sampleArt(img)).toBe(false);
  expect(starterNodes(next,{home:true,titles:{},lines:[]}).has('n_heroimage000001')).toBe(false);
 });
});
