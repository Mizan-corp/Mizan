// One of each kind «اللي وصلك من موقعك» lists, shaped like GET /site/simple/today's items
// (test_simple_today_pg.py pins the same fields on the server).
import type {MessageItem,OrderItem,RequestItem,TrackingItem} from './todayModel';

export const order:OrderItem={kind:'order',id:'o1',ref:'ORD-202612-4919',at:'2026-12-23T09:10:00+00:00',new:true,status:'pending',next:'confirmed',waiting:true,
 name:'منى علي',phone:'01012345678',wa:'201012345678',amount:'1855.00',payment:'cod',paid:false,address:'مدينة نصر',note:null,
 lines:[{name:'رامة 8 جيجا',qty:1},{name:'ماوس M90',qty:2}]};
export const request:RequestItem={kind:'request',id:'r1',ref:'ENQ-0A1B2C3D4E',at:'2026-12-23T09:20:00+00:00',new:true,status:'new',next:'contacted',waiting:true,
 name:'كريم',phone:'0111 222 3333',wa:'201112223333',service:'صيانة لابتوب',note:'الشاشة مش بتنور'};
export const message:MessageItem={kind:'message',id:'m1',ref:null,at:'2026-12-23T09:30:00+00:00',new:false,status:'unread',next:'read',waiting:true,
 name:'سارة',phone:'01223344556',wa:'201223344556',email:'',message:'عندكم شاحن HP؟',page:'contact'};
export const tracking:TrackingItem={kind:'tracking',id:'l1',ref:'MNT-ABCD2345',at:'2026-12-23T09:40:00+00:00',new:true,status:'repairing',next:null,waiting:false,
 name:'حسن',phone:'01099887766',wa:'201099887766',device:'لابتوب Dell',times:2,request_id:'q1'};
