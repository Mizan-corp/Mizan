// Starter content left on a page (ADR-017 Phase 4): the Studio's sample sculpture in a hero, the
// page's own title printed on the home page («الرئيسية»), the presets' placeholder lines ("Your
// own words go here") and the example lines a gallery section starts with. The editor marks each
// one «ده كلام مثال» / «ده صورة مثال» and offers one tap to replace or remove it.
import type {PageNode} from '../../studio/pagetree';
import {createPreset,type PresetKind} from '../../studio/nativePresets';
import {blockCatalog} from '../../studio/library/blocks/catalog';
import {plainFromHtml,sections,walk,type Lang} from './editModel';

export type StarterKind='image'|'text'|'title';

function norm(s:string):string{return s.replace(/\s+/g,' ').trim().toLowerCase()}

let presetLines:Set<string>|null=null;
/** The placeholder lines the Studio's blocks start with. Only English-only blocks count: a block
    that starts in both languages (a form, a cart, the kit's contact copy) is product copy. */
export function presetStarterLines():Set<string>{
 if(presetLines)return presetLines;
 const out=new Set<string>();
 const root:PageNode={id:'n_starterroot0001',type:'section',settings:{},content:{},children:[]};
 for(const {id} of blockCatalog){
  let block:PageNode;
  try{block=createPreset(root,id as PresetKind)}catch{continue}
  for(const n of walk(block)){
   const langs=Object.keys(n.content??{});
   if(langs.length!==1||langs[0]!=='en')continue;
   const c=n.content.en as Record<string,unknown>;
   const value=n.type==='heading'?c.text:n.type==='text'?c.html:null;
   if(typeof value!=='string')continue;
   const plain=norm(n.type==='text'?plainFromHtml(value.replace(/<\/?(ul|ol|li)[^>]*>/gi,'\n')):value);
   if(plain.length>=4)out.add(plain);
  }
 }
 presetLines=out;
 return out;
}

/** Whether a picture is the Studio's decorative sample (art, no photo of the shop's own). */
export function sampleArt(n:PageNode):boolean{
 if(n.type!=='image')return false;
 const src=Object.values(n.content??{}).some(c=>typeof (c as Record<string,unknown>)?.src==='string'&&!!(c as Record<string,unknown>).src);
 const art=Object.values(n.settings??{}).some(s=>typeof (s as Record<string,unknown>)?.art==='string'&&(s as Record<string,unknown>).art!=='none');
 return art&&!src;
}

function texts(n:PageNode):string[]{
 const out:string[]=[];
 for(const c of Object.values(n.content??{})){
  const v=n.type==='heading'?(c as Record<string,unknown>)?.text:n.type==='text'?(c as Record<string,unknown>)?.html:null;
  if(typeof v==='string'&&v.trim())out.push(norm(n.type==='text'?plainFromHtml(v.replace(/<\/?(ul|ol|li)[^>]*>/gi,'\n')):v));
 }
 return out;
}

/** Every starter node on a page, by id. `home`: this page is the site's home, where the page's
    own title printed as a heading tells the visitor nothing. */
export function starterNodes(tree:PageNode|null|undefined,ctx:{home:boolean;titles:Partial<Record<Lang,string>>;lines:Iterable<string>}):Map<string,StarterKind>{
 const out=new Map<string,StarterKind>();
 if(!tree)return out;
 const lines=new Set([...presetStarterLines(),...[...ctx.lines].map(norm)]);
 const titles=new Set([...Object.values(ctx.titles).filter((v):v is string=>!!v).map(norm),'الرئيسية','home']);
 for(const n of walk(tree)){
  if(n.bindings||n.card||n.repeat)continue;
  if(sampleArt(n)){out.set(n.id,'image');continue}
  if(n.type!=='heading'&&n.type!=='text')continue;
  const said=texts(n);
  if(!said.length)continue;
  if(ctx.home&&n.type==='heading'&&said.every(s=>titles.has(s))){out.set(n.id,'title');continue}
  if(said.some(s=>lines.has(s)))out.set(n.id,'text');
 }
 // Inside product cards (a card template's sample name and price) nothing is starter content.
 for(const n of walk(tree))if(n.card)for(const c of walk(n))out.delete(c.id);
 return out;
}

/**
 * Takes one node off the page. A column, card or row it leaves empty goes too, so no blank box
 * stays behind; a row that loses one of several columns keeps the rest. The page keeps at least
 * one section: taking the last one away answers the tree unchanged.
 */
export function removeNode(tree:PageNode,id:string):PageNode{
 const next=structuredClone(tree);
 const path:PageNode[]=[];
 const find=(n:PageNode):boolean=>{
  if(n.id===id){path.push(n);return true}
  for(const c of n.children??[])if(find(c)){path.push(n);return true}
  return false;
 };
 if(!find(next)||path.length<2)return tree;
 // path: [node, parent, grandparent, …, root]
 let i=0;
 while(i+1<path.length){
  const child=path[i],parent=path[i+1];
  const isRoot=i+1===path.length-1;
  const kids=(parent.children??[]).filter(c=>c.id!==child.id);
  if(isRoot&&kids.length===0)return tree;
  parent.children=kids;
  if(parent.type==='columns'&&kids.length>0){
   const desk=parent.settings?.desktop as Record<string,unknown>|undefined;
   if(desk&&typeof desk.columns==='number'&&desk.columns>kids.length)parent.settings={...parent.settings,desktop:{...desk,columns:kids.length} as never};
  }
  if(kids.length>0||isRoot)break;
  i++;
 }
 return next;
}

/** Whether taking a node off would empty the page (it is in the page's only section, alone). */
export function lastOnPage(tree:PageNode,id:string):boolean{
 return removeNode(tree,id)===tree&&sections(tree).length<=1;
}

/** A photo for a sample picture: the photo in every language, its words from the product, and the
    sample art setting gone. */
export function photoForSample(tree:PageNode,id:string,src:string,alt:Partial<Record<Lang,string>>):PageNode{
 const next=structuredClone(tree);
 const n=walk(next).find(x=>x.id===id);
 if(!n)return tree;
 const langs=new Set<Lang>(['ar','en'].filter(l=>l in (n.content??{})||alt[l as Lang]) as Lang[]);
 if(!langs.size)langs.add('ar');
 const content={...n.content};
 for(const l of langs)content[l]={...(content[l]??{}),src,...(alt[l]?{alt:alt[l]!.slice(0,500)}:{})};
 n.content=content;
 const settings:PageNode['settings']={};
 for(const [device,values] of Object.entries(n.settings??{})){const v={...values};delete v.art;settings[device]=v}
 n.settings=settings;
 return next;
}
