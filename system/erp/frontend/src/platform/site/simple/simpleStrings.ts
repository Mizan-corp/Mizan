// The Simple Studio's words: Arabic first (the key), English beside it. They join the Studio's
// one catalogue (uiStrings.t), so the language switch and the fallback rules are the same.
import {addStrings,t} from '../studio/uiStrings';
import {PUBLISH_STRINGS} from './publishStrings';
import {PHASE3_STRINGS} from './phase3Strings';
import {TODAY_STRINGS} from './todayStrings';
import {ROUND5_STRINGS} from './round5Strings';
import {DELIVERY_STRINGS} from './deliveryStrings';
import {STOREFRONT_STRINGS} from './storefrontStrings';
import {ROUND6_STRINGS} from './round6Strings';
import {SEARCH_STRINGS} from './searchStrings';
import {EDITOR_STRINGS} from './editor/editorStrings';

export const SIMPLE_STRINGS:Record<string,string>={
 // frame
 'ميزان':'Mizan','المزيد':'More','وضع متقدّم':'Advanced mode',
 'الاستوديو الكامل بكل إعداداته، للي متعود عليه':'The full Studio with every setting, for those who know it',
 'الوضع المتقدّم':'Advanced mode',
 'الاستوديو الكامل لسه موجود: الطبقات، الأعمدة، الحركة، وإعدادات كل عنصر. اللي بتعمله هناك بيظهر هنا، واللي هنا بيظهر هناك. لو مش متأكد، خليك هنا.':'The full Studio is still there: layers, columns, motion and every element’s settings. What you do there shows here and the other way round. If you’re not sure, stay here.',
 'افتح الوضع المتقدّم':'Open advanced mode','خليك هنا':'Stay here',
 'موقعك وهو بيتعمل، بمنتجاتك الحقيقية':'Your site as it takes shape, with your real products',
 'كده هيبان أول الموقع على الموبايل.':'This is how the top of your site looks on a phone.',
 // steps
 'اسم المحل':'Shop name','الشعار':'Logo','الألوان':'Colours','بتبيع إيه؟':'What you sell','اللغات':'Languages',
 'خطوة {n} من {m} · حوالي دقيقتين':'Step {n} of {m} · about two minutes',
 'التالي':'Next','رجوع':'Back','اعمل الموقع':'Build my site',
 'اسم محلك إيه؟':'What is your shop called?',
 'الاسم ده هيظهر فوق كل صفحة. تقدر تغيّره بعدين.':'It shows at the top of every page. You can change it later.',
 'بالعربي':'In Arabic','بالإنجليزي':'In English','لو هتعمل الموقع بالإنجليزي كمان':'if the site will also be in English',
 'رقم الواتساب اللي العملاء يكلموك عليه':'WhatsApp number customers can reach you on',
 'الرقم والاسم جايين من بيانات المحل في ميزان. مش محتاج تكتبهم تاني.':'The name and number come from your shop details in Mizan; no need to type them again.',
 'اكتب اسم المحل بالعربي أو بالإنجليزي، لحد 80 حرف.':'Write the shop name in Arabic or English, up to 80 characters.',
 'رقم الواتساب مش مظبوط. اكتبه زي 01012345678 أو بكود الدولة زي ‎+201012345678.':'That WhatsApp number does not look right. Write it like 01012345678, or with the country code like +201012345678.',
 'عندك شعار؟':'Do you have a logo?','عندي شعار: ارفعه':'I have one: upload it','صورة من موبايلك أو من فيسبوك':'A photo from your phone or your Facebook page',
 'بنرفع الصورة…':'Uploading the picture…','غيّر الصورة':'Change the picture','اختار صورة':'Choose a picture',
 'اعمل لي واحد من اسم المحل':'Make one from my shop name','3 أشكال بسيطة، تختار منهم':'Three simple styles to choose from','شكل الاسم':'Name style',
 'تقيل':'Bold','هادي':'Calm','حديث':'Modern',
 'من غير شعار دلوقتي':'No logo for now','الاسم مكتوب بخط واضح مكانه':'Your name in a clear typeface instead',
 'الشعار لازم يكون صورة PNG أو JPEG أو GIF أو WebP.':'The logo must be a PNG, JPEG, GIF or WebP picture.',
 'الصورة أكبر من 5 ميجا. اختار صورة أصغر.':'The picture is over 5 MB. Choose a smaller one.',
 'الملف ده مش صورة، حتى لو اسمه كده. اختار صورة بتفتح عندك: JPEG أو PNG أو GIF أو WebP.':'This file isn’t a picture, even if its name says so. Choose one that opens on your device: JPEG, PNG, GIF or WebP.',
 'مقدرناش نرفع الصورة. جرّب تاني.':'We could not upload the picture. Try again.',
 'ارفع صورة الشعار الأول، أو اختار حاجة تانية.':'Upload the logo picture first, or choose another option.',
 'اختار ألوان موقعك':'Choose your site’s colours','اللون الأول للزراير، والتاني للخلفيات الغامقة.':'The first colour is for buttons, the second for dark backgrounds.',
 'من ألوان شعارك':'From your logo','أخدناها من الشعار اللي رفعته':'Taken from the logo you uploaded','أو واحدة من دول':'Or one of these','اختار واحدة من دول':'Pick one of these',
 'طوبي':'Brick','زيتوني':'Olive','برتقالي':'Orange','كحلي ودهبي':'Navy and gold','تركواز':'Teal','أسود وأصفر':'Black and yellow',
 'هتعرض إيه على الموقع؟':'What goes on the site?','نشاطك في ميزان':'Your activity in Mizan',
 'تجارة، تجزئة، وسوبرماركت':'Retail','محل صيانة وإلكترونيات':'Repair & electronics shop',
 'عيادات ومراكز طبية ومستشفيات':'Healthcare','مطاعم، كافيهات، وضيافة':'Restaurant','صيدليات ومستلزمات طبية':'Pharmacy','نشاط تاني':'Something else',
 'المنتجات':'Products','{n} منتج في {m} فئات، من المخزن بأسعارها وصورها':'{n} products in {m} categories, from stock with prices and photos',
 'لسه مفيش منتجات في المخزن. ضيفها هناك وهتظهر هنا.':'No products in stock yet. Add them there and they show here.',
 'محتاج صلاحية المخزن: اطلب من صاحب المحل.':'This needs the stock permission: ask the shop owner.',
 'المخزن مش مفعّل في مساحة العمل دي.':'Stock is not turned on in this workspace.',
 'سيب اللي في الموقع زي ما هو ({n} منتج)':'Keep what is on the site now ({n} products)',
 'اعرض كل منتجاتي اللي في المخزن دلوقتي ({n})':'Show all the products I have in stock now ({n})',
 'اعرض الأسعار':'Show prices','سعر البيع من المخزن، وبيتحدّث لوحده':'The selling price from stock, kept up to date by itself',
 'اعرض الصور':'Show photos','صور المنتجات اللي رفعتها في المخزن':'Product photos you uploaded in stock',
 'صور المنتجات اللي رفعتها في المخزن. {n} منتج لسه من غير صورة.':'Product photos you uploaded in stock. {n} products have no photo yet.',
 'يظهر في الموقع.':'Shows on the site.',
 'المنتج بيظهر في صفحات موقعك: في قوايم المنتجات، وفي صفحة فئته، وفي صفحته على عنوانه، باسمه وماركته ومواصفاته ووصفه ولو متوفر ولا لأ. السعر (والسعر قبل الخصم لو كتبته) وصوره كلها بيظهروا لو «اعرض الأسعار» و«اعرض الصور» شغالين. اقفله والمنتج يختفي من الموقع ويفضل يتباع عادي في الكاشير.':'This product appears on your site: in product lists, on its category’s page and on its own page at its address, with its name, brand, specs, description and whether it is in stock. Its price (and your previous price when you set one) and all its photos show when “Show prices” and “Show photos” are on. Turn it off and it leaves the site; it is still sold at the till.',
 'المنتجات اللي هتضيفها بعدين بتظهر لما تشغّل «يظهر في الموقع» في صفحتها في المخزن.':'Products you add later show once you turn on “Shows on the site” on their page in stock.',
 'اختار بنفسك':'Choose them yourself',
 'الموقع بيعرض لحد {n} منتج دلوقتي. اختار المنتجات بنفسك من «اختار بنفسك».':'The site shows up to {n} products for now. Pick them with “Choose them yourself”.',
 'الخدمات وطلب خدمة':'Services and service requests','الخدمات وطلب ميعاد':'Services and appointment requests',
 '{n} خدمة من الدعم الفني. الطلبات بتوصلك هناك.':'{n} services from Help Desk. Requests reach you there.',
 'الخدمات من الدعم الفني. الطلبات بتوصلك هناك.':'Services from Help Desk. Requests reach you there.',
 'محتاج صلاحية الدعم الفني: اطلب من صاحب المحل.':'This needs the Help Desk permission: ask the shop owner.',
 'الدعم الفني مش مفعّل في مساحة العمل دي.':'Help Desk is not turned on in this workspace.',
 'تتبع الصيانة بالكود':'Repair tracking by code','العميل يكتب الكود ورقمه ويعرف جهازه وصل لفين':'Customers enter their code and number to see where their device is',
 'حساب للعميل':'Customer accounts','طلباتي وعناويني ومحفوظاتي، بكود على الموبايل':'My orders, addresses and saved items, with a code by SMS',
 'طلبات الموقع بتوصلك في ميزان › الموقع › الطلبات، وطلبات الخدمة في الدعم الفني.':'Site orders reach you in Mizan › Website › Orders; service requests in Help Desk.',
 'الموقع هيبقى بأنهي لغة؟':'Which languages?','عربي وإنجليزي':'Arabic and English','العميل يقلب بينهم بزرار فوق':'Customers switch with a button at the top','عربي بس':'Arabic only','إنجليزي بس':'English only',
 'مش لازم تخلّص الإنجليزي دلوقتي. الموقع بيتعمل باللغتين، وأي كلام لسه مش مترجم بيظهر بالعربي.':'You don’t have to finish the English now. The site is built in both languages, and anything not translated yet shows in Arabic.',
 'أسماء المنتجات بالإنجليزي جاية من المخزن لو مكتوبة هناك.':'English product names come from stock when they are written there.',
 // the opt-in card in today's Studio
 'جرّب الاستوديو البسيط (تجريبي)':'Try the simple Studio (beta)',
 'خمس أسئلة وموقعك يتعمل من منتجاتك. كل حاجة بتتحفظ مسودة، وتقدر ترجع هنا في أي وقت من «وضع متقدّم».':'Five questions and your site is built from your products. Everything is saved as a draft, and you can come back here any time from “Advanced mode”.',
 'الاستوديو البسيط شغّال لمساحة العمل دي من إعدادات السيرفر، فهيفضل ظاهر.':'The simple Studio is on for this workspace in the server settings, so it stays on.',
 'رجعنا للاستوديو العادي. صفحاتك زي ما هي.':'Back to the usual Studio. Your pages are as they were.',
 'مقدرناش نغيّر الإعداد ده. جرّب تاني.':'We could not change this setting. Try again.',
 // usability round 1
 'أقل':'Less',
 'ألوان موقعك الحالية':'Your site’s current colours',
 'إتمام الطلب':'Checkout',
 'اتحدّثت':'Updated',
 'اختار المنتجات بنفسك':'Choose the products yourself',
 'ارجع للاستوديو العادي':'Back to the usual Studio',
 'ارفع شعار جديد':'Upload a new logo',
 'اسم المحل بس، من غير صورة':'Just the shop name, no picture',
 'اسم محلك مكتوب بخط واضح مكان الشعار، وتقدر ترفع شعار بعدين':'Your shop name in a clear typeface where the logo goes; you can upload a logo later',
 'اعرف أكتر':'Learn more',
 'الاسم جاي من بيانات المحل في ميزان. مش محتاج تكتبه تاني.':'The name comes from your shop details in Mizan; no need to type it again.',
 'الاسم جاي من موقعك الحالي. غيّره لو محتاج.':'The name comes from your current site. Change it if you need to.',
 'الاسم جاي من موقعك الحالي، والرقم من بيانات المحل في ميزان. غيّرهم لو محتاج.':'The name comes from your current site and the number from your shop details in Mizan. Change them if you need to.',
 'السلة':'Cart',
 'الشعار اللي ظاهر في موقعك دلوقتي':'The logo your site shows now',
 'العلامات':'Marks',
 'اللون الأول للزراير، والتاني للخلفيات الغامقة، والتالت لخلفية الكروت.':'The first colour is for buttons, the second for dark backgrounds, the third for card backgrounds.',
 'المتقدّم…':'Advanced…',
 'المزيد: الوضع المتقدّم…':'More: advanced mode…',
 'المنتجات اللي العميل اختارها':'The products the customer picked',
 'المنتجات بتظهر في القوايم وصفحات الفئات وصفحة كل منتج، باسمها ووصفها ولو متوفرة. تقفل أي منتج من صفحته في المخزن.':'Products show in lists, on category pages and on each product’s own page, with their name, description and whether they are in stock. Turn any product off from its page in stock.',
 'بنجهّز…':'Getting ready…',
 'بنراجع صفحاتك الحالية…':'Checking your current pages…',
 'بنعمل الصفحات وبنحفظها كمسودات…':'Making the pages and saving them as drafts…',
 'بنعمل الموقع…':'Building your site…',
 'بنكتب كلام الموقع (البانر، وليه تشتري مننا، والسياسات) على حسب نشاطك. ده مش بيغيّر حاجة في ميزان.':'We write the site’s words (the banner, why buy from us, the policies) for your activity. This changes nothing in Mizan.',
 'بيقفل الاستوديو البسيط لمساحة العمل دي. صفحاتك زي ما هي.':'Turns the simple Studio off for this workspace. Your pages stay as they are.',
 'جديدة':'New',
 'خلّي الشعار الحالي':'Keep my current logo',
 'ده بياخد دقيقة تقريبًا. متقفلش الصفحة.':'This takes about a minute. Don’t close the page.',
 'ده بياخد دقيقة تقريبًا. متقفلش الصفحة. ({n} ثانية)':'This takes about a minute. Don’t close the page. ({n} s)',
 'زي ما هي في موقعك دلوقتي':'As your site has them now',
 'سبناها زي ما هي، ما اتغيّرتش':'Left as it is, not changed',
 'صفحة جديدة':'New page',
 'صفحتك، ما اتلمستش':'Your page, not touched',
 'عملها المعالج':'Made by the wizard',
 'عملها المعالج، وإنت عدّلت فيها':'Made by the wizard, edited by you',
 'مسودة، لسه مش منشورة':'Draft, not published yet',
 'مش مطلوبة في إجاباتك دلوقتي':'Not in your answers now',
 'معاينة الصفحة':'Page preview',
 'منشورة: ده اللي الناس شايفاه':'Published: this is what people see',
 'منشورة، وده التعديل اللي لسه مش منشور':'Published, showing the change that is not published yet',
 'منشورة، وفيها تعديلات لسه مش منشورة':'Published, with changes not published yet',
 'هتتبدّل بالجديدة':'Will be replaced with the new ones',
 'هتتبدّل بصفحة جديدة':'Will be replaced with a new page',
 'هتفضل زي ما هي':'Stays as it is',
 // pages that already exist
 'صفحاتك الحالية':'Your pages','قبل ما نعمل الموقع':'Before we build the site','عندك صفحات عملتها بنفسك':'You already have pages you made yourself',
 'الصفحات دي ليها نفس العناوين. هنسيبها زي ما هي، إلا لو اخترت تبدّلها بالجديدة. النسخة القديمة بتتحفظ، والموقع اللي الناس شايفاه مش بيتغيّر لحد ما تنشر.':'These pages have the same addresses. We leave them as they are unless you choose to replace them with the new ones. The old version is kept, and the site people see does not change until you publish.',
 'استبدلها بالجديدة':'Replace it with the new one',
 'شغّل «استبدلها بالجديدة» جنب أي صفحة عايز الموقع الجديد ياخد مكانها.':'Turn on “Replace it with the new one” next to any page the new site should take over.',
 // building and ready
 'موقعك':'Your site','بنجهّز الصفحات':'Preparing the pages','بنجهّز موقعك…':'Building your site…','خلصنا':'Done','موقعك لسه ما اتعملش':'Your site is not built yet',
 'موقعك جاهز، ولسه مش منشور':'Your site is ready, and not published yet','محدش يشوفه غيرك لحد ما تنشره.':'Only you can see it until you publish it.',
 'صفحاتك الجديدة جاهزة كمسودات':'Your new pages are ready as drafts','موقعك الشغّال زي ما هو لحد ما تنشر الصفحات الجديدة.':'Your live site stays as it is until you publish the new pages.',
 'موقعك شغّال':'Your site is live','مسودة، لسه مش منشور':'Draft, not published yet',
 'اتفرّج على موقعك':'See your site',
 'حدّث من بياناتي':'Update from my data','غيّر إجاباتك':'Change your answers',
 '«حدّث من بياناتي» بيحدّث الفئات في الصفحات اللي ما عدّلتش فيها. لو فيه صفحة جديدة مكان صفحة عدّلتها بنفسك، بنسألك الأول.':'“Update from my data” refreshes the categories on pages you have not edited. If there is a new page for one you edited yourself, we ask you first.',
 'فيه صفحات جديدة مكان صفحات عملتها أو عدّلتها':'There are new pages for pages you made or edited',
 'مفيش صفحات جديدة':'No new pages','كل صفحاتك فضلت زي ما هي، ومفيش حاجة محتاجة تتنشر من التحديث ده.':'All your pages stayed as they were; this update left nothing to publish.',
 'صفحات عملتها بنفسك':'Pages you made yourself','منشورة':'Published','مسودة':'Draft','مسودة جاهزة':'Draft ready','إنت عدّلت فيها':'You edited it','صفحة عملتها بنفسك':'A page you made yourself','مؤرشفة':'Archived',
 'الموقع اتغيّر من مكان تاني. افتح تاني عشان تشوف آخر نسخة.':'The site was changed somewhere else. Open it again to see the latest version.',
 'افتح تاني':'Open again','جرّب تاني':'Try again','مقدرناش نفتح الموقع. جرّب تاني.':'We could not open the site. Try again.',
 'الحساب ده مش من حقه يعمل الموقع. اطلب من صاحب المحل.':'This account may not build the site. Ask the shop owner.',
 'مقدرناش نعمل الموقع. مفيش حاجة اتغيّرت، جرّب تاني.':'We could not build the site. Nothing was changed; try again.',
 // page list
 'الرئيسية':'Home','المتجر':'Shop','صفحة لكل فئة':'A page per category','صفحة لكل منتج':'A page per product','السلة وإتمام الطلب':'Cart and checkout','تواصل معنا':'Contact','السياسات':'Policies',
 'بانر، الفئات، من منتجاتنا، الخدمات، وليه تشتري مننا':'Banner, categories, from our shop, services and why buy from us',
 'كل منتجاتك اللي في الموقع':'All your products on the site','كل الـ {n} منتج اللي في الموقع':'All {n} products on the site',
 '{n} فئات: {names}':'{n} categories: {names}','من فئات المخزن':'From your stock categories',
 'بالصورة والسعر وزرار «أضف إلى السلة»':'With photo, price and an “Add to cart” button','الدفع عند الاستلام':'Cash on delivery','من الدعم الفني':'From Help Desk',
 'طلباتي وعناويني ومحفوظاتي':'My orders, addresses and saved items','رسالة، والواتساب ورقم التليفون':'A message form, WhatsApp and your phone number',
 'الاسترجاع، الشحن، الضمان، الخصوصية: مكتوبة لنشاطك، راجعها':'Returns, shipping, warranty, privacy: written for your activity, check them',
 'محتاجة صلاحية: اطلب من صاحب المحل':'Needs a permission: ask the shop owner','اتعملت':'Made','اتبدّلت بالجديدة، والقديمة محفوظة':'Replaced; the old version is kept',
 'اتحدّثت من بياناتك':'Updated from your data','جاهزة، زي ما هي':'Ready, unchanged','سبناها زي ما هي: إنت عدّلت فيها':'Left as it is: you edited it',
 'صفحة عملتها بنفسك، سبناها زي ما هي':'A page you made yourself; left as it is','مؤرشفة، سبناها زي ما هي':'Archived; left as it is','سبناها زي ما هي':'Left as it is',
 // preview
 'معاينة موقعك':'Preview your site','مسودة: محدش يشوفها غيرك':'Draft: only you can see it','صفحات موقعك':'Your site’s pages','لغة الموقع':'Site language','الشاشة':'Screen','موبايل':'Mobile','كمبيوتر':'Desktop',
 'المنتجات مش ظاهرة في المعاينة دي دلوقتي. الصفحة نفسها محفوظة.':'Products cannot show in this preview right now. The page itself is saved.',
 'مقدرناش نعرض الصفحة دي. جرّب تاني.':'We could not show this page. Try again.','الصفحة دي لسه فاضية.':'This page is still empty.',
 // product picker
 'المنتجات اللي في الموقع':'Products on the site','تمام':'Done','{n} من {m} منتج في الموقع. الموقع بيعرض لحد {limit} منتج.':'{n} of {m} products are on the site. The site shows up to {limit} products.',
 'دوّر على منتج':'Search for a product','اعرض':'Show','الكل':'All','من غير صورة':'No photo','مش في الموقع':'Not on the site','يظهر في الموقع':'Shows on the site',
 'مقدرناش نحمّل المنتجات. جرّب تاني.':'We could not load the products. Try again.','مفيش منتجات هنا.':'No products here.',
 'المنتج ده مش نشط في المخزن، فمش هيظهر في الموقع.':'This product is not active in stock, so it will not show on the site.',
 'الموقع اتغيّر من مكان تاني. افتح الاستوديو تاني.':'The site was changed somewhere else. Open the Studio again.',
 'المنتج اتساب زي ما هو. جرّب تاني.':'The product was left as it was. Try again.',
 'الألوان والشعار والقائمة':'Colours, logo and menu','إنت عاملها بنفسك':'You made these yourself','فوق كل صفحة وتحتها':'At the top and bottom of every page',
 'زي ما هي، عشان موقعك شغّال دلوقتي':'Left as they are, because your site is live','سبناها زي ما هي: إنت عملتها':'Left as they are: you made them',
 'مش مطلوبة دلوقتي، سبناها زي ما هي':'Not needed now; left as it is',
 'المنتجات في الموقع':'Products on the site','{n} منتج في الموقع':'{n} products on the site','اللي شغّلت «يظهر في الموقع» بتاعها':'The ones with “Shows on the site” turned on','اتسجّلت':'Saved',
 'السابق':'Previous','اللي بعده':'Next','صفحة {n} من {m} · {total} منتج':'Page {n} of {m} · {total} products',
 // the way into the on-page editor (Phase 4; its own words are in edit/editStrings.ts)
 'عدّل موقعك':'Edit your site',
 'دوس على أي كلام أو صورة أو منتج في موقعك وغيّره، وكل حاجة بتتحفظ لوحدها.':'Tap any text, photo or product on your site to change it. Everything saves by itself.',
 'الحاجات الكبيرة (الطبقات والأعمدة والحركة) من الوضع المتقدّم.':'The bigger things (layers, columns and motion) are in advanced mode.',
};
Object.assign(SIMPLE_STRINGS,PUBLISH_STRINGS,PHASE3_STRINGS,TODAY_STRINGS,ROUND5_STRINGS,ROUND6_STRINGS,STOREFRONT_STRINGS,DELIVERY_STRINGS,
 SEARCH_STRINGS,EDITOR_STRINGS);
addStrings(SIMPLE_STRINGS);

export {t};

/** The Simple Studio's own remembered language (set only by its AR/EN switch). */
export const SIMPLE_LANG_KEY='mizan.simple.ui-lang';
function stored(key:string):string|null{try{return typeof localStorage==='undefined'?null:localStorage.getItem(key)}catch{return null}}

/**
 * The language the Simple Studio (and its opt-in card) opens in: the owner's own choice in it,
 * else Arabic when the site or the workspace is Arabic-first or the browser prefers Arabic, else
 * English. The ERP's own language counts as the workspace's (it is Arabic unless set to English).
 */
export function simpleDefaultLang(siteArabicFirst=false,env:{erp?:string|null;browser?:readonly string[]}={}):'ar'|'en'{
 const mine=stored(SIMPLE_LANG_KEY);
 if(mine==='ar'||mine==='en')return mine;
 const erp=env.erp!==undefined?env.erp:stored('mizan.locale');
 const browser=env.browser??(typeof navigator==='undefined'?[]:(navigator.languages?.length?navigator.languages:[navigator.language]));
 const browserArabic=(browser[0]??'').toLowerCase().startsWith('ar');
 return siteArabicFirst||browserArabic||erp!=='en'?'ar':'en';
}

export function rememberSimpleLang(lang:'ar'|'en'){try{localStorage.setItem(SIMPLE_LANG_KEY,lang)}catch{/* private mode */}}

/** A lookup in one language without touching the Studio's current one (the opt-in card). */
export function tIn(lang:'ar'|'en',key:string):string{return lang==='ar'?key:(SIMPLE_STRINGS[key]||t(key))}
/** t() with {name} placeholders, filled after the lookup so both languages keep their order. */
export function tf(key:string,vars:Record<string,string|number>):string{
 let out=t(key);
 for(const [k,v] of Object.entries(vars))out=out.split('{'+k+'}').join(String(v));
 return out;
}
