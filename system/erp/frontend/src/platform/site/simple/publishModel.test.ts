import {describe,it,expect,afterEach} from 'vitest';
import {setUILang} from '../studio/uiStrings';
import './simpleStrings';
import {buttonText,canPublish,fixHref,headline,inOrder,itemView,shareLinks,statusLine,type CheckItem,type PendingPage,type PublishState} from './publishModel';

const pending=(n:number,extra:Partial<PendingPage>={}):PendingPage[]=>Array.from({length:n},(_,i)=>({id:'p'+i,slug:'s'+i,role:null,titles:{},reason:'changed',private:false,...extra}));
const base:PublishState={live:true,public_url:'https://wirya-c.allmizan.live/site/wirya/',published:true,pending:[],skipped:[],home:null,checklist:[],blocking:[],audience_version:'mizan.site-audience.connected-data.v1',state_token:'a'.repeat(64)};
const item=(over:Partial<CheckItem>):CheckItem=>({id:'products',level:'can_wait',ok:true,count:0,fix:null,...over});
afterEach(()=>setUILang('en'));

describe('the status line',()=>{
 it('says it plainly in Arabic, with the right number form',()=>{
  setUILang('ar');
  expect(statusLine({published:false,pending:pending(9)})).toBe('لسه مش منشور: محدش شايفه غيرك');
  expect(statusLine({published:true,pending:[]})).toBe('كل التعديلات منشورة');
  expect(statusLine({published:true,pending:pending(1)})).toBe('تعديل واحد لسه متنشرش');
  expect(statusLine({published:true,pending:pending(2)})).toBe('تعديلين لسه متنشروش');
  expect(statusLine({published:true,pending:pending(7)})).toBe('7 تعديلات لسه متنشروش');
  expect(statusLine({published:true,pending:pending(12)})).toBe('12 تعديل لسه متنشروش');
 });
 it('does not count a page the owner keeps private',()=>{
  setUILang('ar');
  expect(statusLine({published:true,pending:pending(1,{private:true})})).toBe('كل التعديلات منشورة');
 });
 it('speaks English too',()=>{
  setUILang('en');
  expect(statusLine({published:true,pending:[]})).toBe('All changes are published');
  expect(statusLine({published:true,pending:pending(2)})).toBe('Two changes not published yet');
  expect(statusLine({published:true,pending:pending(5)})).toBe('5 changes not published yet');
 });
});

describe('the button',()=>{
 it('names what it does and is off when there is nothing to publish or something red',()=>{
  setUILang('ar');
  expect(buttonText({...base,published:false,pending:pending(9)})).toBe('انشر الموقع');
  expect(buttonText({...base,pending:pending(2)})).toBe('انشر التعديلات (2)');
  expect(buttonText(base)).toBe('كل التعديلات منشورة');
  expect(canPublish(base)).toBe(false);
  expect(canPublish({...base,pending:pending(1)})).toBe(true);
  expect(canPublish({...base,home:{id:'h',slug:'home'}})).toBe(true);
  expect(canPublish({...base,pending:pending(1),blocking:['pages']})).toBe(false);
 });
 it('sums up the checklist like the mockup',()=>{
  setUILang('ar');
  expect(headline({...base,checklist:[item({}),item({id:'links',ok:false})]})).toBe('كله تمام، وفيه حاجة واحدة تقدر تكمّلها بعدين');
  expect(headline({...base,checklist:[item({ok:false}),item({id:'links',ok:false})]})).toBe('كله تمام، وفيه حاجتين تقدر تكمّلها بعدين');
  expect(headline({...base,checklist:[item({})]})).toBe('كله تمام');
  expect(headline({...base,blocking:['pages']})).toBe('فيه حاجة لازم تتصلّح قبل النشر');
 });
});

describe('each checklist item',()=>{
 it('reads like the mockup in Arabic',()=>{
  setUILang('ar');
  expect(itemView(item({count:12,categories:6}))).toMatchObject({title:'المنتجات ظاهرة: 12 منتج في 6 فئات',detail:'من المخزن، وبتتحدّث لوحدها',tone:'ok'});
  expect(itemView(item({id:'photos',ok:false,count:5}))).toMatchObject({title:'5 منتجات من غير صورة',action:'ضيف صور',tone:'warn'});
  expect(itemView(item({id:'translation',ok:false,count:6,count_ar:0}))).toMatchObject({title:'6 نصوص لسه مش مترجمة',detail:'هتظهر بالعربي في الصفحة الإنجليزي',action:'ترجم'});
  expect(itemView(item({id:'phone',value:'01067790350',wa:'201067790350'}))).toMatchObject({title:'رقم الواتساب للعملاء:',value:'01067790350',action:'جرّب'});
  expect(itemView(item({id:'pages',level:'must',ok:false,missing:['product']}))).toMatchObject({title:'صفحة المنتج ناقصة',action:'صلّح',tone:'must'});
  expect(itemView(item({id:'links',ok:false,count:3}))).toMatchObject({title:'3 لينكات مش وراها صفحة',action:'صلّح'});
  expect(itemView(item({id:'prices',ok:false}))).toMatchObject({title:'الأسعار مقفولة'});
  expect(itemView(item({id:'services',level:'must',ok:false,catalog:false,fix:{kind:'erp',path:'/settings/services'}}))).toMatchObject({title:'الخدمات مقفولة في الإعدادات',action:'افتح الإعدادات'});
  expect(itemView(item({id:'services',ok:false,module:false,catalog:false,fix:{kind:'erp',path:'/modules'}}))).toMatchObject({title:'«الخدمات» مقفولة',tone:'warn',action:'افتح الوحدات'});
  expect(itemView(item({id:'services',ok:false,catalog:true,existing:2,fix:null}))).toMatchObject({title:'مفيش خدمات ظاهرة في الموقع',tone:'warn',action:''});
  expect(itemView(item({id:'services',ok:false,catalog:true,count:1,existing:3,left:2,fix:{kind:'action',action:'services'}}))).toMatchObject({title:'خدمات مش ظاهرة في الموقع: 2',tone:'warn',action:'اعرضها في الموقع'});
  // The owner doesn't want them there: said as his choice, with the way back.
  expect(itemView(item({id:'services',ok:true,off:true,catalog:true,existing:2,fix:{kind:'action',action:'services'}}))).toMatchObject({title:'خدماتك مش هتظهر في الموقع',tone:'ok',action:'اعرضها في الموقع',detail:'زي ما اخترت. تقدر تعرضها في أي وقت.'});
  expect(itemView(item({id:'services',ok:true,off:true,in_menu:true,catalog:false,existing:2,fix:{kind:'erp',path:'/settings/services'}}))).toMatchObject({action:'افتح الإعدادات',detail:'زي ما اخترت. صفحة «الخدمات» لسه في القائمة.'});
  expect(itemView(item({id:'services',ok:true,off:true,in_menu:false,taken_out:true,catalog:true,existing:2,fix:{kind:'action',action:'services'}}))).toMatchObject({detail:'زي ما اخترت. صفحة «الخدمات» مش في القائمة، ومحتواها زي ما هو.'});
  // A site built without services: the tap says what will show.
  expect(itemView(item({id:'services',level:'must',ok:false,catalog:true,existing:2,agree:true,fix:{kind:'action',action:'services'}})).detail).toBe('خدماتك في الدعم الفني: 2. هتظهر للناس بأساميها ووصفها وأسعارها.');
  // No service at all: add one. Some, added after the site was built: one tap shows them.
  expect(itemView(item({id:'services',level:'must',ok:false,catalog:true,existing:0,fix:{kind:'erp',path:'/helpdesk'}}))).toMatchObject({title:'ضيف خدمة واحدة على الأقل',action:'ضيف خدمة'});
  expect(itemView(item({id:'services',level:'must',ok:false,catalog:true,existing:2,fix:{kind:'action',action:'services'}}))).toMatchObject({title:'خدماتك لسه مش ظاهرة في الموقع',action:'اعرضها في الموقع'});
  expect(itemView(item({id:'offsite',level:'must',ok:false,count:1,page:'من إحنا'}))).toMatchObject({title:'صفحة «من إحنا» فيها لينك لبرّه موقعك',tone:'must',action:'صلّح'});
 });
 it('names the sections that still have our example text, in the language the owner reads',()=>{
  const reviews={ar:'قالوا عننا',en:'What customers say'},faq={ar:'أسئلة بتتسأل كتير',en:'Common questions'};
  const row=(count:number,titles:CheckItem['titles'])=>itemView(item({id:'sample_text',ok:false,count,titles}));
  setUILang('ar');
  expect(row(1,[reviews])).toMatchObject({title:'قسم «قالوا عننا» لسه فيه كلام المثال',detail:'اكتب كلامك مكانه، أو امسح القسم',action:'اكتب كلامك',tone:'warn'});
  expect(row(2,[reviews,faq])).toMatchObject({title:'قسمين لسه فيهم كلام المثال',detail:'«قالوا عننا»، «أسئلة بتتسأل كتير»'});
  expect(row(1,[{}])).toMatchObject({title:'قسم واحد لسه فيه كلام المثال',detail:'اكتب كلامك مكانه، أو امسح القسم'});
  setUILang('en');
  expect(row(1,[reviews])).toMatchObject({title:'The section “What customers say” still has our example text',action:'Write your own'});
  expect(row(3,[reviews,{ar:'مواعيدنا'},{}])).toMatchObject({title:'3 sections still have our example text',detail:'“What customers say”, “مواعيدنا”'});
 });
 it('puts what stops publishing first and leaves the rest in its order',()=>{
  const list=[item({id:'products',ok:true}),item({id:'photos',ok:false,level:'can_wait'}),item({id:'google',ok:true,level:'must'}),item({id:'reviews',ok:false,level:'must'})];
  expect(inOrder(list).map(i=>i.id)).toEqual(['reviews','products','photos','google']);
 });
 it('stops at our example text in a customer’s place, and only says so when it is out already',()=>{
  const row=(level:'must'|'can_wait',titles:CheckItem['titles'])=>itemView(item({id:'reviews',level,ok:false,count:1,titles}));
  setUILang('ar');
  expect(row('must',[{ar:'قالوا عننا',en:'What customers say'}])).toMatchObject({title:'قسم «قالوا عننا» فيه كلام مثال مكان كلام العملاء',detail:'اكتب كلام عميل حقيقي واسمه، أو امسح القسم، وبعدين انشر',action:'افتح القسم',tone:'must'});
  expect(row('can_wait',[{}])).toMatchObject({title:'في كلام مثال مكان كلام العملاء',detail:'العملاء مش بيشوفوه. اكتب كلام عميل حقيقي واسمه، أو امسح القسم',tone:'warn'});
  setUILang('en');
  expect(row('must',[{ar:'قالوا عننا',en:'What customers say'}])).toMatchObject({title:'The section “What customers say” has example text where customers’ words belong',action:'Open the section'});
 });
 it('and in English',()=>{
  setUILang('en');
  expect(itemView(item({id:'translation',ok:false,count:6}))).toMatchObject({title:'6 texts are not translated yet',detail:'Shown in Arabic on the English page',action:'Translate'});
  expect(itemView(item({id:'pages',count:9,pending:9}))).toMatchObject({title:'Pages ready: 9',detail:'9 of them go out now'});
 });
 it('opens the right screen to fix it',()=>{
  expect(fixHref(item({ok:false,fix:{kind:'erp',path:'/products'}}),'/studio-preview.html')).toEqual({href:'/products',newTab:true});
  expect(fixHref(item({id:'translation',ok:false,fix:{kind:'advanced',page_id:'pg-1'}}),'/studio-preview.html')).toEqual({href:'/studio-preview.html?page=pg-1&view=publish',newTab:false});
  expect(fixHref(item({id:'links',ok:false,fix:{kind:'advanced',page_id:null}}),'/studio-preview.html')).toEqual({href:'/studio-preview.html?mode=advanced&view=publish',newTab:false});
  expect(fixHref(item({ok:false,fix:{kind:'simple',screen:'answers'}}),'/x')).toBeNull();
  expect(fixHref(item({id:'phone',wa:'201067790350',fix:{kind:'simple',screen:'answers'}}),'/x')!.href).toMatch(/^https:\/\/wa\.me\/201067790350\?text=/);
 });
});

describe('sharing',()=>{
 it('builds the WhatsApp message and the Facebook link around the public address',()=>{
  setUILang('ar');
  const s=shareLinks('https://wirya-c.allmizan.live/site/wirya/','وريا');
  expect(decodeURIComponent(s.whatsapp.split('text=')[1])).toBe('ده موقع وريا: اطلب أونلاين والدفع عند الاستلام https://wirya-c.allmizan.live/site/wirya/');
  expect(s.facebook).toBe('https://www.facebook.com/sharer/sharer.php?u=https%3A%2F%2Fwirya-c.allmizan.live%2Fsite%2Fwirya%2F');
 });
});
