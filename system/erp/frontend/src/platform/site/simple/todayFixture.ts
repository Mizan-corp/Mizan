// One of each kind «اللي وصلك من موقعك» lists, shaped like GET /site/simple/today's items
// (test_simple_today_pg.py pins the same fields on the server).
import type {ReadyMessages} from '@app/components/CustomerMessages';
import type {MessageItem,OrderItem,RequestItem,TrackingItem} from './todayModel';

// An order's messages as the server writes them (platform/site/order_messages.py).
const said=(id:string,name:string,name_en:string,text:string,text_en:string)=>({id,name,name_en,text:`أهلاً منى علي، معاك وريا. ${text}`,text_en:`Hello منى علي, this is Wirya. ${text_en}`});
const about=said('order.about','تواصل عادي','Just get in touch','بخصوص طلبك رقم ORD-202612-4919 من موقعنا.','About your order ORD-202612-4919 from our website.');
const received=said('order.received','وصلنا الطلب','We got it','طلبك وصلنا، ورقمه ORD-202612-4919.','We got your order ORD-202612-4919.');
const confirmed=said('order.confirmed','اتأكد الطلب','Order confirmed','طلبك رقم ORD-202612-4919 اتأكد.','Your order ORD-202612-4919 is confirmed.');
export const orderMessages:ReadyMessages={whatsapp:'201012345678',lang:'ar',suggested:'order.received',consent:null,items:[received,about]};
export const confirmedMessages:ReadyMessages={...orderMessages,suggested:'order.confirmed',items:[confirmed,received,about]};
export const order:OrderItem={kind:'order',id:'o1',ref:'ORD-202612-4919',at:'2026-12-23T09:10:00+00:00',new:true,status:'pending',next:'confirmed',waiting:true,
 name:'منى علي',phone:'01012345678',wa:'201012345678',amount:'1855.00',payment:'cod',paid:false,address:'مدينة نصر',note:null,messages:orderMessages,
 lines:[{name:'رامة 8 جيجا',qty:1},{name:'ماوس M90',qty:2}]};
export const request:RequestItem={kind:'request',id:'r1',ref:'ENQ-0A1B2C3D4E',at:'2026-12-23T09:20:00+00:00',new:true,status:'new',next:'contacted',waiting:true,
 name:'كريم',phone:'0111 222 3333',wa:'201112223333',service:'صيانة لابتوب',note:'الشاشة مش بتنور'};
export const message:MessageItem={kind:'message',id:'m1',ref:null,at:'2026-12-23T09:30:00+00:00',new:false,status:'unread',next:'read',waiting:true,
 name:'سارة',phone:'01223344556',wa:'201223344556',email:'',message:'عندكم شاحن HP؟',page:'contact'};
export const tracking:TrackingItem={kind:'tracking',id:'l1',ref:'MNT-ABCD2345',at:'2026-12-23T09:40:00+00:00',new:true,status:'repairing',next:null,waiting:false,
 name:'حسن',phone:'01099887766',wa:'201099887766',device:'لابتوب Dell',times:2,request_id:'q1'};
