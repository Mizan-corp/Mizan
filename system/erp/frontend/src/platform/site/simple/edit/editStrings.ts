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
 // pages and more
 'وضع متقدّم للصفحة دي':'Advanced mode for this page','الاستوديو الكامل على الصفحة دي بالظبط':'The full Studio, on exactly this page',
 'ارجع لصفحة موقعك':'Back to your site','الصفحات والنشر والإعدادات':'Pages, publishing and settings',
 'اعرض الشرح تاني':'Show the tip again','لغة الشاشة':'Screen language',
};
addStrings(EDIT_STRINGS);

export {t,tf};
