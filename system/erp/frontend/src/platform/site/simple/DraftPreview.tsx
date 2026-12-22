import {useEffect,useRef,useState} from 'react';
import {t} from './simpleStrings';
import type {SimpleClient,SimplePage} from './simpleApi';

/** The page a link inside the preview opens, among the site's own pages: `/` is the home page,
    `/product/…` and `/category/…` the kit's product and category pages, anything else its slug. */
export function pageForHref(href:string,pages:Pick<SimplePage,'id'|'slug'|'is_home'|'role'|'status'>[]):string|null{
 const path=href.replace(/^https?:\/\/[^/]+/,'').replace(/^\/site\/[^/]+/,'').split(/[?#]/)[0];
 const live=pages.filter(p=>p.status!=='archived');
 if(path===''||path==='/')return (live.find(p=>p.is_home)??live.find(p=>p.role==='home')??live.find(p=>p.slug==='home'))?.id??null;
 const first=decodeURIComponent(path.replace(/^\//,'').split('/')[0]);
 return live.find(p=>p.slug===first)?.id??null;
}

/** Kept for callers that reset cached settings after a build; the server preview reads them fresh. */
export function resetPreviewSettings(){}

/**
 * One saved page as a visitor will get it: the server renders the draft (or the published page
 * when there is no draft) with the shop's real products and the site's own styles
 * (POST /site/simple/preview), and it is shown in a sandboxed frame. Links inside move between
 * the site's pages; forms and scripts cannot run. Nothing here is public.
 */
export default function DraftPreview({client,pages,pageId,lang,device,onOpen}:{client:SimpleClient;pages:SimplePage[];pageId:string|null;lang:'ar'|'en';device:'mobile'|'desktop';onOpen?:(id:string)=>void}){
 const [html,setHtml]=useState(''),[note,setNote]=useState(''),[loading,setLoading]=useState(true),[height,setHeight]=useState(600);
 const frame=useRef<HTMLIFrameElement|null>(null);
 const pagesRef=useRef(pages);pagesRef.current=pages;
 const openRef=useRef(onOpen);openRef.current=onOpen;
 useEffect(()=>{
  let cancelled=false;setLoading(true);setNote('');
  if(!pageId){setHtml('');setLoading(false);return}
  client.pagePreview(pageId,lang,device).then(r=>{if(cancelled)return;setHtml(r.html);if(!r.html)setNote(t('الصفحة دي لسه فاضية.'))})
   .catch(()=>{if(!cancelled){setHtml('');setNote(t('مقدرناش نعرض الصفحة دي. جرّب تاني.'))}})
   .finally(()=>{if(!cancelled)setLoading(false)});
  return()=>{cancelled=true};
 },[pageId,lang,device]);
 function wire(){
  const doc=frame.current?.contentDocument;
  if(!doc)return;
  const measure=()=>setHeight(Math.max(400,doc.documentElement.scrollHeight));
  measure();
  doc.querySelectorAll('img').forEach(img=>img.addEventListener('load',measure));
  doc.addEventListener('click',e=>{
   const a=(e.target as Element|null)?.closest?.('a');
   if(!a)return;
   e.preventDefault();
   const id=pageForHref(a.getAttribute('href')??'',pagesRef.current);
   if(id&&openRef.current)openRef.current(id);
  },true);
  doc.addEventListener('submit',e=>e.preventDefault(),true);
 }
 return <div className={'sm-draft '+device} aria-busy={loading}>
  {note&&<p className="sm-draft-note" role="status">{note}</p>}
  {html&&<iframe ref={frame} title={t('معاينة الصفحة')} className="sm-draft-frame" sandbox="allow-same-origin" srcDoc={html} onLoad={wire} style={{height}}/>}
  {loading&&!html&&<p className="sm-draft-note">…</p>}
 </div>;
}
