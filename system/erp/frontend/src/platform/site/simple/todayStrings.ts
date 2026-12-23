// «النهارده في موقعك»'s words (ADR-017 A1), Arabic first with English beside it. They join
// SIMPLE_STRINGS (simpleStrings.ts), so the language switch and the coverage test are the same.
export const TODAY_STRINGS:Record<string,string>={
 // the screen and its card
 'النهارده في موقعك':'Today on your site','افتح الطلبات والرسايل':'Open orders and messages','مفيش جديد':'Nothing new',
 'من آخر مرة فتحت':'since you last looked','في آخر {n} أيام':'in the last {n} days',
 'بنجيب اللي وصلك…':'Getting what came in…','مقدرناش نجيب اللي وصلك. جرّب تاني.':'We could not load what came in. Try again.',
 'الحساب ده مش من حقه يشوف طلبات الموقع ورسايله. اطلب من صاحب المحل.':'This account may not see the site’s orders and messages. Ask the shop owner.',
 'اللي وصلك من الموقع':'What came in from your site',
 'لسه مفيش حاجة وصلت':'Nothing has come in yet','مفيش حاجة هنا دلوقتي':'Nothing here right now',
 'أول ما حد يطلب أو يبعت رسالة أو يطلب خدمة من موقعك، هتلاقيه هنا على طول. ابعت لينك موقعك لعملائك على واتساب.':'As soon as someone orders, sends a message or asks for a service on your site, you’ll find it here. Send your site’s link to your customers on WhatsApp.',
 'بنعرض آخر {n} أيام، وأي حاجة لسه مستنياك مهما كان تاريخها.':'Showing the last {n} days, and anything still waiting on you, however old.',
 'حدّث':'Refresh','ارجع للتعديل':'Back to editing','شوف الطلبات والرسايل':'See orders and messages','النهارده':'Today','النهارده: {n} جديد':'Today: {n} new',
 // kinds and sections
 'طلب':'Order','طلب خدمة':'Service request','رسالة تواصل':'Contact message','متابعة جهاز':'Repair check',
 'الطلبات':'Orders','طلبات الخدمة':'Service requests','الرسايل':'Messages','متابعة الصيانة':'Repair tracking',
 'طلبات الموقع مش ظاهرة للحساب ده. اطلب من صاحب المحل.':'Site orders are hidden from this account. Ask the shop owner.',
 'طلبات الخدمة مش ظاهرة للحساب ده. اطلب من صاحب المحل صلاحية الدعم الفني.':'Service requests are hidden from this account. Ask the shop owner for Help Desk access.',
 'رسايل الموقع مش ظاهرة للحساب ده. اطلب من صاحب المحل.':'Site messages are hidden from this account. Ask the shop owner.',
 'متابعة الصيانة مش ظاهرة للحساب ده. اطلب من صاحب المحل.':'Repair tracking is hidden from this account. Ask the shop owner.',
 // statuses
 'مستني تأكيدك':'Waiting for you to confirm','مؤكد':'Confirmed','بيتحضّر':'Being prepared','في الطريق':'On the way','اتسلّم':'Delivered','ملغي':'Cancelled',
 'مستني تكلمه':'Waiting for your call','اتكلمنا معاه':'Contacted','مقفول':'Closed','لسه ما اتقرتش':'Not read yet','اتقرت':'Read',
 'تم الاستلام':'Received','الفحص والتشخيص':'Diagnosis','بانتظار قطع غيار':'Waiting for parts','جارٍ الإصلاح':'Repairing','جاهز للاستلام':'Ready for pickup','تم التسليم':'Delivered',
 'اتدفع':'Paid',
 // the steps
 'أكّد الطلب':'Confirm the order','ابدأ التحضير':'Start preparing','خرج للتوصيل':'Out for delivery','العميل استلمه':'Customer received it',
 'اتكلمت معاه':'I contacted them','علّمها اتقرت':'Mark as read',
 'اتأكد الطلب':'Order confirmed','الطلب بيتحضّر':'Order is being prepared','الطلب خرج للتوصيل':'Order is out for delivery','الطلب اتسلّم':'Order delivered',
 'اتسجّل إنك كلمته':'Recorded that you contacted them','اتعلّمت إنها اتقرت':'Marked as read',
 'بنسجّل…':'Saving…','مقدرناش نغيّر الحالة. جرّب تاني.':'We could not change the status. Try again.',
 'الحساب ده مش من حقه يغيّر ده. اطلب من صاحب المحل.':'This account may not change this. Ask the shop owner.',
 // each card
 'جديد':'New','رسالة من الموقع':'Message from the site','كلّم العميل على واتساب':'WhatsApp the customer',
 'الرقم مش كامل عشان واتساب':'The number is too short for WhatsApp','العميل ما سابش رقم':'The customer left no number','افتح في ميزان':'Open in Mizan',
 'العميل فتح صفحة المتابعة':'The customer checked the tracking page','العميل فتح صفحة المتابعة {n} مرات':'The customer checked the tracking page {n} times',
 'دلوقتي':'just now','من دقيقة':'1 min ago','من دقيقتين':'2 min ago','من {n} دقايق':'{n} min ago','من {n} دقيقة':'{n} min ago','النهارده {time}':'today {time}','امبارح {time}':'yesterday {time}',
 '{items} و{n} كمان':'{items} and {n} more',
 // counted phrases (todayModel.TODAY_COUNTS)
 'طلب جديد':'one new order','طلبين جداد':'two new orders','{n} طلبات جديدة':'{n} new orders','{n} طلب جديد':'{n} new orders',
 'طلب خدمة جديد':'one new service request','طلبين خدمة جداد':'two new service requests','{n} طلبات خدمة جديدة':'{n} new service requests','{n} طلب خدمة جديد':'{n} new service requests',
 'رسالة جديدة':'one new message','رسالتين جداد':'two new messages','{n} رسايل جديدة':'{n} new messages','{n} رسالة جديدة':'{n} new messages',
 'عميل سأل على جهازه':'one customer checked their device','عميلين سألوا على أجهزتهم':'two customers checked their devices',
 '{n} عملاء سألوا على أجهزتهم':'{n} customers checked their devices','{n} عميل سألوا على أجهزتهم':'{n} customers checked their devices',
 'طلب مستني تأكيدك':'one order waits for you to confirm','طلبين مستنيين تأكيدك':'two orders wait for you to confirm',
 '{n} طلبات مستنية تأكيدك':'{n} orders wait for you to confirm','{n} طلب مستني تأكيدك':'{n} orders wait for you to confirm',
};
