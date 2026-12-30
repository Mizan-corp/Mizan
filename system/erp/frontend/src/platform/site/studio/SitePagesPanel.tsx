import {useEffect,useState} from 'react';
import {t} from './uiStrings';
import NewPage from './NewPageForm';
import PageActions from './PageActions';
import type {PageDetail,PageSummary,SitePagesClient} from './sitePages';

/** The workspace's pages: open, create, rename, archive and reopen. One list for both
    places the studio shows it (the home and the editor's Pages panel), so a page is
    managed the same way wherever it is found. Archived pages stay in the list, marked,
    read-only for editing and reopenable - archive never deletes anything. */
export default function SitePagesPanel({api,currentId='',lang,busy=false,query='',openCreate=0,onOpen,onChanged,onNotice,onRenamed}:{
 api:SitePagesClient;currentId?:string;lang:'en'|'ar';busy?:boolean;query?:string;openCreate?:number;
 onOpen:(id:string)=>void;onChanged?:(items:PageSummary[])=>void;onNotice?:(message:string)=>void;onRenamed?:(page:PageDetail)=>void;
}){
 const [pages,setPages]=useState<PageSummary[]>([]),[loading,setLoading]=useState(true),[error,setError]=useState('');
 const [refresh,setRefresh]=useState(0),[creating,setCreating]=useState(false);
 useEffect(()=>{
  let cancelled=false;setLoading(true);setError('');
  api.listPages()
   .then(result=>{if(!cancelled){setPages(result.items);onChanged?.(result.items)}})
   .catch(()=>{if(!cancelled)setError(t('مقدرناش نحمّل الصفحات. مفيش حاجة اتغيرت. حاول تاني.'))})
   .finally(()=>{if(!cancelled)setLoading(false)});
  return()=>{cancelled=true};
 },[refresh]);
 useEffect(()=>{if(openCreate)setCreating(true)},[openCreate]);
 const term=query.trim().toLowerCase();
 const nameOf=(p:PageSummary)=>p.titles[lang]??p.titles.en??p.titles.ar??Object.values(p.titles)[0]??p.slug;
 const visible=pages
  .filter(p=>`${nameOf(p)} ${p.slug}`.toLowerCase().includes(term))
  .sort((a,b)=>(a.status==='archived'?1:0)-(b.status==='archived'?1:0));
 const reload=()=>setRefresh(n=>n+1);
 const created=(page:PageDetail)=>{setCreating(false);reload();onOpen(page.id)};
 if(creating)return <NewPage api={api} onCreated={created} onCancel={()=>setCreating(false)}/>;
 return <div className="pages-manager">
  <div className="explorer-heading">
   <p className="library-note">{t('صفحات مساحة العمل دي. فتح صفحة مش بينشرها أبدًا.')}</p>
   <div className="pages-manager-tools">
    <button type="button" className="entry-primary" disabled={loading} onClick={()=>setCreating(true)}>{t('صفحة جديدة')}</button>
    <button type="button" disabled={loading} onClick={reload}>{t('حدّث الصفحات')}</button>
   </div>
  </div>
  {loading?<p role="status">{t('بنحمّل الصفحات…')}</p>
   :error?<div role="alert">{error}<button type="button" onClick={reload}>{t('حاول تاني')}</button></div>
   :!visible.length?<p className="library-note">{term?t('مفيش صفحة بالاسم ده.'):t('لسه مفيش صفحات. ابدأ بأول صفحة ليك من زرار «صفحة جديدة».')}</p>
   :<ul className="explorer-pages">{visible.map(p=><li key={p.id} className={p.id===currentId?'current':''}>
    <button type="button" className="explorer-page" disabled={busy||p.status==='archived'} aria-current={p.id===currentId?'page':undefined} onClick={()=>onOpen(p.id)}>
     <span className="explorer-page-icon" aria-hidden="true">▤</span>
     <span><b>{nameOf(p)}</b><small dir="ltr">/{p.slug}</small></span>
     <span className={`mz-status ${p.status==='published'?'pub':'draft'}`}>{p.status==='published'?t('منشورة'):p.status==='draft'?t('مسودة'):t('مؤرشفة')}{p.id===currentId?t(' · مفتوحة'):''}</span>
    </button>
    <PageActions api={api} page={p} onChanged={reload} onNotice={onNotice} onRenamed={detail=>{onRenamed?.(detail);reload()}}/>
   </li>)}</ul>}
  {!loading&&!error&&visible.length>0&&!pages.some(p=>p.is_home)&&<p className="library-note" role="status">{t('مفيش صفحة متعينة تكون الصفحة الرئيسية، فعنوان الموقع نفسه مش هيفتح صفحة لحد ما تحدد واحدة من أزرار «اجعلها الصفحة الرئيسية».')}</p>}
  <p className="library-note">{t('الصفحات المؤرشفة بتفضل في القائمة بكل بياناتها، ومش بتتعرض للزوار ومش بتتفتح للتحرير لحد ما ترجّعها.')}</p>
 </div>;
}
