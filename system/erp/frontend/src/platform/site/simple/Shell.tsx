import {createContext,useContext,useEffect,useRef,useState,type ReactNode} from 'react';
import {setUILang,uiDir,useUILang} from '../studio/uiStrings';
import {rememberSimpleLang,t} from './simpleStrings';
import {switchMode} from './studioMode';

/** What the frame's «المزيد» menu can do besides opening the advanced Studio. */
export const ShellActions=createContext<{optOut?:()=>Promise<{env:boolean}>}>({});

/** The AR/EN switch every Simple screen carries; the choice is remembered for the Simple Studio. */
export function LangSwitch({lang,onPick,className=''}:{lang:'ar'|'en';onPick:(l:'ar'|'en')=>void;className?:string}){
 return <span className={'sm-seg sm-lang '+className} role="group" aria-label={lang==='ar'?'لغة الشاشة':'Screen language'}>
  <button type="button" lang="ar" aria-pressed={lang==='ar'} className={lang==='ar'?'on':''} onClick={()=>onPick('ar')}>عربي</button>
  <button type="button" lang="en" aria-pressed={lang==='en'} className={lang==='en'?'on':''} onClick={()=>onPick('en')}>English</button>
 </span>;
}

/** The Simple Studio's frame: a top bar with the step, the progress line, the screen, an
    optional live preview beside it on wide screens and the step buttons at the bottom. */
export default function Shell({title,sub,progress,children,side,sideLabel,footer}:{title:string;sub?:string;progress?:number|null;children:ReactNode;side?:ReactNode;sideLabel?:string;footer?:ReactNode}){
 const lang=useUILang();
 const actions=useContext(ShellActions);
 const [menu,setMenu]=useState(false),[advanced,setAdvanced]=useState(false),[leaving,setLeaving]=useState(false),[note,setNote]=useState('');
 const menuRef=useRef<HTMLDivElement|null>(null);
 useEffect(()=>{
  if(!menu)return;
  const close=(e:MouseEvent)=>{if(menuRef.current&&!menuRef.current.contains(e.target as Node))setMenu(false)};
  const esc=(e:KeyboardEvent)=>{if(e.key==='Escape')setMenu(false)};
  document.addEventListener('mousedown',close);document.addEventListener('keydown',esc);
  return()=>{document.removeEventListener('mousedown',close);document.removeEventListener('keydown',esc)};
 },[menu]);
 useEffect(()=>{document.documentElement.lang=lang;document.documentElement.dir=uiDir(lang)},[lang]);
 const pick=(l:'ar'|'en')=>{rememberSimpleLang(l);setUILang(l)};
 async function optOut(){
  if(!actions.optOut)return;
  setLeaving(true);setNote('');
  try{const r=await actions.optOut();if(r.env){setNote(t('الاستوديو البسيط شغّال لمساحة العمل دي من إعدادات السيرفر، فهيفضل ظاهر.'));setLeaving(false);return}switchMode('advanced')}
  catch{setNote(t('مقدرناش نغيّر الإعداد ده. جرّب تاني.'));setLeaving(false)}
 }
 return <div dir={uiDir(lang)} lang={lang} className={'mz-home mz-simple'+(side?' has-side':'')+(footer?' has-foot':'')}>
  <header className="sm-top">
   <div className="sm-bar">
    <div className="mz-logo-mark sm-mark" aria-label={t('ميزان')} role="img"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="2.4" strokeLinecap="round" aria-hidden><path d="M12 4v13M8 20h8M4 8h16"/><circle cx="7" cy="12.5" r="2.6"/><circle cx="17" cy="12.5" r="2.6"/></svg></div>
    <div className="sm-ttl"><b>{title}</b>{sub&&<small>{sub}</small>}</div>
    <LangSwitch lang={lang} onPick={pick}/>
    <div className="sm-menu" ref={menuRef}>
     <button type="button" className="sm-link" aria-haspopup="menu" aria-expanded={menu} aria-label={t('المزيد: الوضع المتقدّم…')} onClick={()=>setMenu(!menu)}><span className="sm-menu-full" aria-hidden>{t('المزيد: الوضع المتقدّم…')}</span><span className="sm-menu-short" aria-hidden>{t('المتقدّم…')}</span></button>
     {menu&&<div className="sm-pop" role="menu">
      <button type="button" role="menuitem" onClick={()=>{setMenu(false);setAdvanced(true)}}><b>{t('وضع متقدّم')}</b><small>{t('الاستوديو الكامل بكل إعداداته، للي متعود عليه')}</small></button>
      {actions.optOut&&<button type="button" role="menuitem" disabled={leaving} onClick={()=>{setMenu(false);void optOut()}}><b>{t('ارجع للاستوديو العادي')}</b><small>{t('بيقفل الاستوديو البسيط لمساحة العمل دي. صفحاتك زي ما هي.')}</small></button>}
     </div>}
    </div>
   </div>
   <div className="sm-prog" aria-hidden><i style={{width:`${Math.round((progress??1)*100)}%`}}/></div>
   {note&&<p className="sm-top-note" role="status">{note}</p>}
  </header>
  <div className="sm-wz">
   <main className="sm-main">{children}</main>
   {side&&<aside className="sm-side" aria-label={sideLabel}>{sideLabel&&<div className="sm-side-lbl">{sideLabel}</div>}<div className="sm-dev"><div className="sm-scroller">{side}</div></div></aside>}
  </div>
  {footer&&<footer className="sm-foot">{footer}</footer>}
  {advanced&&<div className="sm-sheet-wrap" role="presentation" onClick={e=>{if(e.target===e.currentTarget)setAdvanced(false)}}>
   <div className="sm-sheet" role="dialog" aria-modal="true" aria-labelledby="sm-adv-title">
    <h2 id="sm-adv-title">{t('الوضع المتقدّم')}</h2>
    <p>{t('الاستوديو الكامل لسه موجود: الطبقات، الأعمدة، الحركة، وإعدادات كل عنصر. اللي بتعمله هناك بيظهر هنا، واللي هنا بيظهر هناك. لو مش متأكد، خليك هنا.')}</p>
    <div className="sm-row-btns"><button type="button" className="mz-btn primary big" onClick={()=>switchMode('advanced')}>{t('افتح الوضع المتقدّم')}</button><button type="button" className="mz-btn ghost big" onClick={()=>setAdvanced(false)}>{t('خليك هنا')}</button></div>
   </div>
  </div>}
 </div>;
}
