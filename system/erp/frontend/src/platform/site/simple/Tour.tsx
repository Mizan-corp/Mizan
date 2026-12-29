import {useEffect,useState} from 'react';
import {t,tf} from './simpleStrings';
import type {MenuClient,MenuView} from './menuModel';
import type {ProductSwitches} from './simpleApi';
import {shareLinks,type PublishState} from './publishModel';
import './tour.css';
import {hideTour,markShared,tourHidden,tourItems,wasShared,type TourStep} from './tourModel';

const TICK=<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d="M20 6 9 17l-5-5"/></svg>;

/** «اعمل جولة»: the first five steps, ticked off by the shop's real state, with one way to each.
    Hidden for good with «اخفي الجولة». */
export default function Tour({menu,switches,hasInventory,publish,live,name,onStep}:{menu:MenuClient;switches:ProductSwitches|null;hasInventory:boolean;
 publish:PublishState|null;live:boolean;name:string;onStep:(step:Exclude<TourStep,'share'>)=>void}){
 const [view,setView]=useState<MenuView|null>(null),[hidden,setHidden]=useState(tourHidden),[shared,setShared]=useState(wasShared);
 useEffect(()=>{if(!hidden)menu.get().then(setView).catch(()=>setView(null))},[menu,hidden]);
 if(hidden)return null;
 const items=tourItems({shop:view?.shop??null,languages:view?.languages??[],switches,hasInventory,publish,live,shared});
 const left=items.filter(i=>!i.done).length;
 // The name and the logo are asked for only once it is known that they are missing.
 const known=(id:TourStep)=>!!view||(id!=='shop'&&id!=='logo');
 // The link is worth sending once visitors can open it.
 const url=publish?.published||live?publish?.public_url??null:null;
 return <section className="sm-panel sm-tour" aria-labelledby="sm-tour-title">
  <div className="sm-tour-head"><h2 id="sm-tour-title">{t('اعمل جولة')}</h2><small>{!view?null:left?tf('فاضل {n} من {m}',{n:left,m:items.length}):t('خلصت الجولة')}</small></div>
  <ol>{items.map(i=><li key={i.id} className={i.done?'is-done':''}>
   <i aria-hidden>{i.done?TICK:null}</i>
   <span><b>{t(i.title)}</b><small>{t(i.detail)}</small></span>
   {!i.done&&known(i.id)&&(i.id==='share'
    ?(url?<a className="mz-btn ghost" href={shareLinks(url,name).whatsapp} target="_blank" rel="noopener" onClick={()=>{markShared();setShared(true)}}>{t(i.action)}</a>
     :<small className="sm-hint">{t('بعد ما تنشر')}</small>)
    :<button type="button" className="mz-btn ghost" onClick={()=>onStep(i.id as Exclude<TourStep,'share'>)}>{t(i.action)}</button>)}
   {i.done&&<span className="sm-tour-sr">{t('اتعملت')}</span>}
  </li>)}</ol>
  <button type="button" className="sm-textbtn" onClick={()=>{hideTour();setHidden(true)}}>{t('اخفي الجولة')}</button>
 </section>;
}
