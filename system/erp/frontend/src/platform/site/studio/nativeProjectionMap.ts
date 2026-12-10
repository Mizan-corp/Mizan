import type {PageNode} from './pagetree';
import {validResolvedTree,repeatCardSchema,repeatCategorySchema} from './nativeBindings';
/** Selection-only map built after exact render-copy validation. Never changes stored IDs. */
export function nativeProjectionMap(source:PageNode,resolved:PageNode,lang:'en'|'ar'):Record<string,string>{
 if(!validResolvedTree(source,resolved,lang))return {};
 const result:Record<string,string>={};
 const visit=(a:PageNode,b:PageNode)=>{
  result[b.id]=a.id;
  const ac=a.children??[],bc=b.children??[];let index=0;
  for(const child of ac){
   const plan=child.card?.content[lang];
   if(plan){for(const copy of bc){result[copy.id]=child.id;let cursor=0;for(const target of child.children??[]){const actual=copy.children?.[cursor];if(!actual)continue;if((target.id===plan.targets.price||target.id===plan.targets.image)&&actual.type!==target.type)continue;visit(target,actual);cursor++}}return;}
   // A card repeat and a category repeat expand the same way: the row holds one column per
   // record, and each copy's children are the template's children in kind. Both schemas map
   // through here, so a click inside any expanded card resolves to the template node instead
   // of dying on an id the tree never had.
   if((child.repeat?.schema===repeatCardSchema||child.repeat?.schema===repeatCategorySchema)&&child.repeat.content[lang]){
    while(index<bc.length&&bc[index].id!==ac[ac.indexOf(child)+1]?.id){
     const copy=bc[index++];result[copy.id]=child.id;
     for(const target of child.children??[]){const actual=(copy.children??[]).find(n=>n.type===target.type);if(actual)visit(target,actual);}
    }
    continue;
   }
   if(child.repeat?.content[lang]){while(index<bc.length&&bc[index].id!==ac[ac.indexOf(child)+1]?.id){visit(child,bc[index++]);}continue;}
   // A row that holds a repeated card is split by the server into sibling rows with ids of
   // their own, one row per line of cards. Each of those rows still holds copies of the
   // authored row's template column, so map every one of them back to the authored row.
   if(child.type==='columns'&&(child.children??[]).some(c=>c.repeat&&(c.repeat.schema===repeatCardSchema||c.repeat.schema===repeatCategorySchema)&&!!c.repeat.content[lang])){
    while(index<bc.length&&bc[index].id!==ac[ac.indexOf(child)+1]?.id)visit(child,bc[index++]);
    continue;
   }
   if(bc[index]?.id===child.id)visit(child,bc[index++]);
  }
 };
 visit(source,resolved);return result;
}

/** Card columns that carry a plan for this language but produced no rendered copy.
 *
 * A connected card with nothing to show renders as its sample content, which reads as a
 * broken block next to real cards. The canvas names those columns and what they wait for,
 * instead of leaving the author to guess. Selection-only; nothing here changes the tree. */
export function emptyCardColumns(source:PageNode,resolved:PageNode,lang:'en'|'ar'):string[]{
 const map=nativeProjectionMap(source,resolved,lang);
 const rendered=new Set(Object.values(map));
 const out:string[]=[];
 const walk=(n:PageNode)=>{
  for(const child of n.children??[]){
   if(child.card?.content[lang]&&!rendered.has(child.id))out.push(child.id);
   walk(child);
  }
 };
 walk(source);
 return out;
}
