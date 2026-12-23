import type {PageNode} from './pagetree';

/** A page is created from a title per language plus its address. Both languages are
    optional on their own, one of them is required: a page with titles in Arabic and
    English is served in both, and the public page's language switch follows those
    titles (render_document's `languages`). */
export type NewPageInput = {titles:{ar?:string;en?:string};slug:string};
export type NewPagePayload = {slug:string;titles:Record<string,string>;tree:PageNode};

const LANGUAGES = ['ar','en'] as const;
const SLUG = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;

/** `band`: the page opens with the title band (ADR-020) instead of the card holding its name. The
    Studio's «صفحة جديدة» asks for it; the plain shape stays for callers that build on the
    heading (tests, kits). */
export function newPagePayload(input:NewPageInput,{band=false}:{band?:boolean}={}):NewPagePayload{
 const slug=(input.slug??'').trim();
 const titles:Record<string,string>={};
 for(const language of LANGUAGES){
  const title=(input.titles?.[language]??'').trim();
  if(!title)continue;
  if(title.length>120)throw Error('Use a page title between 1 and 120 characters.');
  titles[language]=title;
 }
 if(!Object.keys(titles).length)throw Error('Give the page a title in Arabic or English.');
 if(!SLUG.test(slug)||slug.length>80)throw Error('Use up to 80 lowercase letters, numbers and single hyphens for the page address.');
 const id=()=>`n_${crypto.randomUUID().replace(/-/g,'').slice(0,16)}`;
 const node=(type:string,children?:PageNode[]):PageNode=>({id:id(),type,settings:{},content:{},...(children?{children}:{})});
 if(band){
  // The band carries no title of its own, so it prints the page title in each language and
  // follows a rename. Rule zero: the body below arrives as the finished card, ready for content.
  const top=node('column',[node('page_band')]);
  top.settings={desktop:{padding:'none'}};
  const card=node('column',[]);
  card.settings={desktop:{padding:'l',background:'card',rounded:true,shadow:'m'}};
  return {slug,titles,tree:node('section',[node('columns',[top]),node('columns',[card])])};
 }
 const heading=node('heading');
 heading.settings={desktop:{level:1}};
 heading.content=Object.fromEntries(Object.entries(titles).map(([language,title])=>[language,{text:title}]));
 // Rule zero: a new page starts as a finished surface, not a bare column. The
 // card is the default a page body gets; the author can clear it, and pages
 // that already exist keep whatever they were saved with.
 const body=node('column',[heading]);
 body.settings={desktop:{padding:'l',background:'card',rounded:true,shadow:'m'}};
 return {slug,titles,tree:node('section',[node('columns',[body])])};
}
