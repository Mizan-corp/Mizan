import {describe,it,expect,afterEach} from 'vitest';
import {setUILang,t} from '../studio/uiStrings';
import {SIMPLE_STRINGS} from './simpleStrings';
import {TODAY_STRINGS} from './todayStrings';
import {ASK_OWNER,KIND_LABEL,NEW_BADGE,REPLY_LABEL,SECTION_LABEL,TODAY_COUNTS,afterStep,countsOf,coverText,defaultReply,linesText,money,needsYou,newLines,newTotal,nextAction,replyIds,replyLang,replyText,sinceText,statusText,waLink,waitingLine,waitingLines,whenText,
 type OrderItem} from './todayModel';
import {message,order,request,tracking} from './todayFixture';

afterEach(()=>setUILang('en'));

function textOf(href:string|null){return href?decodeURIComponent(href.split('?text=')[1]??''):''}

describe('the WhatsApp chat with the customer',()=>{
 const shop={ar:'وريا',en:'Wirya'};
 it('opens the customer’s number with an Arabic message that names the order',()=>{
  const href=waLink(order,shop,'ar','about')!;
  expect(href.startsWith('https://wa.me/201012345678?text=')).toBe(true);
  expect(textOf(href)).toBe('أهلاً منى علي، معاك وريا. بخصوص طلبك رقم ORD-202612-4919 من موقعنا.');
  expect(waLink({...order,wa:null},shop,'ar')).toBeNull();
 });
 it('writes in the customer’s language: theirs when they wrote letters, the site’s otherwise',()=>{
  expect(replyLang({...order,lang:'en'},true)).toBe('en');
  expect(replyLang({...order,lang:'ar'},false)).toBe('ar');
  expect(replyLang({...order,lang:null},true)).toBe('ar');
  expect(replyLang({...order,lang:null},false)).toBe('en');
  // The English message carries the shop's English name.
  expect(replyText({...order,name:'Ammar Mohamed',lang:'en'},'about','en',shop)).toBe('Hello Ammar Mohamed, this is Wirya. About your order ORD-202612-4919 from our website.');
  expect(replyText(order,'about','en',{ar:'وريا'})).toBe('Hello منى علي, this is وريا. About your order ORD-202612-4919 from our website.');
 });
 it('offers ready replies per kind, the one that fits first',()=>{
  expect(replyIds(order)).toEqual(['received','confirmed','out','pickup','about']);
  expect(replyIds(request)).toEqual(['about','received','call']);
  expect(replyIds(message)).toEqual(['about','thanks']);
  expect(replyIds(tracking)).toEqual(['about','ready']);
  expect(defaultReply(order)).toBe('received');
  expect(defaultReply({...order,status:'completed'})).toBe('about');
  expect(defaultReply({...order,status:'confirmed'})).toBe('confirmed');
  expect(defaultReply({...order,status:'out_for_delivery'})).toBe('out');
  expect(defaultReply({...order,status:'out_for_delivery',delivery:'pickup'})).toBe('pickup');
  expect(defaultReply(request)).toBe('received');
  expect(defaultReply({...request,status:'contacted'})).toBe('call');
  expect(defaultReply({...tracking,status:'ready'})).toBe('ready');
  for(const id of ['about','confirmed','out','pickup','received','call','thanks','ready'] as const)expect(REPLY_LABEL[id] in SIMPLE_STRINGS,id).toBe(true);
 });
 it('says each reply in Arabic and English, with what is due on delivery',()=>{
  expect(replyText(order,'received','ar',shop)).toBe('أهلاً منى علي، معاك وريا. طلبك وصلنا، ورقمه ORD-202612-4919، والمطلوب عند الاستلام 1,855 ج.م. هنراجعه ونأكّده معاك قريب.');
  expect(replyText({...order,paid:true},'received','en',shop)).toBe('Hello منى علي, this is Wirya. We got your order ORD-202612-4919. We will review it and confirm it with you soon.');
  expect(replyText(order,'confirmed','ar',shop)).toBe('أهلاً منى علي، معاك وريا. طلبك رقم ORD-202612-4919 اتأكد وبنجهّزه، وهنبلّغك أول ما يخرج.');
  expect(replyText(order,'out','ar',shop)).toBe('أهلاً منى علي، معاك وريا. طلبك رقم ORD-202612-4919 خرج للتوصيل وهيوصلك قريب. المطلوب عند الاستلام 1,855 ج.م.');
  expect(replyText({...order,paid:true},'out','en',shop)).toBe('Hello منى علي, this is Wirya. Your order ORD-202612-4919 is out for delivery and will reach you soon.');
  expect(replyText(order,'pickup','en',shop)).toBe('Hello منى علي, this is Wirya. Your order ORD-202612-4919 is ready. You can pick it up whenever suits you. Amount due on pickup: 1,855 EGP.');
  expect(replyText(request,'received','ar',shop)).toBe('أهلاً كريم، معاك وريا. وصلنا طلبك ENQ-0A1B2C3D4E (صيانة لابتوب) من موقعنا، وهنراجعه ونرد عليك.');
  expect(replyText(request,'call','en',shop)).toBe('Hello كريم, this is Wirya. About your request ENQ-0A1B2C3D4E (صيانة لابتوب): we will call you soon. When suits you?');
  expect(replyText(tracking,'ready','ar',shop)).toBe('أهلاً حسن، معاك وريا. جهازك لابتوب Dell (كود المتابعة MNT-ABCD2345) جاهز، تقدر تيجي تستلمه.');
  expect(replyText(message,'about','ar','')).toBe('أهلاً سارة. وصلتنا رسالتك من موقعنا.');
  expect(textOf(waLink(request,shop,'ar','call'))).toBe(replyText(request,'call','ar',shop));
 });
});

describe('the counts follow the list',()=>{
 it('drop as the owner deals with items, with no reload',()=>{
  const sections={orders:{allowed:true,new:9,waiting:9},requests:{allowed:true,new:9,waiting:9},messages:{allowed:true,new:9,waiting:9},tracking:{allowed:false}};
  const items=[order,request,message,{...tracking,new:false}];
  let c=countsOf({sections,items});
  expect(c.sections.orders).toMatchObject({new:1,waiting:1});
  expect(c.sections.tracking).toEqual({allowed:false});
  setUILang('ar');
  expect(waitingLines(c)).toEqual(['طلب مستني تأكيدك','طلب خدمة مستني مكالمتك','رسالة لسه ما اتقرتش']);
  const done=[afterStep(order,'confirmed'),afterStep(request,'contacted'),afterStep(message,'read')];
  c=countsOf({sections,items:done});
  expect([c.sections.orders?.new,c.sections.orders?.waiting,c.sections.requests?.waiting,c.sections.messages?.new,c.sections.messages?.waiting]).toEqual([0,0,0,0,0]);
  expect(newLines(c)).toEqual([]);
  expect(waitingLines(c)).toEqual([]);
  expect(needsYou(done[0])).toBe(false);
 });
 it('agree in gender and say honestly what the list covers',()=>{
  setUILang('ar');
  expect(NEW_BADGE).toEqual({order:'جديد',request:'جديد',message:'جديدة',tracking:'جديدة'});
  expect(waitingLines({sections:{messages:{allowed:true,waiting:2},requests:{allowed:true,waiting:5}}})).toEqual(['5 طلبات خدمة مستنية مكالمتك','رسالتين لسه ما اتقروش']);
  expect(coverText({window_days:7})).toBe('آخر 7 أيام، واللي لسه مستنيك');
  setUILang('en');
  expect(coverText({window_days:7})).toBe('The last 7 days, and what still waits on you');
  expect(t(NEW_BADGE.message)).toBe('New');
 });
});

describe('one tap to the next step',()=>{
 it('walks an order through the Website tab’s own lifecycle',()=>{
  setUILang('ar');
  expect(nextAction(order)).toEqual({to:'confirmed',label:'أكّد الطلب',done:'اتأكد الطلب'});
  let o=afterStep(order,'confirmed') as OrderItem;
  expect([o.status,o.next,statusText(o)]).toEqual(['confirmed','preparing','مؤكد']);
  o=afterStep(o,'preparing') as OrderItem;
  expect(nextAction(o)?.label).toBe('خرج للتوصيل');
  o=afterStep(afterStep(o,'out_for_delivery'),'completed') as OrderItem;
  expect([o.next,o.paid,o.waiting,statusText(o)]).toEqual([null,true,false,'اتسلّم']);
  expect(nextAction(o)).toBeNull();
 });
 it('follows the shop’s stages: a hidden one is skipped and a renamed one reads its new name (ERP-GAPS G3)',()=>{
  const names={confirmed:{name:'اتأكد',name_en:'Accepted'},ready:{name:'جاهز للاستلام',name_en:'Ready for pickup'}};
  const own={...order,path:['confirmed','ready','completed'],names} as OrderItem;
  setUILang('ar');
  let o=afterStep(own,'confirmed') as OrderItem;
  expect([o.status,o.next,statusText(o)]).toEqual(['confirmed','ready','اتأكد']);
  expect(nextAction(o)).toEqual({to:'ready',label:'انقله لـ «جاهز للاستلام»',done:'اتنقل الطلب'});
  setUILang('en');
  expect(statusText(o)).toBe('Accepted');
  expect(nextAction(o)?.label).toBe('Move it to “Ready for pickup”');
  setUILang('ar');
  o=afterStep(afterStep(o,'ready'),'completed') as OrderItem;
  expect([o.next,o.path,o.waiting]).toEqual([null,[],false]);
  expect(afterStep(own,'cancelled').next).toBeNull();
 });
 it('records a call on a request and a read message, and offers nothing on a tracking check',()=>{
  setUILang('ar');
  expect(nextAction(request)?.label).toBe('اتكلمت معاه');
  expect(statusText(afterStep(request,'contacted'))).toBe('اتكلمنا معاه');
  expect(nextAction(message)?.label).toBe('علّمها اتقرت');
  expect(statusText(afterStep(message,'read'))).toBe('اتقرت');
  expect(nextAction(tracking)).toBeNull();
  expect(statusText(tracking)).toBe('جارٍ الإصلاح');
  // An employee without Help Desk rights gets no step from the server.
  expect(nextAction({...request,next:null})).toBeNull();
 });
});

describe('the words',()=>{
 it('counts in the owner’s Arabic and in English',()=>{
  setUILang('ar');
  const s={orders:{allowed:true,new:1,waiting:2},requests:{allowed:true,new:2},messages:{allowed:true,new:11},tracking:{allowed:false}};
  expect(newLines({sections:s})).toEqual(['طلب جديد','طلبين خدمة جداد','11 رسالة جديدة']);
  expect(newTotal({sections:s})).toBe(14);
  expect(waitingLine({sections:s})).toBe('طلبين مستنيين تأكيدك');
  expect(newLines({sections:{orders:{allowed:true,new:5}}})).toEqual(['5 طلبات جديدة']);
  setUILang('en');
  expect(newLines({sections:s})).toEqual(['one new order','two new service requests','11 new messages']);
  expect(sinceText({since:null,window_days:7})).toBe('in the last 7 days');
  expect(sinceText({since:'2026-12-23T08:00:00Z',window_days:7})).toBe('since you last looked');
 });
 it('says when, short, in Latin digits',()=>{
  setUILang('ar');
  const now=new Date('2026-12-23T12:00:00');
  expect(whenText(new Date('2026-12-23T11:59:40').toISOString(),now,'ar')).toBe('دلوقتي');
  expect(whenText(new Date('2026-12-23T11:35:00').toISOString(),now,'ar')).toBe('من 25 دقيقة');
  expect(whenText(new Date('2026-12-23T11:59:00').toISOString(),now,'ar')).toBe('من دقيقة');
  expect(whenText(new Date('2026-12-23T11:55:00').toISOString(),now,'ar')).toBe('من 5 دقايق');
  expect(whenText(new Date('2026-12-23T09:05:00').toISOString(),now,'ar')).toMatch(/^النهارده 9:05/);
  expect(whenText(new Date('2026-12-22T21:00:00').toISOString(),now,'ar')).toMatch(/^امبارح /);
  expect(whenText(null,now,'ar')).toBe('');
  setUILang('en');
  expect(whenText(new Date('2026-12-23T11:35:00').toISOString(),now,'en')).toBe('25 min ago');
 });
 it('shows money and the order lines plainly',()=>{
  expect(money('1855.00','ar')).toBe('1,855 ج.م');
  // The API's exact text (sf5 follow-up 2): the piastres in two digits when there are some.
  expect(money('1855.50','en')).toBe('1,855.50 EGP');
  expect(money('265.00','en')).toBe('265 EGP');
  expect(money('315.00','ar')).toBe('315 ج.م');
  setUILang('ar');
  expect(linesText(order.lines)).toBe('رامة 8 جيجا، ماوس M90 × 2');
  expect(linesText([...order.lines,{name:'فلاشة',qty:1},{name:'شاحن',qty:1}])).toBe('رامة 8 جيجا، ماوس M90 × 2، فلاشة و1 كمان');
  setUILang('en');
  expect(linesText(order.lines)).toBe('رامة 8 جيجا, ماوس M90 × 2');
  // E1-06: a line's English name on the English screen; a line with none keeps its name.
  const both=[{name:'رامة 8 جيجا',name_en:'8 GB RAM',qty:1},{name:'ماوس M90',name_en:null,qty:2}];
  expect(linesText(both)).toBe('8 GB RAM, ماوس M90 × 2');
  setUILang('ar');
  expect(linesText(both)).toBe('رامة 8 جيجا، ماوس M90 × 2');
 });
 it('gives every word its own English',()=>{
  setUILang('en');
  for(const [ar,en] of Object.entries(TODAY_STRINGS)){expect(en.trim(),ar).not.toBe('');expect(t(ar),ar).toBe(en)}
  const data=[...Object.values(KIND_LABEL),...Object.values(SECTION_LABEL),...Object.values(ASK_OWNER),...Object.values(TODAY_COUNTS).flat()];
  for(const ar of data)expect(ar in SIMPLE_STRINGS,ar).toBe(true);
  for(const i of [order,request,message,tracking])expect(statusText(i)).not.toMatch(/[\u0600-\u06FF]/);
 });
});
