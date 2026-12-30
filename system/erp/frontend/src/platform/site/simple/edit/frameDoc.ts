// The drawn page inside the editor's frame: the server's visitor render (POST /site/simple/preview)
// in a sandboxed frame without scripts. These helpers run from the Studio on that document: they
// read what a tap landed on, mark what can be changed and outline the chosen section. Nothing
// here changes the page itself; only the editor's own marks are added, and only to this copy.
import {escapeHtml,type Target} from './editModel';

const ACCENT='#0F766E';

export const EDIT_CSS=`
[data-mzx]{cursor:pointer}
[data-mzx]:hover{outline:2px dashed ${ACCENT};outline-offset:3px;border-radius:4px}
[data-mzx=product]:hover{outline-offset:-2px}
.mzx-sel{outline:3px solid ${ACCENT}!important;outline-offset:-3px;position:relative}
.mzx-tag{position:absolute;top:0;inset-inline-start:0;z-index:30;background:${ACCENT};color:#fff;font:700 12px/1.7 'IBM Plex Sans Arabic',system-ui,sans-serif;padding:2px 10px;border-end-end-radius:8px;pointer-events:none}
.mzx-sel-top{outline:none!important;box-shadow:inset 3px 3px 0 ${ACCENT},inset -3px 0 0 ${ACCENT}}
.mzx-sel-mid{outline:none!important;box-shadow:inset 3px 0 0 ${ACCENT},inset -3px 0 0 ${ACCENT}}
.mzx-sel-end{outline:none!important;box-shadow:inset 3px -3px 0 ${ACCENT},inset -3px 0 0 ${ACCENT}}
.mzx-add{display:flex;align-items:center;justify-content:center;margin:6px 0;position:relative}
.mzx-add::before{content:'';position:absolute;inset-inline:12px;top:50%;border-top:2px dashed rgba(15,118,110,.45)}
.mzx-add button{position:relative;font:700 14px/1 'IBM Plex Sans Arabic',system-ui,sans-serif;color:${ACCENT};background:#fff;border:2px solid ${ACCENT};border-radius:999px;padding:12px 20px;min-height:44px;cursor:pointer}
.mzx-starter{outline:2px dashed #C98A1B!important;outline-offset:2px;position:relative}
.mzx-starter-tag{position:absolute;top:4px;inset-inline-end:4px;z-index:29;background:#FBEFD5;color:#8a5c0e;font:700 12px/1.6 'IBM Plex Sans Arabic',system-ui,sans-serif;padding:2px 10px;border-radius:999px;pointer-events:none;box-shadow:0 1px 3px rgba(0,0,0,.15)}
.mzx-flash{animation:mzx-flash .6s ease-out}
@keyframes mzx-flash{from{box-shadow:inset 0 0 0 999px rgba(15,118,110,.14)}to{box-shadow:none}}
@media (prefers-reduced-motion:reduce){.mzx-flash{animation:none}}
`;

/** The drawn node ids from an element outwards (innermost first). */
export function tapChain(el:Element|null):string[]{
 const out:string[]=[];
 for(let n:Element|null=el;n;n=n.parentElement){
  if(n.classList?.contains('mz-node')&&n.id)out.push(n.id);
 }
 return out;
}

/** The row of an icon list a tap landed on. */
export function iconRow(el:Element|null):number|null{
 const li=el?.closest?.('li');
 const list=li?.parentElement;
 if(!li||!list||!list.classList.contains('mz-icon-list'))return null;
 return Array.prototype.indexOf.call(list.children,li);
}

/** A tap on the site's header or footer: those belong to every page, not this one. */
export function inChrome(el:Element|null):boolean{
 return !!el?.closest?.('.mz-site-header,.mz-site-footer,header,footer');
}

export function linkOf(el:Element|null):string|null{
 const a=el?.closest?.('a');
 return a?a.getAttribute('href'):null;
}

/** Marks every element a tap can change, so it shows the editing outline on hover. */
export function markEditable(doc:Document,kindOf:(id:string)=>Target['kind']|null){
 doc.querySelectorAll('[data-mzx]').forEach(e=>e.removeAttribute('data-mzx'));
 doc.querySelectorAll('.mz-node[id]').forEach(e=>{
  const k=kindOf(e.id);
  if(k&&k!=='none'&&k!=='data')e.setAttribute('data-mzx',k);
 });
}

export function injectStyle(doc:Document){
 if(doc.getElementById('mzx-style'))return;
 const style=doc.createElement('style');
 style.id='mzx-style';
 style.textContent=EDIT_CSS;
 (doc.head??doc.documentElement).appendChild(style);
}

/** Outlines one section (its rows) and names it. */
export function markSection(doc:Document,ids:string|string[]|null,label:string,flash=false){
 doc.querySelectorAll('.mzx-sel').forEach(e=>e.classList.remove('mzx-sel','mzx-flash','mzx-sel-top','mzx-sel-mid','mzx-sel-end'));
 doc.querySelectorAll('.mzx-tag').forEach(e=>e.remove());
 const list=ids===null?[]:Array.isArray(ids)?ids:[ids];
 const els=list.map(id=>doc.getElementById(id)).filter((e):e is HTMLElement=>!!e);
 if(!els.length)return null;
 els.forEach((el,i)=>{
  el.classList.add('mzx-sel');
  // A section of several rows is outlined as one box.
  if(els.length>1)el.classList.add(i===0?'mzx-sel-top':i===els.length-1?'mzx-sel-end':'mzx-sel-mid');
  if(flash){void el.offsetWidth;el.classList.add('mzx-flash')}
 });
 const tag=doc.createElement('span');
 tag.className='mzx-tag';
 tag.textContent=label;
 els[0].appendChild(tag);
 return els[0];
}

/** Whether the page on screen has its rows in the tree's order already. A row with nothing to show isn't drawn. */
export function drawnInOrder(el:Element,ids:string[]){
 const at=Array.from(el.parentElement?.children??[]).map(c=>ids.indexOf(c.id)).filter(i=>i>=0);
 return at.every((n,i)=>i===0||n>at[i-1]!);
}

/** The gentle «ده كلام مثال» mark on starter content (the editor's own, never published). */
export function markStarter(doc:Document,marks:[string,string][]){
 doc.querySelectorAll('.mzx-starter').forEach(e=>e.classList.remove('mzx-starter'));
 doc.querySelectorAll('.mzx-starter-tag').forEach(e=>e.remove());
 for(const [id,label] of marks){
  const el=doc.getElementById(id);
  if(!el)continue;
  el.classList.add('mzx-starter');
  const tag=doc.createElement('span');
  tag.className='mzx-starter-tag';
  tag.textContent=label;
  el.appendChild(tag);
 }
}

/** «+ أضف قسم هنا» after one section, inside the page (the editor's own mark, never published). */
export function markAddHere(doc:Document,afterId:string|null,label:string){
 doc.querySelectorAll('.mzx-add').forEach(e=>e.remove());
 if(!afterId)return null;
 const el=doc.getElementById(afterId);
 if(!el||!el.parentElement)return null;
 const add=doc.createElement('div');
 add.className='mzx-add';
 add.setAttribute('data-mzx-add','1');
 const button=doc.createElement('button');
 button.type='button';
 button.textContent=label;
 add.appendChild(button);
 el.after(add);
 return add;
}

/** Shows what the owner types at once, before the server draws the page again. */
export function patchText(doc:Document,id:string,type:string,field:string,typed:string){
 const el=doc.getElementById(id);
 if(!el)return;
 if(type==='heading'){
  const target=el.querySelector('.mz-heading a.mz-link-plain')??el.querySelector('.mz-heading');
  if(target)target.textContent=typed;
 }else if(type==='text'){
  const target=el.querySelector('.mz-text');
  if(target)target.innerHTML=typed.split('\n').filter(l=>l.trim()).map(l=>'<p>'+escapeHtml(l)+'</p>').join('');
 }else if(type==='button'){
  const target=el.querySelector('.mz-button');
  if(target)target.textContent=typed;
 }else if(field==='title'){
  const target=el.querySelector('.mz-form-title,.mz-cart-title');
  if(target)target.textContent=typed;
 }
}

export function patchIcon(doc:Document,id:string,index:number,typed:string){
 const li=doc.getElementById(id)?.querySelectorAll('.mz-icon-list>li')[index];
 const span=li?.querySelector('span:last-child');
 if(span)span.textContent=typed;
}

/** Where each section sits on the page, in the frame's own coordinates. */
export function sectionBoxes(doc:Document,ids:string[]):{id:string;top:number;bottom:number}[]{
 return ids.map(id=>{
  const r=doc.getElementById(id)?.getBoundingClientRect();
  return {id,top:r?.top??0,bottom:r?.bottom??0};
 });
}

/** The gap a dragged section would drop into, from the pointer's height on the page. */
export function dropIndex(boxes:{top:number;bottom:number}[],y:number):number{
 for(let i=0;i<boxes.length;i++)if(y<(boxes[i].top+boxes[i].bottom)/2)return i;
 return boxes.length;
}
