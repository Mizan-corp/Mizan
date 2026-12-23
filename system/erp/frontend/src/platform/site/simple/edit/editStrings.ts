// The on-page editor's words (ADR-017 Phase 4): Arabic first (the key), English beside it, from the
// approved mockup (studio-simple/chrome.js). They join the Studio's one catalogue like
// SIMPLE_STRINGS, so the same AR/EN switch and fallback rules apply.
import {addStrings} from '../../studio/uiStrings';
import {t,tf} from '../simpleStrings';

export const EDIT_STRINGS:Record<string,string>={
 // frame
 'ده موقعك زي ما العميل هيشوفه. دوس على أي كلام أو صورة أو منتج عشان تغيّره. العلامات والزراير الخضرا دي ليك انت بس، والعميل مش بيشوفها. كل حاجة بتتحفظ لوحدها.':'This is your site as customers see it. Tap any text, photo or product to change it. The green marks and buttons are only for you; customers don’t see them. Everything saves by itself.',
 'فهمت':'Got it','بتعدّل النسخة':'Editing','ناقص':'missing','{n} ناقص':'{n} missing',
 'الصفحة':'Page',
 'شوفه زي العميل':'View as customer','ارجع للتعديل':'Back to editing',
 'بيتحفظ…':'Saving…','اتحفظ':'Saved','اتحفظ · {status}':'Saved · {status}',
 'مقدرناش نحفظ آخر تعديل':'We could not save the last change',
 'الصفحة اتغيّرت من مكان تاني':'The page changed somewhere else',
 'الصفحة دي اتعدّلت من مكان تاني (الوضع المتقدّم أو جهاز تاني)، فمحفظناش آخر تعديل هنا عشان منمسحش شغلك. افتحها تاني عشان تشوف آخر نسخة.':'This page was changed somewhere else (advanced mode or another device), so we did not save the last change here, to avoid overwriting that work. Open it again to see the latest version.',
 'افتحها تاني':'Open it again',
 'بنجهّز الصفحة…':'Getting the page ready…',
 // the section bar
 'اسحب':'Drag','لفوق':'Up','لتحت':'Down','امسح':'Delete','اقفل':'Close',
 'جزء أساسي من الصفحة':'A fixed part of this page',
 'اتمسح القسم':'Section deleted','رجّعه':'Undo','اتنقل القسم':'Section moved',
 'منتجات الفئة':'Category products','الخدمات':'Services',
 'طلب خدمة':'Service request','رسالة':'Message form','تتبع الصيانة':'Repair tracking','حسابي':'Account',
 'بانر':'Banner',
 // taps that are not this page's
 'ده جاي من بيانات المحل، ومش بيتكتب هنا.':'This comes from the shop’s data; it is not written here.',
 'ده جزء من كل الصفحات (أول الصفحة وآخرها)، مش من الصفحة دي.':'This belongs to every page (the top and bottom of the site), not to this one.',
 'افتح الصفحة':'Open the page',
 // text sheet
 'العنوان':'Title','انسخ من العربي':'Copy from Arabic',
 'لسه مكتوبش بالإنجليزي. الصفحة الإنجليزي هتعرض العربي لحد ما تكتبه، ومش هيوقف حاجة.':'Not written in English yet. The English page shows the Arabic until you write it; nothing is blocked.',
 'لسه مكتوبش بالعربي. الصفحة العربي مش هتعرضه لحد ما تكتبه.':'Not written in Arabic yet. The Arabic page leaves it out until you write it.',
 'اتنسخ العربي. عدّله لإنجليزي لما تقدر.':'Arabic copied. Change it to English when you can.',
 'النص ده فيه تنسيق (روابط أو خط تقيل أو نقط). عدّله من الوضع المتقدّم عشان التنسيق ميضيعش.':'This text has formatting (links, bold or bullet points). Edit it in advanced mode so the formatting is kept.',
 'افتحه في الوضع المتقدّم':'Open it in advanced mode',
 'الكلام الثابت في الجزء ده (زي أسماء الخانات) بيظهر لوحده بلغة الصفحة.':'The fixed words in this part (such as the field names) show by themselves in the page’s language.',
 // photo sheet
 'الصورة':'Photo','ارفع صورة من موبايلك':'Upload a photo from your phone','اختار من صورك':'Choose from your photos',
 'أي صورة من موبايلك، لحد 5 ميجا.':'Any photo from your phone, up to 5 MB.',
 'الصورة فيها إيه؟':'What is in the photo?',
 'جملة قصيرة للي مش بيشوفوا الصور ولجوجل، زي «فني بيصلّح لابتوب».':'A short line for people who can’t see pictures and for Google, like “A technician repairing a laptop”.',
 'شيل الصورة':'Remove the photo',
 'الصورة لازم تكون PNG أو JPEG أو GIF أو WebP.':'The picture must be a PNG, JPEG, GIF or WebP.',
 
 'لسه مفيش صور مرفوعة.':'No photos uploaded yet.',
 'الصورة بتظهر ورا كلام القسم، وبنغمّقها شوية عشان الكلام يفضل واضح.':'The photo shows behind the section’s words, darkened a little so the words stay clear.',
 // product sheet
 'منتج من المخزن':'Product from stock','سعر البيع':'Selling price','ج.م':'EGP','+ صورة':'+ Photo',
 'ده نفس سعر البيع في المخزن والكاشير. لو غيّرته هنا يتغيّر هناك كمان، ويظهر في الموقع على طول من غير ما تنشر.':'This is the same selling price as in stock and at the till. Change it here and it changes there too, and shows on the site right away without publishing.',
 'الصورة بتتحفظ على المنتج نفسه في المخزن، فتظهر في كل مكان المنتج ظاهر فيه في الموقع.':'The photo is saved on the product itself in stock, so it shows everywhere the product appears on the site.',
 'لو قفلته: يختفي من الموقع بس، ويفضل يتباع في الكاشير.':'Off: hidden from the site, still sold at the till.',
 'افتح المنتج في المخزن':'Open the product in stock',
 'بنسجّل…':'Saving…','السعر الجديد اتسجّل في المخزن والكاشير':'The new price is saved in stock and at the till',
 'اكتب السعر بالأرقام، زي 265 أو 99.50':'Write the price in numbers, like 265 or 99.50',
 'مقدرناش نسجّل التغيير. جرّب تاني.':'We could not save the change. Try again.',
 'الأسعار مقفولة في الموقع دلوقتي، فالعميل مش بيشوف السعر لحد ما تشغّل «اعرض الأسعار».':'Prices are switched off on the site, so customers don’t see the price until you turn on “Show prices”.',
 'المنتج ده مش في الموقع دلوقتي.':'This product is not on the site now.',
 // «+ أضف قسم» (the gallery)
 'أضف قسم':'Add a section','+ أضف قسم هنا':'+ Add a section here','بنجهّز الأقسام…':'Getting the sections ready…','الصفحة لسه بتحمّل.':'The page is still loading.',
 'اتضاف القسم':'Section added','مقدرناش نضيف القسم. جرّب تاني.':'We could not add the section. Try again.','ترجّع اللي اتعمل بعد «تراجع»':'Brings back what “Undo” took away',
 'هيتحط في المكان اللي اخترته، وتقدر تنقله بعدين.':'It goes where you chose; you can move it later.',
 'اختار وبعدين «أضف القسم». الكلام والصور بتغيّرهم بعدين من على الصفحة.':'Choose, then “Add the section”. You change its words and pictures on the page afterwards.',
 'أضف القسم':'Add the section','أي منتجات':'Which products','الأحدث':'Newest','أختار بنفسي':'I pick them','اختار لحد {n} منتجات':'Pick up to {n} products',
 'عدد المنتجات':'How many products','أي فئة':'Which category','القسم بياخد منتجات الفئة اللي في الموقع دلوقتي.':'The section takes the category’s products that are on the site now.',
 'الفئات اللي تظهر':'Categories to show','كل فئة ليها زرار بيفتح صفحتها بمنتجاتها.':'Each category gets a button that opens its page with its products.',
 'زرار «اطلب خدمة»':'“Request a service” button','بيفتح صفحة الخدمات وطلب الخدمة':'Opens the services page and its request form',
 'الخدمات وأسعارها بتتعدّل من الدعم الفني، وتظهر هنا لوحدها.':'Services and their prices are edited in Help Desk and appear here by themselves.',
 'الخلفية':'Background','لون المحل':'Shop colour','غامقة':'Dark','الزرار يودّي على':'The button opens',
 'بنحط 3 أسباب من نشاطك، وتغيّرهم بكلامك بلمسة على كل سطر.':'We put in three reasons for your kind of shop; tap any line to put it in your words.',
 'كام رأي':'How many reviews','كام سؤال':'How many questions',
 'انقل كلام عملاء حقيقيين (من واتساب أو فيسبوك) واكتب اسمهم الأول. لحد ما تكتبه، عليه علامة «ده كلام مثال».':'Copy in real customers’ words (from WhatsApp or Facebook) with their first name. Until you do, it carries the “example text” mark.',
 'المواعيد':'Opening hours','زي: شارع الجيش، السويس':'Like: El Geish Street, Suez','زي: كل يوم من 10 الصبح لـ 10 بالليل':'Like: every day 10 am to 10 pm',
 'الخريطة محتاجة لينك من جوجل، والموقع لسه مش بيسمح بلينكات لبرّه جوه الصفحات، فبنكتب العنوان بالكلام.':'A map needs a Google link, and pages cannot hold links off the site yet, so the address is written out.',
 'رقم الواتساب':'WhatsApp number',
 'جوه الصفحة بنكتب الرقم بس، لأن الموقع مش بيسمح بلينكات لبرّه جوه الصفحات. زرار واتساب اللي بيفتح المحادثة بيظهر فوق في كل صفحة، وبتظبطه من «القائمة وآخر الصفحة».':'Inside the page we write the number only, because pages cannot hold links off the site. The WhatsApp button that opens the chat sits at the top of every page; you set it in “Menu and page bottom”.',
 'من صور منتجاتك':'From your product photos','ده رسم زينة مثال، مش صورة من عندك.':'This is sample decoration, not one of your photos.','مفيش صورة لسه.':'No photo yet.',
 // the gallery's kinds and groups (gallery.ts)
 'منتجات مختارة':'Featured products','أحدث منتجاتك أو منتجات تختارها':'Your newest products, or ones you pick',
 'منتجات فئة واحدة':'One category','مثلًا: كل الشاشات':'For example: all monitors','الفئات':'Categories','كل فئة وزرار يفتحها':'Each category with a button that opens it',
 'من الدعم الفني، بأسعارها':'From Help Desk, with prices','بانر بصورة':'Banner','صورة وجملة وزرار':'A photo, a line and a button',
 'ليه تشتري مننا':'Why buy from us','3 أسباب بكلامك':'Three reasons, in your words','آراء العملاء':'Customer reviews','آراء حقيقية تنقلها بنفسك':'Real reviews you copy in yourself',
 'أسئلة متكررة':'FAQ','الأسئلة اللي بتتسأل كل يوم':'The questions you get every day','العنوان والمواعيد':'Address and hours','مكان المحل ومواعيده بالكلام':'Where the shop is and when it opens, in words',
 'واتساب':'WhatsApp','الرقم وزرار واتساب فوق كل صفحة':'The number, and a WhatsApp button at the top of every page',
 'من منتجاتك وخدماتك':'From your products and services','يعرّف بيك':'About you','يوصّل العميل ليك':'Helps customers reach you',
 'المتجر':'Shop','تواصل معنا':'Contact','السياسات':'Policies',
 'صفحة الفئة بتعرض منتجات الفئة لوحدها، ومينفعش يتحط معاها قسم منتجات تاني.':'The category page shows its category’s products by itself; another product section cannot go with it.',
 'الصفحة دي فيها 4 أقسام منتجات، ودي أقصى حاجة. امسح واحد الأول.':'This page has 4 product sections, the most it can hold. Delete one first.',
 'الصفحة دي فيها 12 منتج ثابت، ودي أقصى حاجة. قلّل عدد المنتجات في قسم تاني الأول.':'This page shows 12 fixed products, the most it can hold. Show fewer in another section first.',
 'اختار صورة للبانر، أو خلي الخلفية لون المحل.':'Choose a photo for the banner, or make the background the shop colour.',
 'اختار فئة واحدة على الأقل.':'Choose at least one category.','اكتب رقم الواتساب زي 01012345678.':'Write the WhatsApp number like 01012345678.','اختار لحد 6 منتجات.':'Pick up to 6 products.',
 // the server's reasons (sections.py), shown as they come
 'المخزن مش مفعّل في مساحة العمل دي.':'Stock is not turned on in this workspace.',
 'مفيش منتجات في الموقع لسه. شغّل «يظهر في الموقع» لمنتج الأول.':'No products are on the site yet. Turn on “Shows on the site” for a product first.',
 'مفيش فئات فيها منتجات في الموقع لسه.':'No category has products on the site yet.',
 'موقعك لسه مفيهوش صفحة الفئة. «حدّث من بياناتي» بيعملها.':'Your site has no category page yet. “Update from my data” makes it.',
 'الدعم الفني مش مفعّل في مساحة العمل دي.':'Help Desk is not turned on in this workspace.','مفيش خدمات في الدعم الفني لسه.':'There are no services in Help Desk yet.',
 'القسم ده مينفعش يتحط في الصفحة دي.':'This section cannot go on this page.',
 // starter content
 'ده كلام مثال':'Example text','ده صورة مثال':'Example picture','فيه {n} حاجة مثال في الصفحة':'{n} example items on this page',
 'الصورة دي جت مع التصميم، ومش من محلك. حط صورة من منتجاتك أو من موبايلك، أو شيلها.':'This picture came with the design; it is not from your shop. Put in a photo of your products or one from your phone, or remove it.',
 'ده اسم الصفحة مكتوب عنوان. العميل عارف إنه في الرئيسية، فالأحسن تكتب جملة عن محلك أو تشيله.':'This is the page’s name written as a heading. Customers know they are on the home page, so write a line about your shop instead, or remove it.',
 'الكلام ده جه مع التصميم، ومش بكلامك. اكتب كلامك مكانه، أو شيله.':'These words came with the design; they are not yours. Write your own instead, or remove them.',
 'سيبه دلوقتي':'Leave it for now','حط صورة من منتجاتك':'Use a photo of your products','مفيش صور منتجات في الموقع لسه.':'No product photos on the site yet.',
 'ارفع صورة أو اختار من صورك':'Upload a photo or choose one of yours','اكتب كلامك':'Write your own','شيل':'Remove',
 'ده آخر حاجة في الصفحة، فمينفعش يتشال.':'This is the last thing on the page, so it cannot be removed.','اتشالت':'Removed','اتحطت صورة المنتج':'Product photo added',
 // pages and more
 'وضع متقدّم للصفحة دي':'Advanced mode for this page','الاستوديو الكامل على الصفحة دي بالظبط':'The full Studio, on exactly this page',
 'ارجع لصفحة موقعك':'Back to your site','الصفحات والنشر والإعدادات':'Pages, publishing and settings',
 'اعرض الشرح تاني':'Show the tip again','لغة الشاشة':'Screen language',
};
addStrings(EDIT_STRINGS);

export {t,tf};
