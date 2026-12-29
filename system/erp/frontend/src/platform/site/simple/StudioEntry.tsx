import {lazy,Suspense,useEffect,useMemo,useState} from 'react';
import PreviewSession from '../studio/PreviewSession';
import type {PreviewConfig} from '../studio/previewConfig';
import {ssoWorkspace} from '../studio/sitePages';
import {chooseMode,storedMode,switchMode} from './studioMode';
import {createSimpleClient,shopName,type SimpleState} from './simpleApi';
import OptInCard from './OptInCard';
import {t} from './simpleStrings';
import './menu.css';

const SimpleStudio=lazy(()=>import('./SimpleStudio'));
const SiteEditor=lazy(()=>import('./editor/SiteEditor'));

/** The ERP's website screen, for the workspace signed in here. */
function websiteScreen():string{
 const {slug}=ssoWorkspace(localStorage.getItem('mizan.tenant'),'');
 return slug?`/c/${encodeURIComponent(slug)}/website`:'/';
}

/** The Studio's front door (ADR-017 D1): asks the server whether the Simple Studio is on for this
    workspace and opens it, unless the address or the owner's last choice asks for the advanced
    Studio. Signed out, or any doubt, opens today's Studio unchanged; signing in there asks again. */
export default function StudioEntry({config}:{config:PreviewConfig}){
 const client=useMemo(()=>createSimpleClient({baseUrl:config.apiBase}),[config.apiBase]);
 const [state,setState]=useState<SimpleState|null>(null),[probed,setProbed]=useState(false);
 async function probe(){
  try{setState(await client.state())}catch{setState(null)}finally{setProbed(true)}
 }
 useEffect(()=>{void probe()},[]);
 // Neither the simple nor the advanced Studio can open a page made of sections (ADR-021): such a site has its own editor.
 if(state?.sections)return <Suspense fallback={<div className="mz-home"><div className="mz-checking" role="status">…</div></div>}><SiteEditor apiBase={config.apiBase} home={websiteScreen()}
  name={shopName(state)} initialPageId={new URLSearchParams(location.search).get('page')}/></Suspense>;
 const mode=chooseMode(location.search,storedMode(),probed?!!state?.enabled:null);
 if(mode==='checking')return <div className="mz-home"><div className="mz-checking" role="status">…</div></div>;
 if(mode==='simple'&&state)return <Suspense fallback={<div className="mz-home"><div className="mz-checking" role="status">…</div></div>}><SimpleStudio apiBase={config.apiBase} initialState={state}/></Suspense>;
 // `?simple=1` offers the workspace's own opt-in (D6) on today's Studio home.
 const offer=new URLSearchParams(location.search).get('simple')==='1'&&probed;
 // A fix opened from the Simple Studio's checklist (`view=publish`) has one way back to it.
 const fixing=new URLSearchParams(location.search).get('view')==='publish'&&!!state?.enabled;
 return <>
  <PreviewSession config={config} onSignedIn={()=>{void probe()}} onSimple={state?.enabled?()=>switchMode('simple'):undefined}
   extra={offer?<OptInCard client={client} enabled={!!state?.enabled} onOpen={()=>switchMode('simple')}/>:undefined}/>
  {fixing&&<button type="button" className="sm-return" onClick={()=>switchMode('simple')}>{t('رجوع لقايمة النشر')}</button>}
 </>;
}
