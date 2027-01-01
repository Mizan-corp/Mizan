// One-button publish (ADR-017 Phase 2): the API shapes of GET/POST /site/simple/publish, and the
// plain words the screen shows for them. Pure, so the wording is tested without a browser.
import {SiteApiError,siteRequestHeaders} from '../studio/sitePages';
import {getUILang} from '../studio/uiStrings';
import {t,tf} from './simpleStrings';
import {countText} from './count';
import {SERVICES_CONSENT_VERSION,type Role} from './simpleApi';

export type Fix =
 | {kind:'simple';screen:'answers'|'rebuild'|'menu'|'translate'}
 | {kind:'simple';screen:'products';filter:'all'|'off'|'no_photo'}
 /** The on-page editor, on that page. */
 | {kind:'simple';screen:'edit';page_id:string}
 | {kind:'erp';path:string}
 | {kind:'advanced';page_id:string|null}
 /** Done right from the list (round 5: the home page's extra title card). */
 | {kind:'action';action:'home_title';node_id:string}
 | {kind:'action';action:'contact_phone'}
 /** Services exist, but the site was built before them: one tap shows them. */
 | {kind:'action';action:'services'}
 | {kind:'action';action:'services_off'}
 | {kind:'action';action:'services_menu';shown:boolean}
 /** ADR-020: pages that open with the white card holding their name get the title band. */
 | {kind:'action';action:'title_bands';page_id?:string}
 /** «يظهر في جوجل»: a switch in the row, not a button. */
 | {kind:'action';action:'google'};

export type TitleBandPage = {id:string;titles:Partial<Record<'ar'|'en',string>>;heading:Partial<Record<'ar'|'en',string>>};

export type CheckItem = {
 id:'products'|'prices'|'photos'|'translation'|'phone'|'pages'|'links'|'services'|string;
 level:'must'|'can_wait';
 ok:boolean;
 count:number|null;
 fix:Fix|null;
 reason?:string|null;
 categories?:number;
 count_ar?:number;
 value?:string|null;
 wa?:string|null;
 pending?:number;
 missing?:string[];
 home?:boolean;
 catalog?:boolean;
 /** The services' module is on. */
 module?:boolean;
 /** Services the site doesn't show, beside others that it does. */
 left?:number;
 /** The owner was never asked whether his services show: the tap says so, and what shows. */
 agree?:boolean;
 /** services: how many active services the workspace has, on the site or not. */
 existing?:number;
 /** services: the owner can say he doesn't want them on the site; `off`: he said so. */
 may_hide?:boolean;
 off?:boolean;
 /** services: with none shown, the menu still leads to their page; `taken_out`: he took it off, and can put it back. */
 in_menu?:boolean;
 taken_out?:boolean;
 page?:string;
 /** title_bands: each page with the title its band will print. */
 pages?:TitleBandPage[];
 /** sample_text, reviews: the heading of each section that still has our example words ({} when it has none). */
 titles?:Partial<Record<'ar'|'en',string>>[];
 draft?:boolean;
 conflict?:boolean;
 unlinked?:string[];
 title?:Partial<Record<'ar'|'en',string>>;
 hero?:Partial<Record<'ar'|'en',string>>;
 /** google: what «انشر» puts out (`draft`: visitors still get the other). */
 on?:boolean;
};

export type PendingPage = {id:string;slug:string;role:Role|null;titles:Partial<Record<'ar'|'en',string>>;reason:'new'|'changed'|'not_public'|'needs_approval';private:boolean};

export type PublishState = {
 live:boolean;
 public_url:string|null;
 published:boolean;
 pending:PendingPage[];
 /** The menu and page bottom's draft (Phase 3): it goes out with the pages. */
 chrome?:{pending:boolean;conflict:boolean};
 skipped:{id:string;slug:string;role:Role|null;reason:string}[];
 home:{id:string;slug:string}|null;
 checklist:CheckItem[];
 blocking:string[];
 audience_version:string;
 state_token:string;
};

export type PublishedPage = {id:string;slug:string;role:Role|null;reason:string;public:boolean;steps:string[]};
export type PublishResult = PublishState&{result:'published'|'nothing_to_publish';pages:PublishedPage[];home:{id:string;slug:string}|null};

/** A refused publish: the owner's words, and the page it stopped on when there is one. */
export class PublishError extends SiteApiError{
 constructor(status:number,detail:string,public page:{id:string;slug:string}|null){super(status,detail);this.name='PublishError'}
}

type FetchLike=(input:string,init?:RequestInit)=>Promise<Response>;

export function createPublishClient(options:{baseUrl:string;fetchImpl?:FetchLike}){
 const {baseUrl}=options;
 const fetchImpl:FetchLike=options.fetchImpl??((input,init)=>fetch(input,init));
 async function call<T>(method:string,body?:unknown,path='/site/simple/publish'):Promise<T>{
  const headers=siteRequestHeaders(baseUrl,method,body!==undefined,typeof document==='undefined'?'':document.cookie);
  const response=await fetchImpl(`${baseUrl}${path}`,{method,credentials:'include',cache:'no-store',headers,
   body:body===undefined?undefined:JSON.stringify(body)});
  if(!response.ok){
   let detail='',page:{id:string;slug:string}|null=null;
   try{
    const data=await response.json() as {detail?:unknown;page?:{id?:unknown;slug?:unknown}};
    if(typeof data?.detail==='string')detail=data.detail;
    if(data?.page&&typeof data.page.id==='string'&&typeof data.page.slug==='string')page={id:data.page.id,slug:data.page.slug};
   }catch{/* non-JSON error body */}
   throw new PublishError(response.status,detail,page);
  }
  return await response.json() as T;
 }
 return {
  state:()=>call<PublishState>('GET'),
  publish:(s:Pick<PublishState,'audience_version'|'state_token'>)=>call<PublishResult>('POST',{audience_version:s.audience_version,state_token:s.state_token}),
  /** «احذف العنوان المكرر» on the home page; answers the list again. */
  /** «حطّ شريط العنوان»: every title card becomes the title band, in the drafts; answers the list again. */
  titleBands:(stateToken:string,pageId?:string)=>call<PublishState>('POST',pageId?{state_token:stateToken,page_id:pageId}:{state_token:stateToken},'/site/simple/title-bands'),
  homeTitle:(stateToken:string,nodeId:string)=>call<PublishState>('POST',{state_token:stateToken,node_id:nodeId},'/site/simple/home-title'),
  /** «اعرضها في الموقع»: every active service on the site's list; answers the list again. */
  showServices:(stateToken:string,agree=false)=>call<PublishState>('POST',agree?{state_token:stateToken,consent_version:SERVICES_CONSENT_VERSION}:{state_token:stateToken},'/site/simple/services'),
  /** «مش عايز أعرضها»: the site goes out without the services. */
  hideServices:(stateToken:string)=>call<{shown:boolean}>('POST',{state_token:stateToken},'/site/simple/services/off'),
  /** «شيلها من القائمة» / «رجّعها للقائمة»: the services page's links, the page stays. */
  servicesInMenu:(stateToken:string,shown:boolean)=>call<{shown:boolean}>('POST',{state_token:stateToken,shown},'/site/simple/services/menu'),
  /** «ضيف خانة الموبايل»: the phone field on in every contact form's draft; answers the list again. */
  contactPhone:(stateToken?:string)=>call<PublishState>('POST',stateToken?{state_token:stateToken}:{},'/site/simple/contact-phone'),
  /** «يظهر في جوجل» on or off: a draft on a live site, like the menu; answers the list again. */
  google:(stateToken:string,on:boolean)=>call<PublishState>('PUT',{state_token:stateToken,on},'/site/simple/google'),
 };
}
export type PublishClient=ReturnType<typeof createPublishClient>;

/** The status line under the title: «كل التعديلات منشورة» / «تعديلين لسه متنشروش». */
/** Changes «انشر» would put out: each page, and the menu and page bottom as one more. */
export function changeCount(s:Pick<PublishState,'pending'|'chrome'>):number{
 return s.pending.filter(p=>!p.private).length+(s.chrome?.pending?1:0);
}

export function statusLine(s:Pick<PublishState,'pending'|'published'|'chrome'>|null):string{
 if(!s)return '';
 const n=changeCount(s);
 if(!s.published)return t('لسه مش منشور: محدش شايفه غيرك');
 if(n===0)return t('كل التعديلات منشورة');
 if(n===1)return t('تعديل واحد لسه متنشرش');
 if(n===2)return t('تعديلين لسه متنشروش');
 return n<=10?tf('{n} تعديلات لسه متنشروش',{n}):tf('{n} تعديل لسه متنشروش',{n});
}

export function buttonText(s:PublishState):string{
 const n=s.pending.length+(s.chrome?.pending?1:0);
 if(!s.published)return t('انشر الموقع');
 if(n===0&&!s.home)return t('كل التعديلات منشورة');
 return tf('انشر التعديلات ({n})',{n:Math.max(n,1)});
}

export function canPublish(s:PublishState):boolean{
 return s.blocking.length===0&&(s.pending.length>0||!!s.home||!!s.chrome?.pending);
}

/** What stops publishing stands first, so a pale «انشر» is explained without scrolling. */
export function inOrder(list:CheckItem[]):CheckItem[]{
 const stops=(i:CheckItem)=>Number(!i.ok&&i.level==='must');
 return [...list].sort((a,b)=>stops(b)-stops(a));
}

export function headline(s:PublishState):string{
 if(s.blocking.length)return t('فيه حاجة لازم تتصلّح قبل النشر');
 const warns=s.checklist.filter(i=>!i.ok).length;
 if(!warns)return t('كله تمام');
 return countText(warns,'warnings');
}

export type ItemView={title:string;value?:string;detail:string;action:string;tone:'ok'|'warn'|'must'};

export function itemView(i:CheckItem):ItemView{
 const tone:ItemView['tone']=i.ok?'ok':i.level==='must'?'must':'warn';
 const fix=i.ok?t('راجعها'):t('صلّح');
 const n=i.count??0;
 switch(i.id){
  case 'products':
   if(i.ok)return {tone,title:tf('المنتجات ظاهرة: {products} في {categories}',{products:countText(n,'products'),categories:countText(i.categories??0,'categories')}),detail:t('من المخزن، وبتتحدّث لوحدها'),action:fix};
   if(i.reason==='consent')return {tone,title:t('المنتجات لسه مش متاحة على الموقع'),detail:t('اختار المنتجات من أسئلة الموقع، في خطوة «بتبيع إيه؟».'),action:fix};
   if(i.reason==='stored_invalid')return {tone,title:t('إعدادات المنتجات على الموقع مش سليمة'),detail:t('افتحها من الوضع المتقدّم وصلّحها.'),action:fix};
   return {tone,title:t('مفيش منتجات ظاهرة في الموقع'),detail:t('شغّل «يظهر في الموقع» للمنتجات اللي عايزها، من المخزن.'),action:fix};
  case 'prices':
   return i.ok?{tone,title:t('الأسعار ظاهرة'),detail:t('نفس أسعار البيع في المخزن'),action:t('غيّر')}
    :{tone,title:t('الأسعار مقفولة'),detail:t('العميل مش هيشوف أسعار على الموقع'),action:fix};
  case 'photos':
   if(i.reason==='off')return {tone,title:t('الصور مقفولة'),detail:t('المنتجات بتظهر من غير صور'),action:fix};
   if(i.ok)return {tone,title:t('كل المنتجات ليها صور'),detail:'',action:t('راجعها')};
   return {tone,title:countText(n,'no_photo'),detail:t('بيظهر من غير صورة لحد ما ترفع له صورة في المخزن'),action:t('ضيف صور')};
  case 'translation':{
   const ar=i.count_ar??0;
   if(i.ok)return {tone,title:t('الإنجليزي كامل'),detail:'',action:t('راجعها')};
   if(!n&&ar)return {tone,title:countText(ar,'english_only'),detail:t('مش هتظهر في الصفحة العربي'),action:t('ترجم')};
   return {tone,title:countText(n,'untranslated'),detail:t('هتظهر بالعربي في الصفحة الإنجليزي'),action:t('ترجم')};
  }
  case 'phone':
   return i.ok?{tone,title:t('رقم الواتساب للعملاء:'),value:i.value??'',detail:t('جرّبه: هيفتح واتساب برسالة'),action:t('جرّب')}
    :{tone,title:t('رقم الواتساب ناقص'),detail:t('العملاء مش هيلاقوا رقم يكلموك عليه'),action:fix};
  case 'pages':{
   const missing=i.missing??[];
   if(missing.includes('product'))return {tone,title:t('صفحة المنتج ناقصة'),detail:t('من غيرها المنتجات مش بتفتح صفحتها'),action:fix};
   if(missing.includes('category'))return {tone,title:t('صفحة الفئة ناقصة'),detail:t('فيه لينكات لفئات ومفيش صفحة تفتحها'),action:fix};
   if(i.home===false)return {tone,title:t('مفيش صفحة رئيسية'),detail:t('عنوان موقعك هيفتح رسالة بدل الصفحة'),action:fix};
   return {tone,title:tf('الصفحات جاهزة: {n}',{n}),detail:i.pending?countText(i.pending,'pending_pages'):t('كلها منشورة'),action:t('راجعها')};
  }
  case 'links':
   if(i.ok)return {tone,title:t('كل اللينكات شغالة'),detail:'',action:t('راجعها')};
   return {tone,title:countText(n,'dead_links'),detail:t('العميل هيوصل لصفحة مش موجودة'),action:fix};
  case 'services':
   if(i.off)return {tone,title:t('خدماتك مش هتظهر في الموقع'),
    detail:t(i.in_menu?'زي ما اخترت. صفحة «الخدمات» لسه في القائمة.':i.taken_out?'زي ما اخترت. صفحة «الخدمات» مش في القائمة، ومحتواها زي ما هو.':'زي ما اخترت. تقدر تعرضها في أي وقت.'),
    action:!i.fix?'':i.catalog===false?t('افتح الإعدادات'):i.existing?t('اعرضها في الموقع'):t('ضيف خدمة')};
   if(i.ok)return {tone,title:tf('الخدمات ظاهرة: {n}',{n}),detail:t('الطلبات بتوصلك في الدعم الفني'),action:t('راجعها')};
   if(i.module===false)return {tone,title:t('«الخدمات» مقفولة'),detail:t('قسم الخدمات هيظهر فاضي لحد ما تشغّله، أو شيل القسم من الصفحة.'),action:t('افتح الوحدات')};
   if(i.left)return {tone,title:tf('خدمات مش ظاهرة في الموقع: {n}',{n:i.left}),action:i.fix?t('اعرضها في الموقع'):'',
    detail:t(i.agree?'الظاهر منها دلوقتي أساميها بس. لو ضغطت، كل خدماتك هتظهر بوصفها وأسعارها.':'خدماتك التانية ظاهرة. لو ضغطت، كلها هتظهر.')};
   if(!i.fix)return {tone,title:t('مفيش خدمات ظاهرة في الموقع'),detail:t('تقدر تنشر من غيرها. اللي ليه صلاحية الخدمات يقدر يظهرها.'),action:''};
   if(i.catalog===false)return {tone,title:t('الخدمات مقفولة في الإعدادات'),detail:t('شغّل «اعرض خدماتك وأسعار البداية» من الإعدادات › الخدمات.'),action:t('افتح الإعدادات')};
   if(i.existing===0)return {tone,title:t('ضيف خدمة واحدة على الأقل'),detail:t('صفحة الخدمات فاضية. ضيف خدمة وسعرها، وارجع هنا.'),action:t('ضيف خدمة')};
   return {tone,title:t('خدماتك لسه مش ظاهرة في الموقع'),action:t('اعرضها في الموقع'),
    detail:tf(i.agree?'خدماتك في الدعم الفني: {n}. هتظهر للناس بأساميها ووصفها وأسعارها.':'خدماتك في الدعم الفني: {n}. الموقع اتعمل قبلها.',{n:i.existing??0})};
  case 'offsite':
   return {tone,title:tf('صفحة «{page}» فيها لينك لبرّه موقعك',{page:i.page??''}),detail:t('النشر بيرفضه لحد ما تشيله أو تغيّره من الوضع المتقدّم'),action:fix};
  case 'menu':{
   if(i.conflict)return {tone,title:t('القائمة اتعدّلت من الوضع المتقدّم'),detail:t('اختار تكمّل بتعديلاتك هنا ولا ترجع للي منشور'),action:fix};
   const unlinked=i.unlinked??[];
   if(unlinked.length===1)return {tone,title:tf('صفحة «{page}» مش في القائمة',{page:unlinked[0]}),detail:t('العميل مش هيلاقيها إلا لو حد بعتله اللينك'),action:fix};
   if(unlinked.length)return {tone,title:countText(unlinked.length,'unlinked'),detail:unlinked.join('، '),action:fix};
   return {tone,title:countText(n,'menu_links'),detail:i.draft?t('فيها تعديلات هتتنشر مع الموقع'):t('كل صفحة مهمة ليها رابط'),action:t('رتّب')};
  }
  case 'home_title':{
   // Quoted in the language the owner reads the list in, the other one when that is missing.
   const ui=getUILang()==='en'?'en':'ar',other=ui==='ar'?'en':'ar';
   const say=(l?:Partial<Record<'ar'|'en',string>>)=>l?.[ui]||l?.[other]||'';
   return {tone,title:tf('الصفحة الرئيسية فيها عنوانين رئيسيين: «{title}» و«{hero}»',{title:say(i.title),hero:say(i.hero)}),
    detail:tf('عنوان الصفحة «{title}» فوق الواجهة مش محتاجه الزائر. بنشيله من المسودة، ويتشال من الموقع لما تنشر.',{title:say(i.title)}),action:t('احذف العنوان المكرر')};
  }
  case 'title_bands':{
   const ui=getUILang()==='en'?'en':'ar',other=ui==='ar'?'en':'ar';
   const names=(i.pages??[]).map(p=>p?.titles?.[ui]||p?.titles?.[other]||'').filter(Boolean);
   if(n===1&&names[0])return {tone,title:tf('صفحة «{page}» بتبدأ بعنوانها في كارت، مش في شريط العنوان',{page:names[0]}),
    detail:t('بنحط عنوانها في شريط العنوان بألوان موقعك. بيتغيّر في المسودة، ويظهر للناس لما تنشر.'),action:t('حطّ شريط العنوان')};
   return {tone,title:countText(n,'title_cards'),
    detail:t('كل صفحة تحت بالعنوان اللي هيتكتب في الشريط. بيتغيّر في المسودة، ويظهر للناس لما تنشر.'),action:t('حطّه في كل الصفحات')};
  }
  case 'google':
   // A choice, never a problem: the row reads the same whichever way it is set.
   return {tone,title:t('يظهر في جوجل'),
    detail:i.draft?(i.on?t('هيبدأ لما تنشر. جوجل بياخد وقت عشان يلاقي الموقع.'):t('هيتقفل لما تنشر، وجوجل بيشيل الموقع لما يرجع يزوره.'))
     :i.on?t('جوجل يقدر يلاقي موقعك ويعرضه في نتايج البحث.'):t('لو شغّلته، جوجل يقدر يلاقي موقعك. وهو مقفول، اللي معاه اللينك بس اللي بيوصل له.'),
    action:''};
  case 'reviews':{
   const ui=getUILang()==='en'?'en':'ar',other=ui==='ar'?'en':'ar';
   const names=(i.titles??[]).map(l=>l[ui]||l[other]||'').filter(Boolean);
   return {tone,title:names.length?tf('قسم «{section}» فيه كلام مثال مكان كلام العملاء',{section:names[0]}):t('في كلام مثال مكان كلام العملاء'),
    detail:i.level==='must'?t('اكتب كلام عميل حقيقي واسمه، أو امسح القسم، وبعدين انشر'):t('العملاء مش بيشوفوه. اكتب كلام عميل حقيقي واسمه، أو امسح القسم'),action:t('افتح القسم')};
  }
  case 'sample_text':{
   const ui=getUILang()==='en'?'en':'ar',other=ui==='ar'?'en':'ar';
   const names=(i.titles??[]).map(l=>l[ui]||l[other]||'').filter(Boolean);
   const one=n===1&&names.length===1;
   return {tone,title:one?tf('قسم «{section}» لسه فيه كلام المثال',{section:names[0]}):countText(n,'sample_text'),
    detail:one||!names.length?t('اكتب كلامك مكانه، أو امسح القسم'):ui==='en'?names.map(s=>`“${s}”`).join(', '):names.map(s=>`«${s}»`).join('، '),action:t('اكتب كلامك')};
  }
  case 'contact_phone':
   if(i.ok)return {tone,title:t('فورم التواصل هيطلب رقم الموبايل'),detail:t('الخانة بتظهر للعملاء مع النشر ده'),action:''};
   return {tone,title:t('فورم التواصل مفيهوش خانة موبايل: ضيفها؟'),detail:t('من غيرها متقدرش ترد على رسايل الموقع على واتساب. الخانة اختيارية للعميل.'),action:t('ضيف خانة الموبايل')};
  default:
   return {tone,title:i.id,detail:'',action:fix};
 }
}

/** Where a fix opens, as an address: the ERP screen (a new tab, so the Studio stays open), the
    advanced Studio on one page, or WhatsApp to try the number. Simple screens are handled by
    the caller (null here). */
export function fixHref(i:CheckItem,studioPath:string):{href:string;newTab:boolean}|null{
 if(i.id==='phone'&&i.ok&&i.wa)return {href:`https://wa.me/${i.wa}?text=${encodeURIComponent(t('تجربة من موقعي'))}`,newTab:true};
 const fix=i.fix;
 if(!fix)return null;
 if(fix.kind==='erp')return {href:fix.path,newTab:true};
 // The advanced Studio comes back to this list: `view=publish` survives the switch back.
 if(fix.kind==='advanced')return {href:fix.page_id?`${studioPath}?page=${encodeURIComponent(fix.page_id)}&view=publish`:`${studioPath}?mode=advanced&view=publish`,newTab:false};
 return null;
}

export function shareLinks(url:string,name:string):{whatsapp:string;facebook:string}{
 return {
  whatsapp:`https://wa.me/?text=${encodeURIComponent(tf('ده موقع {name}: اطلب أونلاين والدفع عند الاستلام {url}',{name,url}))}`,
  facebook:`https://www.facebook.com/sharer/sharer.php?u=${encodeURIComponent(url)}`,
 };
}
