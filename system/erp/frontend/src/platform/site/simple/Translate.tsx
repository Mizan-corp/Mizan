import {useEffect,useRef,useState} from 'react';
import {SiteApiError} from '../studio/sitePages';
import Shell from './Shell';
import {t} from './simpleStrings';
import {countText} from './count';
import type {MenuClient,TranslationItem,TranslationsView} from './menuModel';

function where(item:TranslationItem):string{
 if(item.kind==='chrome')return item.path?.startsWith('footer')?t('آخر الصفحة'):t('القائمة فوق');
 const titles=item.page?.titles??{};
 return titles.ar||titles.en||'/'+(item.page?.slug??'');
}

/** «نصوص مكتوبة بلغة واحدة», fixed in place (Phase 3, mockup translate.html): each text in the
    language it is written in, a box for the other one beside it, «انسخ من العربي» for names
    that stay the same. Each save is a draft; visitors get it with «انشر». The list is taken
    once, so a row does not jump away while the owner types; a saved row says so. */
export default function Translate({client,onBack,backLabel}:{client:MenuClient;onBack:()=>void;backLabel:string}){
 const [data,setData]=useState<TranslationsView|null>(null),[items,setItems]=useState<TranslationItem[]>([]);
 const [values,setValues]=useState<Record<string,string>>({}),[done,setDone]=useState<Record<string,boolean>>({});
 const [busy,setBusy]=useState<string|null>(null),[error,setError]=useState(''),[loadError,setLoadError]=useState('');
 const token=useRef('');
 function load(){
  return client.translations().then(v=>{setData(v);setItems(v.items);token.current=v.token;setLoadError('')})
   .catch(e=>setLoadError(e instanceof SiteApiError&&e.detail?e.detail:t('مقدرناش نجيب النصوص. جرّب تاني.')));
 }
 useEffect(()=>{void load()},[]);
 async function save(ids:string[]){
  const changes=ids.map(id=>({id,value:(values[id]??'').trim()})).filter(c=>c.value);
  if(!changes.length)return;
  setBusy(ids.length>1?'all':ids[0]);setError('');
  try{
   const r=await client.translate(token.current,changes);
   token.current=r.token;setData(r);
   setDone(d=>({...d,...Object.fromEntries(changes.map(c=>[c.id,true]))}));
  }catch(e){
   if(e instanceof SiteApiError&&e.status===409){setError(t('الموقع اتغيّر من مكان تاني، فجبنا آخر نسخة. اكتب تاني اللي ما اتحفظش.'));await load()}
   else if(e instanceof SiteApiError&&e.status===422&&e.detail)setError(e.detail);
   else setError(t('ما اتحفظش. جرّب تاني.'));
  }finally{setBusy(null)}
 }
 const pending=items.filter(i=>!done[i.id]);
 const unsaved=pending.filter(i=>(values[i.id]??'').trim()).map(i=>i.id);
 const left=pending.length;
 const groups:[string,TranslationItem[]][]=[];
 for(const item of items){const w=where(item);const g=groups.find(x=>x[0]===w);if(g)g[1].push(item);else groups.push([w,[item]])}
 const back=<button type="button" className="mz-btn ghost sm-back" onClick={onBack}>{backLabel}</button>;
 return <Shell title={t('نصوص مكتوبة بلغة واحدة')} sub={data?(left?countText(left,'untranslated_left'):t('كل النصوص مكتوبة باللغتين')):''} progress={null}>
  <div className="sm-tr-screen">
  {back}
  {!data&&!loadError&&<p className="sm-hint" role="status">{t('بنجهّز…')}</p>}
  {loadError&&<div className="sm-alert" role="alert"><p>{loadError}</p><button type="button" className="mz-btn ghost" onClick={()=>void load()}>{t('جرّب تاني')}</button></div>}
  {data&&<>
   <section className="sm-panel sm-tr-head">
    <p><b>{left?countText(left,'untranslated_left'):t('كل النصوص مكتوبة باللغتين')}</b></p>
    <p className="sm-hint">{t('اكتب كل نص باللغة التانية جنبه. الصفحة الإنجليزي بتعرض العربي لحد ما تكتبه، فمش لازم تخلّصهم دلوقتي.')}</p>
    <p className="sm-hint">{data.live?t('اللي بتكتبه بيتحفظ كمسودة، ويظهر للناس لما تنشر.'):t('اللي بتكتبه بيتحفظ كمسودة.')}</p>
    <p className="sm-hint">{t('أسماء المنتجات ووصفها بتتكتب بالإنجليزي من صفحة المنتج في المخزن.')}</p>
   </section>
   {error&&<p className="sm-err" role="alert">{error}</p>}
   {!items.length&&<p className="sm-hint">{t('مفيش نصوص ناقصة.')}</p>}
   {groups.map(([w,list])=><section key={w} className="sm-panel sm-tr-group" aria-label={w}>
    <h2>{w}</h2>
    {list.map(item=>{
     const fromAr=item.from==='ar';
     const saved=!!done[item.id];
     return <div key={item.id} className={'sm-tr'+(saved?' done':'')} data-id={item.id}>
      <div className="sm-tr-what"><span>{item.kind==='title'?t('اسم الصفحة'):item.kind==='chrome'?t('اسم رابط'):t('نص')}</span><em>{saved?'✓ '+t('اتحفظت كمسودة'):fromAr?t('بالعربي بس'):t('بالإنجليزي بس')}</em></div>
      <div className="sm-tr-pair">
       <div className="sm-tr-src" lang={item.from} dir={fromAr?'rtl':'ltr'}>{item.source.split('\n').map((line,i)=><p key={i}>{line}</p>)}</div>
       <textarea className={'sm-inp'+(saved?'':' miss')} lang={item.to} dir={item.to==='ar'?'rtl':'ltr'} rows={item.html||item.source.length>60?3:1}
        placeholder={item.to==='en'?t('اكتب بالإنجليزي'):t('اكتب بالعربي')} aria-label={item.to==='en'?t('بالإنجليزي'):t('بالعربي')}
        value={values[item.id]??''} onChange={e=>{const v=e.target.value;setValues(x=>({...x,[item.id]:v}));if(saved)setDone(d=>({...d,[item.id]:false}))}}/>
      </div>
      <div className="sm-row-btns">
       <button type="button" className="sm-textbtn" onClick={()=>setValues(x=>({...x,[item.id]:item.source}))}>{fromAr?t('انسخ من العربي'):t('انسخ من الإنجليزي')}</button>
       <button type="button" className="mz-btn soft" disabled={busy!==null||!(values[item.id]??'').trim()||saved} onClick={()=>void save([item.id])}>{busy===item.id?t('بنحفظ…'):t('احفظ')}</button>
      </div>
     </div>;
    })}
   </section>)}
   {unsaved.length>1&&<div className="sm-pubbar"><button type="button" className="mz-btn primary big sm-wide" disabled={busy!==null} onClick={()=>void save(unsaved)}>{busy==='all'?t('بنحفظ…'):countText(unsaved.length,'save_all')}</button></div>}
  </>}
  </div>
 </Shell>;
}
