// In-page confirmation for destructive or discarding actions.
//
// Native window.confirm cannot be styled, reads differently on every browser,
// and cannot be driven by anything that is not a human clicking a system dialog
// (automation harnesses dismiss it), which made the home-page control the one
// action in the Studio that could not be reached. This renders the same question
// inside the page, with the same keyboard behaviour: Escape cancels, Enter accepts,
// and focus starts on the safe action.
import {useEffect,useState} from 'react';
import {createRoot} from 'react-dom/client';
import {t} from './uiStrings';

export type ConfirmOptions={confirmLabel?:string;cancelLabel?:string;title?:string;danger?:boolean};
type Pending={message:string;options:ConfirmOptions;resolve:(ok:boolean)=>void};

const pending:Pending[]=[];
let pull:()=>void=()=>{};
let mounted=false;

function mountHost(){
  if(mounted)return;
  mounted=true;
  const host=document.createElement('div');
  host.setAttribute('data-mz-confirm-host','');
  document.body.appendChild(host);
  createRoot(host).render(<ConfirmHost/>);
}

/** Ask the user to confirm, inside the page, and resolve true when they accept. */
export function confirmAction(message:string,options:ConfirmOptions={}):Promise<boolean>{
  mountHost();
  return new Promise(resolve=>{pending.push({message,options,resolve});pull();});
}

export function ConfirmHost(){
  const [current,setCurrent]=useState<Pending|null>(null);
  useEffect(()=>{
    pull=()=>setCurrent(open=>open??(pending.shift()??null));
    pull();
    return()=>{pull=()=>{};};
  },[]);
  function answer(ok:boolean){
    setCurrent(open=>{open?.resolve(ok);return null;});
    queueMicrotask(()=>pull());
  }
  useEffect(()=>{
    if(!current)return;
    const onKey=(e:KeyboardEvent)=>{
      if(e.key==='Escape'){e.preventDefault();answer(false);}
      else if(e.key==='Enter'){e.preventDefault();answer(true);}
    };
    window.addEventListener('keydown',onKey);
    return()=>window.removeEventListener('keydown',onKey);
  });
  if(!current)return null;
  const {message,options}=current;
  return <div data-mz-confirm-backdrop onClick={e=>{if(e.target===e.currentTarget)answer(false)}}
    style={{position:'fixed',inset:0,zIndex:1000,background:'rgba(15,23,32,.45)',display:'flex',alignItems:'center',justifyContent:'center',padding:'16px'}}>
    <div role="dialog" aria-modal="true" aria-label={options.title??t('تأكيد')}
      style={{background:'#fff',color:'#12212b',borderRadius:'14px',maxWidth:'440px',width:'100%',padding:'20px',boxShadow:'0 18px 50px rgba(0,0,0,.28)',display:'grid',gap:'14px'}}>
      <p style={{margin:0,lineHeight:1.7,fontSize:'15px'}}>{message}</p>
      <div style={{display:'flex',gap:'10px',justifyContent:'flex-end',flexWrap:'wrap'}}>
        <button type="button" autoFocus onClick={()=>answer(false)}>{options.cancelLabel??t('إلغاء')}</button>
        <button type="button" onClick={()=>answer(true)} style={{background:'#b3261e',color:'#fff',border:'1px solid #b3261e',borderRadius:'9px',padding:'8px 14px'}}>{options.confirmLabel??t('تأكيد')}</button>
      </div>
    </div>
  </div>;
}
