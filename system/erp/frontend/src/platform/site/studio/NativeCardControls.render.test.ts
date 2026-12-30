// @vitest-environment jsdom
import {it,expect,vi,afterEach} from 'vitest';
import {createElement as h} from 'react';
import {render,screen,fireEvent,cleanup} from '@testing-library/react';
import NativeCardControls from './NativeCardControls';
import type {PageNode} from './pagetree';
import {syncUILang} from './uiStrings';
// These assertions read the Studio in English; the Studio's own default follows the owner (Arabic here).
syncUILang('en');

// The card commit needs the column alone in its row. The panel says so before the
// user fills three selects, and offers the one click that satisfies it. Moving the
// column must not throw away what they already picked: the studio re-renders this
// component with the same key (the column id), so its own state has to carry.
function column():PageNode{
 return {id:'col1',type:'column',settings:{},content:{},children:[
  {id:'h1',type:'heading',settings:{},content:{en:{text:'First'}}},
  {id:'h2',type:'heading',settings:{},content:{en:{text:'Second'}}},
  {id:'t1',type:'text',settings:{},content:{en:{html:'<p>0</p>'}}},
  {id:'t2',type:'text',settings:{},content:{en:{html:'<p>1</p>'}}},
  {id:'i1',type:'image',settings:{},content:{en:{alt:''}}},
 ]} as unknown as PageNode;
}

afterEach(()=>{cleanup()});

it('keeps the picked targets when the column moves into its own row',()=>{
 const onSoloRow=vi.fn(),onChange=vi.fn();
 const props={language:'en' as const,apiBase:'',onSoloRow,onChange};
 const {rerender}=render(h(NativeCardControls,{...props,node:column(),soloRow:false}));

 expect(screen.getByRole('status').textContent).toMatch(/alone in its row/i);
 const commit=screen.getByText('Use this column as a product card').closest('button') as HTMLButtonElement;
 expect(commit.disabled).toBe(true);

 fireEvent.change(screen.getByLabelText('Card name target'),{target:{value:'h2'}});
 fireEvent.change(screen.getByLabelText('Card price target'),{target:{value:'t2'}});
 fireEvent.change(screen.getByLabelText('Card image target'),{target:{value:'i1'}});
 fireEvent.click(screen.getByText('Put this column in its own row'));
 expect(onSoloRow).toHaveBeenCalledTimes(1);

 // The studio moves the column and re-renders with the same id and a new node object.
 rerender(h(NativeCardControls,{...props,node:column(),soloRow:true}));
 expect((screen.getByLabelText('Card name target') as HTMLSelectElement).value).toBe('h2');
 expect((screen.getByLabelText('Card price target') as HTMLSelectElement).value).toBe('t2');
 expect((screen.getByLabelText('Card image target') as HTMLSelectElement).value).toBe('i1');

 const ready=screen.getByText('Use this column as a product card').closest('button') as HTMLButtonElement;
 expect(ready.disabled).toBe(false);
 fireEvent.click(ready);
 expect(onChange).toHaveBeenCalledWith(expect.objectContaining({module:'inventory',source:'website_cards',targets:{name:'h2',price:'t2',image:'i1'}}));
});

// One move, not three: an author who placed a card should not have to know that the
// binding lives on the column, pick three targets by hand, and only then find the
// product picker. The first button does all of it.
it('connects the card and opens the product picker in one click',async()=>{
 const fetchMock=vi.fn(async(path:string)=>path.endsWith('/choices')
  ? {ok:true,json:async()=>({products:{items:[{id:'p1',name:'Kettle',price:'120'}]}})}
  : {ok:true,json:async()=>({value:{products:['p1']}})});
 vi.stubGlobal('fetch',fetchMock);
 const onChange=vi.fn();
 render(h(NativeCardControls,{language:'en' as const,apiBase:'',node:column(),soloRow:true,onSoloRow:vi.fn(),onChange}));
 // The panel is Arabic-first by design, so the label is the Arabic one.
 const connect=screen.getByText('كرّر من الكتالوج').closest('button') as HTMLButtonElement;
 expect(connect.disabled).toBe(false);
 fireEvent.click(connect);
 expect(onChange).toHaveBeenCalledWith({module:'inventory',source:'website_cards',limit:3,targets:{name:'h1',price:'t1',image:'i1'}});
 await vi.waitFor(()=>expect(fetchMock).toHaveBeenCalledTimes(2),10_000);
 expect(fetchMock.mock.calls.map(c=>c[0])).toEqual(['/site/module-settings/inventory/cards','/site/module-settings/inventory/choices']);
 vi.unstubAllGlobals();
});
