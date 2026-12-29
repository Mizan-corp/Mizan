import {useEffect,useRef,useState} from 'react';
import {themeStyle,type ThemeSpec} from '../studio/treerender';
import {SiteApiError} from '../studio/sitePages';
import type {MediaClient} from '../studio/mediaLibrary';
import {t} from './simpleStrings';
import {NOT_A_PICTURE,opensAsPicture} from '@app/lib/pictures';
import {brandFor,type Labels,type MenuClient,type MenuView,type ShopView} from './menuModel';

const LOGO_TYPES=['image/png','image/jpeg','image/gif','image/webp'];

/** The header's brand exactly as visitors get it in `lang` (render.py's rule): the logo, and the
    name next to it only when asked; without a logo, the name. */
export function BrandPreview({shop,lang}:{shop?:ShopView;lang:'ar'|'en'}){
 const b=brandFor(shop,lang);
 return <span className="sm-brand" dir={lang==='ar'?'rtl':'ltr'} lang={lang}>
  {b.logo&&<img src={b.logo} alt={b.name}/>}
  {b.showName&&<b>{b.name}</b>}
 </span>;
}

/** The header in each site language, once when they read the same (a logo alone, one name). */
export function BrandRow({shop,langs}:{shop?:ShopView;langs:('ar'|'en')[]}){
 const same=langs.length>1&&JSON.stringify(brandFor(shop,langs[0]))===JSON.stringify(brandFor(shop,langs[1]));
 if(same||langs.length<2)return <BrandPreview shop={shop} lang={langs[0]??'ar'}/>;
 return <>{langs.map(l=><span key={l} className="sm-brand-lang"><small>{l==='ar'?t('الصفحة العربي'):t('الصفحة الإنجليزي')}</small><BrandPreview shop={shop} lang={l}/></span>)}</>;
}

/** Whether the card's answer is what the header already says, in every site language. */
export function sameShop(next:{name:Labels;logo:string|null;show_name:boolean;storefront?:boolean;google?:boolean},was:ShopView|undefined,langs:('ar'|'en')[]):boolean{
 if(!was)return false;
 return langs.every(l=>(next.name[l]??'')===(was.name[l]?.trim()??''))&&(next.logo??null)===(was.logo??null)&&next.show_name===!!was.show_name
  &&(next.storefront===undefined||next.storefront===!!was.storefront)&&(next.google===undefined||next.google===!!was.google);
}

/** «المحل»: the shop's name in each language, its logo, and whether the name shows next to the
    logo, with the header as it will read. On a live site it waits for «انشر» like the menu. */
export function ShopSheet({client,view,media,theme,onSaved,onClose}:{client:MenuClient;view:MenuView;media:MediaClient;theme?:ThemeSpec;onSaved:(v:MenuView)=>void;onClose:()=>void}){
 const langs=view.languages.length?view.languages:(['ar'] as ('ar'|'en')[]);
 const [name,setName]=useState<Labels>(()=>({...view.shop?.name}));
 const [logo,setLogo]=useState<string|null>(view.shop?.logo??null);
 const [showName,setShowName]=useState(!!view.shop?.show_name);
 const [storefront,setStorefront]=useState(!!view.shop?.storefront);
 const [google,setGoogle]=useState(!!view.shop?.google);
 const [busy,setBusy]=useState(false),[uploading,setUploading]=useState(false),[error,setError]=useState('');
 const file=useRef<HTMLInputElement|null>(null);
 const draft:ShopView={name,logo,show_name:showName};
 const named=langs.some(l=>name[l]?.trim());
 async function upload(f:File){
  setError('');
  if(!LOGO_TYPES.includes(f.type)){setError(t('الشعار لازم يكون صورة PNG أو JPEG أو GIF أو WebP.'));return}
  if(f.size>5*1024*1024){setError(t('الصورة أكبر من 5 ميجا. اختار صورة أصغر.'));return}
  if(!await opensAsPicture(f)){setError(t(NOT_A_PICTURE));return}
  setUploading(true);
  try{setLogo((await media.upload(f)).url)}catch{setError(t('مقدرناش نرفع الصورة. جرّب تاني.'))}
  finally{setUploading(false)}
 }
 async function save(){
  if(!named||busy)return;
  setBusy(true);setError('');
  const clean:Labels={};
  for(const l of langs){const v=name[l]?.trim();if(v)clean[l]=v}
  const body={name:clean,logo,show_name:!!logo&&showName,storefront,google};
  // Nothing changed: nothing to write, and no change waiting for «انشر» (round 6).
  if(sameShop(body,view.shop,langs)){setBusy(false);onClose();return}
  try{
   // The name and logo touch nothing else, so a menu saved meanwhile only needs the fresh token.
   try{onSaved(await client.shop({...body,token:view.token}))}
   catch(e){if(!(e instanceof SiteApiError&&e.status===409))throw e;onSaved(await client.shop({...body,token:(await client.get()).token}))}
  }catch(e){setError(e instanceof SiteApiError&&e.detail?e.detail:t('ما اتحفظتش. جرّب تاني.'))}
  finally{setBusy(false)}
 }
 return <div className="sm-sheet-wrap" role="presentation" onClick={e=>{if(e.target===e.currentTarget)onClose()}}>
  <div className="sm-sheet sm-shop" role="dialog" aria-modal="true" aria-labelledby="sm-shop-title">
   <div className="sm-sheet-head"><h2 id="sm-shop-title">{t('المحل')}</h2><button type="button" className="mz-btn ghost" onClick={onClose}>{t('إلغاء')}</button></div>
   <div className="sm-shop-pv" aria-label={t('شكلها فوق في الموقع')} style={themeStyle(theme)}>
    {langs.map(l=><div key={l}><small>{l==='ar'?t('الصفحة العربي'):t('الصفحة الإنجليزي')}</small><BrandPreview shop={draft} lang={l}/></div>)}
   </div>
   {langs.map(l=><label key={l} className="sm-field"><span>{l==='ar'?t('اسم المحل بالعربي'):t('اسم المحل بالإنجليزي')}</span>
    <input className="sm-inp" lang={l} dir={l==='ar'?'rtl':'ltr'} maxLength={80} value={name[l]??''} onChange={e=>setName({...name,[l]:e.target.value})}/></label>)}
   <div className="sm-field"><span>{t('الشعار')}</span>
    <div className="sm-shop-logo">
     {logo?<img src={logo} alt=""/>:<span className="sm-hint">{t('من غير شعار: اسم المحل بيظهر مكانه.')}</span>}
     <button type="button" className="mz-btn soft" disabled={uploading} onClick={()=>file.current?.click()}>{uploading?t('بنرفع الصورة…'):logo?t('غيّر الشعار'):t('ارفع شعار')}</button>
     {logo&&<button type="button" className="sm-textbtn" onClick={()=>setLogo(null)}>{t('شيل الشعار')}</button>}
    </div>
    <input ref={file} type="file" accept={LOGO_TYPES.join(',')} hidden onChange={e=>{const f=e.target.files?.[0];e.target.value='';if(f)void upload(f)}}/>
   </div>
   {logo&&<label className="sm-shop-show"><span className="sm-tgl"><input type="checkbox" role="switch" checked={showName} onChange={e=>setShowName(e.target.checked)}/><span/></span>
    <span><b>{t('اعرض الاسم جنب الشعار')}</b><small>{showName?t('الشعار والاسم جنب بعض.'):t('الشعار لوحده، والاسم بيتقري للي مش شايف الصورة.')}</small></span></label>}
   <label className="sm-shop-show"><span className="sm-tgl"><input type="checkbox" role="switch" checked={storefront} onChange={e=>setStorefront(e.target.checked)}/><span/></span>
    <span><b>{t('شكل المتجر الجديد')}</b><small>{storefront?t('هيدر فيه بحث وأقسام، وشريط تنقل تحت على الموبايل، وفوتر بأعمدة.'):t('الهيدر والفوتر زي ما هما دلوقتي.')}</small></span></label>
   <label className="sm-shop-show"><span className="sm-tgl"><input type="checkbox" role="switch" checked={google} onChange={e=>setGoogle(e.target.checked)}/><span/></span>
    <span><b>{t('يظهر في جوجل')}</b><small>{google?t('جوجل يقدر يلاقي موقعك ويعرضه في نتايج البحث.'):t('لو شغّلته، جوجل يقدر يلاقي موقعك.')}</small></span></label>
   {error&&<p className="sm-err" role="alert">{error}</p>}
   {!named&&<p className="sm-err" role="alert">{t('اكتب اسم المحل بالعربي أو بالإنجليزي.')}</p>}
   {view.live&&<p className="sm-hint">{t('التعديل ده بيظهر للناس لما تدوس «انشر».')}</p>}
   <button type="button" className="mz-btn primary big sm-wide" disabled={!named||busy||uploading} aria-busy={busy} onClick={()=>void save()}>{busy?t('بنحفظ…'):t('احفظ')}</button>
  </div>
 </div>;
}

/** The ready screen's «المحل» card: the header's name and logo as visitors read them, and the
    way to change them. */
export function ShopSummary({client,media,theme,openSignal=0,onSaved}:{client:MenuClient;media:MediaClient;theme?:ThemeSpec;openSignal?:number;onSaved?:()=>void}){
 const [view,setView]=useState<MenuView|null>(null),[open,setOpen]=useState(false),[saved,setSaved]=useState(false);
 useEffect(()=>{client.get().then(setView).catch(()=>setView(null))},[client]);
 // «اعمل جولة» opens the card's sheet (the name or the logo step).
 const box=useRef<HTMLElement>(null);
 useEffect(()=>{if(openSignal>0){setSaved(false);setOpen(true);box.current?.scrollIntoView?.({block:'center'})}},[openSignal]);
 if(!view)return null;
 const langs=view.languages.length?view.languages:(['ar'] as ('ar'|'en')[]);
 return <section ref={box} className="sm-panel sm-shopsum" aria-labelledby="sm-shopsum-title">
  <h2 id="sm-shopsum-title">{t('المحل')}</h2>
  <div className="sm-shop-pv" style={themeStyle(theme)}><BrandRow shop={view.shop} langs={langs}/></div>
  <div className="sm-row-btns"><button type="button" className="mz-btn ghost" onClick={()=>{setSaved(false);setOpen(true)}}>{t('غيّر الاسم أو الشعار')}</button>
   {saved&&<small className="sm-hint" role="status">{view.live?t('اتحفظت، وهتظهر للناس لما تنشر'):t('اتحفظت')}</small>}</div>
  {open&&<ShopSheet client={client} view={view} media={media} theme={theme} onClose={()=>setOpen(false)} onSaved={v=>{setView(v);setOpen(false);setSaved(true);onSaved?.()}}/>}
 </section>;
}
