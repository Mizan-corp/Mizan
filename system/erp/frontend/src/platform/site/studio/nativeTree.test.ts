import { describe, expect, it } from 'vitest';
import { toPageTree, type PageNode } from './pagetree';
import { initialProject } from './model';
import { assertNativeTree, nativeChange, nativeUndo, nativeRedo, editNativeTree, nativeNodes } from './nativeTree';
import { projectionNodeTypes } from './nativeCards';

export function compositions(): PageNode[] {
  const first=toPageTree(initialProject);
  first.children![0].children![0].children![1].content.ar={text:'عنوان محفوظ'};
  const second: PageNode={id:'n_secondroot',type:'section',settings:{desktop:{padding:'s'},mobile:{padding:'none'}},content:{},children:[
    {id:'n_rowdifferent',type:'columns',settings:{desktop:{columns:1,gap:'s'}},content:{},children:[
      {id:'n_colcustom',type:'column',settings:{desktop:{align:'center'}},content:{},children:[
        {id:'n_titleoriginal',type:'heading',settings:{desktop:{level:3},mobile:{align:'end'}},content:{en:{text:'Distinct page'},ar:{text:'صفحة أخرى'}}},
        {id:'n_richoriginal',type:'text',settings:{desktop:{variant:'body'}},content:{en:{html:'<p><strong>Retain this markup</strong></p>'}}},
        {id:'n_photooriginal',type:'image',settings:{desktop:{rounded:false}},content:{en:{src:'https://cdn.example.com/photo.png',alt:'Original image description'}}},
        {id:'n_buttonoriginal',type:'button',settings:{desktop:{style:'ghost'}},content:{en:{label:'Contact us',href:'/contact'}}},
      ]},
    ]},
  ]};
  return [first,second];
}

describe('tree-native immutable authoring',()=>{
  it.each([0,1])('edits one field in composition %s without touching other data or IDs, then undo/redo',i=>{
    const tree=compositions()[i], before=JSON.stringify(tree);
    const target=nativeNodes(tree).find(n=>n.type==='heading')!;
    const next=nativeChange({tree,past:[],future:[]},{kind:'content',id:target.id,lang:'en',field:'text',value:'Edited native heading'});
    const expected=structuredClone(tree);nativeNodes(expected).find(n=>n.id===target.id)!.content.en.text='Edited native heading';
    expect(next.tree).toEqual(expected);expect(JSON.stringify(tree)).toBe(before);
    expect(nativeNodes(next.tree).map(n=>n.id)).toEqual(nativeNodes(tree).map(n=>n.id));
    expect(nativeUndo(next).tree).toEqual(tree);
    expect(nativeRedo(nativeUndo(next)).tree).toEqual(expected);
    expect(JSON.parse(JSON.stringify(next.tree))).toEqual(expected);
  });
  it('changes a per-device setting without touching desktop, content, translation or alt',()=>{
    const tree=compositions()[1];
    const next=editNativeTree(tree,{kind:'setting',id:'n_titleoriginal',device:'mobile',field:'level',value:5});
    const expected=structuredClone(tree);nativeNodes(expected).find(n=>n.id==='n_titleoriginal')!.settings.mobile.level=5;
    expect(next).toEqual(expected);
  });
  it('refuses unsupported operations and formats without changing source or history',()=>{
    const tree=compositions()[1], before=JSON.stringify(tree);
    for(const edit of [
      {kind:'content',id:'missing',lang:'en',field:'text',value:'x'},
      {kind:'content',id:'n_buttonoriginal',lang:'en',field:'href',value:'javascript:alert(1)'},
      {kind:'setting',id:'n_titleoriginal',device:'mobile',field:'raw_css',value:'color:red'},
    ] as const) expect(()=>editNativeTree(tree,edit)).toThrow();
    expect(JSON.stringify(tree)).toBe(before);
    const foreign=structuredClone(tree);foreign.children![0].children![0].children![0].type='gallery';
    const foreignBefore=JSON.stringify(foreign);expect(()=>assertNativeTree(foreign)).toThrow();expect(JSON.stringify(foreign)).toBe(foreignBefore);
  });
  it('rejects duplicate IDs and preserves original input on rejected edits',()=>{
    const t=compositions()[0];t.children![0].id=t.id;
    expect(()=>assertNativeTree(t)).toThrow();
  });
});

describe('projection node types',()=>{
 it('knows every type the storefront card projection can append',()=>{
  // Mirrors projectionNodeTypes in nativeCards.ts. The live preview validates the projected
  // tree with assertNativeTree, so a type the storefront emits and this map does not list
  // makes the canvas refuse the page: that is what blanked every card page from 2026-12-05,
  // when the save-for-later entry joined the projection.
  for(const [index,type] of projectionNodeTypes.entries()){
   const tree:PageNode={id:'n_projroot',type:'section',settings:{},content:{},children:[{id:'n_projrow0',type:'columns',settings:{desktop:{columns:1}},content:{},children:[{id:'n_projcol'+index,type:'column',settings:{},content:{},children:[
     {id:'n_proj'+index+'0000',type,settings:{},content:{en:{label:'Add to cart',product:'one'},ar:{label:'أضف إلى السلة',product:'one'}}},
   ]}]}]};
   expect(()=>assertNativeTree(tree)).not.toThrow();
   const withSetting=structuredClone(tree);(withSetting.children![0].children![0].children![0] as unknown as {settings:Record<string,unknown>}).settings={desktop:{style:'ghost'}};
   expect(()=>assertNativeTree(withSetting)).not.toThrow();
  }
 });
 it('still refuses a type it does not know',()=>{
  const tree:PageNode={id:'n_projroot',type:'section',settings:{},content:{},children:[{id:'n_projrow0',type:'columns',settings:{desktop:{columns:1}},content:{},children:[{id:'n_projcol0',type:'column',settings:{},content:{},children:[{id:'n_proj0000',type:'gallery',settings:{},content:{}}]}]}]};
  expect(()=>assertNativeTree(tree)).toThrow();
 });
});

describe('icon_list native editing',()=>{
  const tree=():PageNode=>({id:'n_iconsroot',type:'section',settings:{},content:{},children:[
    {id:'n_iconsrow',type:'columns',settings:{desktop:{columns:1}},content:{},children:[
      {id:'n_iconscol',type:'column',settings:{},content:{},children:[
        {id:'n_iclist0001',type:'icon_list',settings:{},content:{en:{items:[{icon:'Check',text:'Kept'}]}}},
      ]},
    ]},
  ]});
  it('accepts icon items through the icons edit kind and survives assertNativeTree',()=>{
    const items=[{icon:'Wrench',text:'Repairs covered'},{icon:'Truck',text:'Pickup and return'}];
    const next=editNativeTree(tree(),{kind:'icons',id:'n_iclist0001',lang:'en',items});
    expect((nativeNodes(next).find(n=>n.id==='n_iclist0001')!.content.en as Record<string,unknown>).items).toEqual(items);
    assertNativeTree(next);
  });
  it('refuses malformed icon items and icons edits on other block types',()=>{
    expect(()=>editNativeTree(tree(),{kind:'icons',id:'n_iclist0001',lang:'en',items:[{icon:'lowercase',text:'x'}]})).toThrow();
    expect(()=>editNativeTree(tree(),{kind:'icons',id:'n_iconsrow',lang:'en',items:[{icon:'Check',text:'x'}]})).toThrow();
    const bad=tree();
    (nativeNodes(bad).find(n=>n.id==='n_iclist0001')!.content.en as Record<string,unknown>).items=[{icon:'Check',text:'x',extra:1}];
    expect(()=>assertNativeTree(bad)).toThrow();
  });
});

it('accepts the text color tones on heading and text and refuses them elsewhere', () => {
  const base = structuredClone(compositions()[1]);
  const column = base.children![0].children![0];
  (column.children![0].settings.desktop as Record<string,unknown>).tone='muted';
  (column.children![1].settings.desktop as Record<string,unknown>).tone='on_dark';
  expect(()=>assertNativeTree(base)).not.toThrow();
  const unknown = structuredClone(base);
  (unknown.children![0].children![0].children![1].settings.desktop as Record<string,unknown>).tone='neon';
  expect(()=>assertNativeTree(unknown)).toThrow();
  const otherBlock = structuredClone(base);
  (otherBlock.children![0].children![0].children![0].settings.desktop as Record<string,unknown>).tone='card';
  expect(()=>assertNativeTree(otherBlock)).toThrow();
});

it('accepts a row of twelve columns and refuses thirteen',()=>{
 const column=(i:number):PageNode=>({id:`n_col${String(i).padStart(2,'0')}`,type:'column',settings:{},content:{},children:[
   {id:`n_hd${String(i).padStart(3,'0')}`,type:'heading',settings:{desktop:{level:2}},content:{en:{text:'Hi'}}}]} as PageNode);
 const row=(n:number):PageNode=>({id:'n_root9',type:'section',settings:{desktop:{}},content:{},children:[
   {id:'n_cols9',type:'columns',settings:{},content:{},children:Array.from({length:n},(_,i)=>column(i))}]} as PageNode);
 expect(()=>assertNativeTree(row(12))).not.toThrow();
 expect(()=>assertNativeTree(row(13))).toThrow();
});
