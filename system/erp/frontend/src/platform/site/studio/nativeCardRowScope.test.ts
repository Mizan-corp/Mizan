import {describe, expect, it} from 'vitest';
import {cardRowIsSolo} from './nativeCards';
import type {PageNode} from './pagetree';

const col=(id:string,extra:Partial<PageNode>={}):PageNode=>({id,type:'column',settings:{},content:{},children:[],...extra} as PageNode);
const row=(id:string,kids:PageNode[]):PageNode=>({id,type:'columns',settings:{desktop:{columns:kids.length}},content:{},children:kids} as PageNode);
const page=(kids:PageNode[]):PageNode=>({id:'root',type:'section',settings:{},content:{},children:kids} as PageNode);

describe('product-card row scope', () => {
  it('accepts a column that is alone in its row', () => {
    const tree=page([row('r1',[col('c1')])]);
    expect(cardRowIsSolo(tree,'c1')).toBe(true);
  });
  it('refuses a column that shares its row', () => {
    const tree=page([row('r1',[col('c1'),col('c2')])]);
    expect(cardRowIsSolo(tree,'c1')).toBe(false);
  });
  it('refuses a column that is not in a row at all', () => {
    const tree=page([col('c1')]);
    expect(cardRowIsSolo(tree,'c1')).toBe(false);
  });
});
