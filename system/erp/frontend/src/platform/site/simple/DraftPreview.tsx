import {useEffect,useState} from 'react';
import TreePreview, {type ThemeSpec} from '../studio/treerender';
import type {SitePagesClient} from '../studio/sitePages';
import type {PageNode} from '../studio/pagetree';
import {t} from './simpleStrings';
import type {SimplePage} from './simpleApi';

/** The page a link inside the preview opens, among the site's own pages: `/` is the home page,
    `/product/…` and `/category/…` the kit's product and category pages, anything else its slug. */
export function pageForHref(href:string,pages:Pick<SimplePage,'id'|'slug'|'is_home'|'role'|'status'>[]):string|null{
 const path=href.replace(/^https?:\/\/[^/]+/,'').replace(/^\/site\/[^/]+/,'').split(/[?#]/)[0];
 const live=pages.filter(p=>p.status!=='archived');
 if(path===''||path==='/')return (live.find(p=>p.role==='home')??live.find(p=>p.is_home)??live.find(p=>p.slug==='home'))?.id??null;
 const first=path.replace(/^\//,'').split('/')[0];
 return live.find(p=>p.slug===first)?.id??null;
}

let settingsCache:Promise<ThemeSpec|undefined>|null=null;
export function resetPreviewSettings(){settingsCache=null}

/** One saved draft drawn the way the visitor will see it, with the shop's real products
    (the signed-in data preview, POST /site/data/preview). Nothing here is public. */
export default function DraftPreview({api,pages,pageId,lang,device,onOpen}:{api:SitePagesClient;pages:SimplePage[];pageId:string|null;lang:'ar'|'en';device:'mobile'|'desktop';onOpen?:(id:string)=>void}){
 const [tree,setTree]=useState<PageNode|null>(null),[theme,setTheme]=useState<ThemeSpec|undefined>(),[note,setNote]=useState(''),[loading,setLoading]=useState(true);
 useEffect(()=>{
  let cancelled=false;setLoading(true);setNote('');
  if(!pageId){setTree(null);setLoading(false);return}
  settingsCache??=api.getSettings().then(r=>(r.resolved??r.value) as ThemeSpec).catch(()=>{settingsCache=null;return undefined});
  (async()=>{
   const [detail,settings]=await Promise.all([api.getPage(pageId),settingsCache]);
   const draft=detail.draft_tree??detail.published_tree;
   if(cancelled)return;
   setTheme(settings);
   if(!draft){setTree(null);return}
   try{const r=await api.previewData(draft,lang,device);if(!cancelled)setTree(r.tree)}
   catch{if(!cancelled){setTree(draft);setNote(t('المنتجات مش ظاهرة في المعاينة دي دلوقتي. الصفحة نفسها محفوظة.'))}}
  })().catch(()=>{if(!cancelled){setTree(null);setNote(t('مقدرناش نعرض الصفحة دي. جرّب تاني.'))}}).finally(()=>{if(!cancelled)setLoading(false)});
  return()=>{cancelled=true};
 },[pageId,lang,device]);
 return <div className={'preview-frame sm-draft '+device} aria-busy={loading} onClickCapture={e=>{const a=(e.target as HTMLElement).closest('a');if(!a)return;e.preventDefault();e.stopPropagation();const id=pageForHref(a.getAttribute('href')??'',pages);if(id&&onOpen)onOpen(id)}}>
  {note&&<p className="sm-draft-note" role="status">{note}</p>}
  {tree?<TreePreview tree={tree} lang={lang} device={device} theme={theme}/>:!loading&&<p className="sm-draft-note">{note||t('الصفحة دي لسه فاضية.')}</p>}
 </div>;
}
