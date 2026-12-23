import {describe,it,expect,afterEach} from 'vitest';
import {setUILang,t} from '../studio/uiStrings';
import {SIMPLE_STRINGS} from './simpleStrings';
import {TODAY_STRINGS} from './todayStrings';
import {ASK_OWNER,KIND_LABEL,SECTION_LABEL,TODAY_COUNTS,afterStep,linesText,money,newLines,newTotal,nextAction,sinceText,statusText,waLink,waitingLine,whenText,
 type OrderItem} from './todayModel';
import {message,order,request,tracking} from './todayFixture';

afterEach(()=>setUILang('en'));

function textOf(href:string|null){return href?decodeURIComponent(href.split('?text=')[1]??''):''}

describe('the WhatsApp chat with the customer',()=>{
 it('opens the customer’s number with an Arabic message that names the order',()=>{
  const href=waLink(order,'وريا',true)!;
  expect(href.startsWith('https://wa.me/201012345678?text=')).toBe(true);
  expect(textOf(href)).toBe('أهلاً منى علي، معاك وريا. بخصوص طلبك رقم ORD-202612-4919 من موقعنا.');
 });
 it('names the service request, the device and the code, and greets a message',()=>{
  expect(textOf(waLink(request,'وريا',true))).toBe('أهلاً كريم، معاك وريا. بخصوص طلبك ENQ-0A1B2C3D4E (صيانة لابتوب) من موقعنا.');
  expect(textOf(waLink(tracking,'وريا',true))).toBe('أهلاً حسن، معاك وريا. بخصوص جهازك لابتوب Dell (كود المتابعة MNT-ABCD2345).');
  expect(textOf(waLink(message,'',true))).toBe('أهلاً سارة. وصلتنا رسالتك من موقعنا.');
 });
 it('writes English only for an English-only site, and offers nothing without a number',()=>{
  expect(textOf(waLink(order,'Wirya',false))).toBe('Hello منى علي, this is Wirya. About your order ORD-202612-4919 from our website.');
  expect(waLink({...order,wa:null},'وريا',true)).toBeNull();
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
  expect(money(1855,'ar')).toBe('1,855 ج.م');
  expect(money(1855.5,'en')).toBe('EGP 1,855.5');
  setUILang('ar');
  expect(linesText(order.lines)).toBe('رامة 8 جيجا، ماوس M90 × 2');
  expect(linesText([...order.lines,{name:'فلاشة',qty:1},{name:'شاحن',qty:1}])).toBe('رامة 8 جيجا، ماوس M90 × 2، فلاشة و1 كمان');
  setUILang('en');
  expect(linesText(order.lines)).toBe('رامة 8 جيجا, ماوس M90 × 2');
 });
 it('gives every word its own English',()=>{
  setUILang('en');
  for(const [ar,en] of Object.entries(TODAY_STRINGS)){expect(en.trim(),ar).not.toBe('');expect(t(ar),ar).toBe(en)}
  const data=[...Object.values(KIND_LABEL),...Object.values(SECTION_LABEL),...Object.values(ASK_OWNER),...Object.values(TODAY_COUNTS).flat()];
  for(const ar of data)expect(ar in SIMPLE_STRINGS,ar).toBe(true);
  for(const i of [order,request,message,tracking])expect(statusText(i)).not.toMatch(/[\u0600-\u06FF]/);
 });
});
