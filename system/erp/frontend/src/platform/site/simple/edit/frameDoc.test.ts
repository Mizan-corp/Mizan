// @vitest-environment jsdom
import {describe,it,expect,beforeEach} from 'vitest';
import {drawnInOrder,dropIndex,iconRow,inChrome,injectStyle,linkOf,markEditable,markSection,patchIcon,patchText,tapChain} from './frameDoc';

// The shape render.py draws: every node is <div id=… class="mz-node …"> around its own markup.
const PAGE=`<header class="mz-site-header"><a href="/shop">المتجر</a></header>
<div id="n_root" class="mz-node"><section class="mz-section">
 <div id="n_row1" class="mz-node"><div class="mz-columns"><div id="n_col1" class="mz-node">
  <div id="n_head" class="mz-node"><h1 class="mz-heading" dir="auto">قديم</h1></div>
  <div id="n_text" class="mz-node"><div class="mz-text"><p>سطر</p></div></div>
  <div id="n_btn" class="mz-node"><a class="mz-button mz-button-primary" href="/shop">تسوّق</a></div>
 </div></div></div>
 <div id="n_row2" class="mz-node"><div class="mz-columns"><div id="n_col2" class="mz-node">
  <div id="n_list" class="mz-node"><ul class="mz-icon-list"><li><svg></svg><span>أ</span></li><li><svg></svg><span>ب</span></li></ul></div>
 </div></div></div>
</section></div><footer class="mz-site-footer">x</footer>`;

beforeEach(()=>{document.head.innerHTML='';document.body.innerHTML=PAGE});

describe('the drawn page',()=>{
 it('reads a tap as the node ids from the element outwards',()=>{
  const h1=document.querySelector('h1')!;
  expect(tapChain(h1)).toEqual(['n_head','n_col1','n_row1','n_root']);
  expect(iconRow(document.querySelectorAll('.mz-icon-list li')[1].querySelector('span'))).toBe(1);
  expect(iconRow(h1)).toBe(null);
  expect(inChrome(document.querySelector('header a'))).toBe(true);
  expect(inChrome(h1)).toBe(false);
  expect(linkOf(document.querySelector('.mz-button'))).toBe('/shop');
 });
 it('marks what can change, outlines one section and names it',()=>{
  injectStyle(document);injectStyle(document);
  expect(document.querySelectorAll('#mzx-style').length).toBe(1);
  markEditable(document,id=>id==='n_head'?'text':id==='n_root'?'none':null);
  expect(document.querySelectorAll('[data-mzx]').length).toBe(1);
  expect(document.getElementById('n_head')!.getAttribute('data-mzx')).toBe('text');
  markSection(document,'n_row2','قائمة');
  expect(document.getElementById('n_row2')!.classList.contains('mzx-sel')).toBe(true);
  expect(document.querySelector('.mzx-tag')!.textContent).toBe('قائمة');
  markSection(document,'n_row1','بانر');
  expect(document.querySelectorAll('.mzx-sel').length).toBe(1);
  expect(document.querySelectorAll('.mzx-tag').length).toBe(1);
  markSection(document,null,'');
  expect(document.querySelectorAll('.mzx-sel,.mzx-tag').length).toBe(0);
 });
 it('knows a page drawn in the new order from one still in the old, past a row with nothing to show',()=>{
  const el=document.getElementById('n_row2')!;
  expect(drawnInOrder(el,['n_row1','n_empty','n_row2'])).toBe(true);
  expect(drawnInOrder(el,['n_row2','n_empty','n_row1'])).toBe(false);
 });
 it('shows the typed words at once',()=>{
  patchText(document,'n_head','heading','text','جديد');
  expect(document.querySelector('h1')!.textContent).toBe('جديد');
  patchText(document,'n_text','text','html','سطر <1>\nسطر 2');
  expect(document.querySelector('.mz-text')!.innerHTML).toBe('<p>سطر &lt;1&gt;</p><p>سطر 2</p>');
  patchText(document,'n_btn','button','label','اطلب');
  expect(document.querySelector('.mz-button')!.textContent).toBe('اطلب');
  patchIcon(document,'n_list',1,'Second');
  expect(document.querySelectorAll('.mz-icon-list span')[1].textContent).toBe('Second');
 });
 it('drops a dragged section into the gap under the pointer',()=>{
  const boxes=[{top:0,bottom:100},{top:100,bottom:300},{top:300,bottom:340}];
  expect(dropIndex(boxes,10)).toBe(0);
  expect(dropIndex(boxes,120)).toBe(1);
  expect(dropIndex(boxes,250)).toBe(2);
  expect(dropIndex(boxes,400)).toBe(3);
 });
});
