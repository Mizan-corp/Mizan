import {pageRecipes} from './library/pages/recipes';
import type { PageNode } from './pagetree';
import { nativeNodes } from './nativeTree';
import { getUILang } from './uiStrings';
export type PresetKind='product_card'|'hero'|'story'|'callout'|'features'|'quote'|'contact'|'hero_center'|'feedback_cards'|'features_split'|'pricing_cards'|'pricing_simple'|'faq_list'|'faq_columns'|'contact_split'|'gallery_pair'|'gallery_grid'|'team_pair'|'team_grid'|'check_list'|'icon_list'|'product_card_text'|'category_cards'|'contact_form'|'cart'|'checkout'|'maintenance_track'|'account'|'account_addresses'|'account_orders'|'account_wishlist'|'services_catalog'|'service_request'|'page_hero'|'content_card'|'card_row'|'add_to_cart'|'page_band'|'empty_state'|'shop_hero'|'product_listing'|'product_detail'|'product_rail'|'category_tiles';
export type TemplateKind='studio'|'service'|'editorial';
export {blockCatalog} from './library/blocks/catalog';
export const templateCatalog:{id:TemplateKind;name:string;description:string}[]=[
{id:'studio',name:'Independent studio',description:'An intro, studio story, three values and contact section.'},
{id:'service',name:'Creative services',description:'A service introduction, benefits, client quote and enquiry invitation.'},
{id:'editorial',name:'Journal & ideas',description:'A publication introduction, feature story, quote and reading invitation.'}];
export function readableType(type:string){return ({section:'Page',columns:'Section',column:'Column',card:'Card',heading:'Heading',text:'Text',image:'Image',button:'Button',icon_list:'Icon list',gallery:'Gallery',video_embed:'Video or map',spacer:'Space',divider:'Divider',icon:'Icon',form:'Form',add_to_cart:'Add to cart',page_band:'Page title band',shop_hero:'Home page opening',product_listing:'Product list',product_detail:'Product details',product_rail:'Row of products',category_tiles:'Categories',module_strip:'Newest pages',cart:'Cart',checkout:'Checkout',account:'Customer account',account_orders:'Customer orders',account_addresses:'Customer addresses',account_wishlist:'Wishlist',wishlist_toggle:'Wishlist button',maintenance_track:'Repair tracking',services_catalog:'Service list',service_request:'Service request',empty_state:'Message when empty'} as Record<string,string>)[type]??type;}
export function readableTypeAr(type:string){return ({section:'صفحة',columns:'قسم',column:'عمود',card:'كارت',heading:'عنوان',text:'نص',image:'صورة',button:'زر',icon_list:'قائمة أيقونات',gallery:'معرض صور',video_embed:'فيديو أو خريطة',spacer:'مسافة',divider:'فاصل',icon:'أيقونة',form:'نموذج تواصل',add_to_cart:'زر الإضافة للسلة',page_band:'عنوان الصفحة',shop_hero:'بداية الصفحة الرئيسية',product_listing:'قائمة المنتجات',product_detail:'تفاصيل المنتج',product_rail:'شريط منتجات',category_tiles:'الأقسام',module_strip:'أحدث الصفحات',cart:'السلة',checkout:'إتمام الطلب',account:'حساب العميل',account_orders:'طلبات العميل',account_addresses:'عناوين العميل',account_wishlist:'المفضلة',wishlist_toggle:'زر المفضلة',maintenance_track:'متابعة الصيانة',services_catalog:'قائمة الخدمات',service_request:'طلب خدمة',empty_state:'رسالة لما مفيش حاجة'} as Record<string,string>)[type]??type;}
/** The element kind in the Studio's own language (the canvas chip, the drag labels). */
export function typeName(type:string){return getUILang()==='ar'?readableTypeAr(type):readableType(type);}
export function readableName(node:PageNode,lang='en'):string {
 const c=node.content[lang]??node.content.en??{};
 const raw=node.type==='heading'?c.text:node.type==='text'?c.html:node.type==='button'?c.label:node.type==='image'?c.alt:node.type==='form'?c.title:null;
 return typeof raw==='string'&&raw.trim()?raw.replace(/<[^>]*>/g,'').replace(/\s+/g,' ').slice(0,42):typeName(node.type);
}
// Where a customer's words go. site/stand_ins.py knows these lines: a page can't be published with them.
const SAID={ar:'اكتب هنا كلام العميل زي ما قاله.',en:'Write the customer’s words here, as they said them.'};
const SAID_BY={ar:'اسم العميل الأول',en:'The customer’s first name'};
export function createPreset(tree:PageNode,kind:PresetKind):PageNode {
 const ids=new Set(nativeNodes(tree).map(n=>n.id));
 const id=()=>{for(let i=0;i<20;i++){const value='n_'+crypto.randomUUID().replace(/-/g,'').slice(0,16);if(!ids.has(value)){ids.add(value);return value;}}throw Error('Could not allocate preset IDs.');};
 const node=(type:string,content:Record<string,unknown>={},settings:PageNode['settings']={},children?:PageNode[]):PageNode=>({id:id(),type,content:Object.keys(content).length?{en:content}:{},settings,...(children?{children}:{})});
 // A block a visitor uses starts bilingual: its title, intro, labels and messages in both
 // languages, so an Arabic page never shows the English copy (or nothing) until someone
 // translates it. The Arabic reuses what the product already ships (render.py's
 // _DEFAULT_LABELS, the Studio's block names, the Website tab's order statuses).
 const both=(type:string,en:Record<string,unknown>,ar:Record<string,unknown>,settings:PageNode['settings']={}):PageNode=>({...node(type,{},settings),content:{en,ar}});
 const h=(text:string,level=3)=>node('heading',{text},{desktop:{level}});
 const t=(text:string)=>node('text',{html:`<p>${text}</p>`});
 const col=(children:PageNode[],align='start')=>node('column',{}, {desktop:{padding:'s',align}},children);
 const row=(children:PageNode[])=>node('columns',{}, {desktop:{columns:children.length,gap:'m'},mobile:{stack:true}},children);
 const art=(alt:string,alternate=false)=>node('image',{alt},{desktop:{art:alternate?'sculpture_alt':'sculpture',rounded:true}});
 const link=(label:string)=>node('button',{label,href:'/contact'},{desktop:{style:'secondary'}});
 // A cart or checkout goes on a page of its own, and a new page arrives with its title
 // as a level-1 heading (newPage.ts). The block's own title on top of that printed the
 // title twice («السلة» + «سلة التسوق»). On a page that already has its title the block
 // comes without one; on a page without, it brings its own. Either way the canvas shows
 // what the visitor gets, and the title stays an ordinary field the owner can fill.
 const pageTitled=nativeNodes(tree).some(n=>n.type==='heading'&&n.settings?.desktop?.level===1);
 const untitled=(block:PageNode):PageNode=>{if(!pageTitled)return block;for(const lang of Object.keys(block.content)){const rest={...block.content[lang]};delete rest.title;block.content[lang]=rest}return block};
 if(kind==='add_to_cart'){
  // Both languages: the button is the one piece of copy a visitor reads on a
  // product page, and an English label on an Arabic page reads as unfinished.
  const button:PageNode={id:id(),type:'add_to_cart',content:{en:{label:'Add to cart'},ar:{label:'أضف للسلة'}},settings:{desktop:{style:'primary',align:'start'}}};
  return row([col([button])]);
 }
 // The picture is what sells a part, so a product card leads with it: image, then
 // name, then price. The text-first order stays available as its own preset.
 // The picture sits in a square box so a row of cards shares one baseline whatever shape
 // each product photo is; the frame is part of the preset, not a per-page tweak.
 const cardImage=()=>node('image',{alt:'Product image placeholder'},{desktop:{art:'none',rounded:true,frame:'square'}});
 if(kind==='product_card')return row([col([cardImage(),h('Product card template'),t('Display price placeholder, hidden unless explicitly connected')])]);
 if(kind==='product_card_text')return row([col([h('Product card template'),t('Display price placeholder, hidden unless explicitly connected'),cardImage()])]);
 if(kind==='page_hero')return node('columns',{}, {desktop:{columns:1,gap:'m',bleed:true,background:'dark'},mobile:{stack:true}},[node('column',{}, {desktop:{padding:'l',align:'start'}},[node('text',{html:'<p>— Your town</p>'},{desktop:{variant:'eyebrow',tone:'on_dark'}}),node('heading',{text:'Page title'},{desktop:{level:1,size:'l',tone:'on_dark'}}),node('text',{html:'<p>One line that says what this page answers, in your own words.</p>'},{desktop:{tone:'on_dark'}}),node('button',{label:'Get in touch',href:'/contact'},{desktop:{style:'secondary'}})])]);
 if(kind==='content_card')return node('columns',{}, {desktop:{columns:1,gap:'m'},mobile:{stack:true}},[node('column',{}, {desktop:{padding:'s',background:'card',rounded:true,shadow:'m',align:'start'}},[h('Section title',2),t('Your content sits inside this white card, on the page background. Replace this line with your own words.'),node('text',{html:'<ul><li>First point. Replace it with your own.</li><li>Second point. Keep each one short.</li></ul>'},{desktop:{variant:'check_list'}})])]);
 if(kind==='card_row')return row([1,2,3].map(i=>node('column',{},{},[node('card',{},{desktop:{border:'hairline',background:'card',rounded:true,padding:'s',hover:'lift'}},[h('Card title '+i),t('One short line about this card. Replace it with your own words.')])])));
 if(kind==='hero_center')return row([col([h('A new way to see your everyday.',1),t('Your headline, your vision. Tell people what you are here to make possible.'),link('Start a conversation'),art('Editable introduction artwork')],'center')]);
 if(kind==='feedback_cards')return row([1,2].map(()=>col([both('text',{html:`<p>${SAID.en}</p>`},{html:`<p>${SAID.ar}</p>`}),both('text',{html:`<p>${SAID_BY.en}</p>`},{html:`<p>${SAID_BY.ar}</p>`},{desktop:{variant:'note'}})])));
 if(kind==='features_split')return row([col([art('Editable benefit illustration',true)]),col([h('One idea. A meaningful difference.',2),t('Describe a clear benefit and show why it matters. Keep the explanation in your own voice.'),link('Learn more')])]);
 if(kind==='pricing_cards')return row(['Starter','Growing','Custom'].map((name,i)=>col([h(name),h(i===2?'Let’s talk':i===1?'$49 / month':'$19 / month',2),t('Sample pricing only. Set your actual terms before use.'),t('Describe what is included. No payments are connected.'),link('Enquire about '+name)])));
 if(kind==='pricing_simple')return row([col([h('One clear offer.',2),h('From $99',2),t('Sample price. Replace with your real offer, currency and terms. No checkout is connected.'),link('Ask about this offer')],'center')]);
 if(kind==='faq_list'||kind==='faq_columns')return row((kind==='faq_list'?[['How does it work?','What should I expect?','How can I get started?']]:[['How does it work?','What should I expect?'],['Can I ask a question?','How can I get started?']]).map(questions=>col(questions.flatMap(q=>[h(q),t('Write a clear, useful answer here. These answers stay visible, not hidden in an accordion.')]))));
 if(kind==='contact_split')return row([col([h('Tell us what you have in mind.',2),t('Add your contact details and what visitors can expect next.'),link('Contact us')]),col([art('Editable contact artwork')])]);
 if(kind==='gallery_pair'||kind==='gallery_grid')return row(Array.from({length:kind==='gallery_pair'?2:3},(_,i)=>col([art('Gallery image '+(i+1),i%2===1),t('Your image caption '+(i+1))])));
 if(kind==='team_pair'||kind==='team_grid')return row(Array.from({length:kind==='team_pair'?2:3},(_,i)=>col([art('Replace with team member portrait '+(i+1),i%2===1),h('Team member '+(i+1)),t('Role · Add a short introduction. Sample profile only.')])));
 if(kind==='check_list')return row([col([h('What is included',2),node('text',{html:'<ul><li>First included point. Replace it with your own.</li><li>Second included point. Make it yours.</li><li>Third included point. Keep each one short.</li></ul>'},{desktop:{variant:'check_list'}})])]);
 if(kind==='icon_list')return row([col([h('Why people choose us',2),node('icon_list',{items:[{icon:'Wrench',text:'First reason. Replace it with your own.'},{icon:'ShieldCheck',text:'Second reason. Make it yours.'},{icon:'Truck',text:'Third reason. Keep each one short.'}]})])]);
 if(kind==='cart')return row([col([untitled(both('cart',{title:'Shopping cart',empty_message:'Your cart is empty.',qty_label:'Quantity',update_label:'Update',remove_label:'Remove',total_label:'Total'},{title:'سلة التسوق',empty_message:'السلة فارغة.',qty_label:'الكمية',update_label:'تحديث',remove_label:'إزالة',total_label:'الإجمالي'}))])]);
 if(kind==='checkout')return row([col([untitled(both('checkout',{title:'Checkout',name_label:'Name',phone_label:'Phone',address_label:'Address',notes_label:'Notes',submit_label:'Place order',success_message:'Thank you! We will call you to confirm your order.',order_label:'Order number'},{title:'إتمام الطلب',name_label:'الاسم',phone_label:'رقم الهاتف',address_label:'العنوان',notes_label:'ملاحظات',submit_label:'تأكيد الطلب',success_message:'تم استلام طلبك بنجاح! سنتصل بك لتأكيد الطلب.',order_label:'رقم الطلب'}))])]);
 if(kind==='maintenance_track')return row([col([both('maintenance_track',{title:'Track your repair',code_label:'Tracking code',phone_label:'Phone',submit_label:'Track my device',not_found_text:'We could not find a repair for that code and phone number. Check both and try again.'},{title:'تتبع الصيانة',code_label:'كود التتبع',phone_label:'رقم الهاتف',submit_label:'تتبع جهازي',not_found_text:'لم نجد طلبًا بهذا الكود ورقم الهاتف. راجع البيانات وحاول مرة أخرى.'})])]);
 if(kind==='account')return row([col([both('account',{title:'Your account',phone_label:'Phone number',send_label:'Send me a code',code_label:'The code',verify_label:'Verify',signed_in_message:'You are signed in.',signout_label:'Sign out',error_text:'That code is not right. Try again.'},{title:'حسابك',phone_label:'رقم الهاتف',send_label:'أرسل لي الكود',code_label:'الكود',verify_label:'تأكيد',signed_in_message:'تم تسجيل دخولك.',signout_label:'تسجيل الخروج',error_text:'الكود غير صحيح. حاول مرة أخرى.'})])]);
 if(kind==='service_request')return row([col([both('service_request',{title:'Request a service',intro:'Tell us what you need and we will call you.',name_label:'Your name',phone_label:'Phone number',service_label:'Service',note_label:'What do you need?',submit_label:'Send request',success_message:'Thank you. We will contact you soon.',empty_message:'No services are available to request yet.'},{title:'اطلب خدمة',intro:'أخبرنا بما تحتاجه وسنتصل بك.',name_label:'الاسم',phone_label:'رقم الهاتف',service_label:'الخدمة',note_label:'ما الذي تحتاجه؟',submit_label:'إرسال الطلب',success_message:'شكرًا لك. سنتواصل معك قريبًا.',empty_message:'لا توجد خدمات متاحة للطلب حاليًا.'})])]);
 // ADR-020: the page title band (the page's own title unless one is typed) and an empty state.
 if(kind==='page_band')return node('columns',{}, {desktop:{columns:1,gap:'m'},mobile:{stack:true}},[node('column',{}, {desktop:{padding:'none'}},[both('page_band',{lead:'One line that says what this page is for.'},{lead:'سطر واحد بيقول الصفحة دي عن إيه.'})])]);
 // Not a both() preset: its title is the state's own message, not an interactive block's title
 // line (render.py _PRESET_COPY covers only those; tests/test_preset_default_titles.py).
 if(kind==='empty_state')return row([col([{...node('empty_state',{}, {desktop:{icon:'Package'}}),content:{en:{title:'Nothing here yet',text:'Come back soon, or ask us on WhatsApp.',primary_label:'Back to the home page',primary_href:'/'},ar:{title:'لسه مفيش حاجة هنا',text:'ارجع قريب، أو اسألنا على واتساب.',primary_label:'الرجوع للرئيسية',primary_href:'/'}}}],'center')]);
 // ADR-020 Phase 2: the shop's blocks (drawn on the canvas by the server) and the home hero.
 if(kind==='shop_hero')return node('columns',{}, {desktop:{columns:1,gap:'m'},mobile:{stack:true}},[node('column',{}, {desktop:{padding:'none'}},[{...node('shop_hero',{}, {desktop:{f1_icon:'Truck',f2_icon:'ShieldCheck',f3_icon:'Banknote'}}),content:{en:{title:'Your shop, one line about it',lead:'What you sell and where you deliver.',primary_label:'Shop now',primary_href:'/shop',secondary_label:'Contact us',secondary_href:'/contact',f1_title:'Delivery to your area',f2_title:'Written warranty',f3_title:'Cash on delivery'},ar:{title:'محلّك، وسطر عنه',lead:'بتبيع إيه وبتوصّل فين.',primary_label:'تسوّق دلوقتي',primary_href:'/shop',secondary_label:'تواصل معنا',secondary_href:'/contact',f1_title:'توصيل لمنطقتك',f2_title:'ضمان مكتوب',f3_title:'الدفع عند الاستلام'}}}])]);
 if(kind==='product_listing')return row([col([{...node('product_listing',{}, {desktop:{per_page:'12',filters:true}}),content:{en:{empty_message:'No products are listed right now.'},ar:{empty_message:'مفيش منتجات معروضة دلوقتي.'}}}])]);
 if(kind==='product_detail')return row([col([node('product_detail',{}, {desktop:{related:true,whatsapp:true}})])]);
 if(kind==='product_rail')return row([col([{...node('product_rail',{}, {desktop:{source:'new',limit:8}}),content:{en:{title:'New arrivals',more_label:'See all',more_href:'/shop'},ar:{title:'وصل جديد',more_label:'عرض الكل',more_href:'/shop'}}}])]);
 if(kind==='category_tiles')return row([col([{...node('category_tiles',{}, {desktop:{limit:6}}),content:{en:{title:'Categories',more_label:'Whole shop',more_href:'/shop'},ar:{title:'الأقسام',more_label:'كل المتجر',more_href:'/shop'}}}])]);
 if(kind==='services_catalog')return row([col([both('services_catalog',{title:'Our services',empty_message:'No services are listed yet.',starting_price_label:'Starting from'},{title:'خدماتنا',empty_message:'لا توجد خدمات متاحة حاليًا.',starting_price_label:'يبدأ من'})])]);
 if(kind==='account_wishlist')return row([col([both('account_wishlist',{title:'Saved items',empty_text:'You have not saved anything yet.',signin_text:'Sign in to see your saved items.',remove_label:'Remove'},{title:'محفوظاتي',empty_text:'لم تحفظ أي شيء بعد.',signin_text:'سجّل الدخول لترى ما حفظته.',remove_label:'إزالة'})])]);
 if(kind==='account_orders')return row([col([both('account_orders',{title:'Your orders',empty_text:'You have not placed an order yet.',signin_text:'Sign in to see your orders.',status_pending:'Pending',status_confirmed:'Confirmed',status_preparing:'Preparing',status_out_for_delivery:'Out for delivery',status_completed:'Completed',status_cancelled:'Cancelled'},{title:'طلباتي',empty_text:'لم تطلب أي شيء بعد.',signin_text:'سجّل الدخول لترى طلباتك.',status_pending:'جديد',status_confirmed:'مؤكد',status_preparing:'قيد التجهيز',status_out_for_delivery:'في الطريق',status_completed:'مكتمل',status_cancelled:'ملغي'})])]);
 if(kind==='account_addresses')return row([col([both('account_addresses',{title:'Your addresses',empty_text:'You have not saved an address yet.',label_label:'Label',name_label:'Recipient name',phone_label:'Phone',address_label:'Address',save_label:'Save address',delete_label:'Delete',default_label:'Make default',default_badge:'Default',saved_text:'Saved.',error_text:'Check the name, phone and address.',full_text:'You can save up to ten addresses.',signin_text:'Sign in to see your addresses.'},{title:'دفتر العناوين',empty_text:'لم تحفظ أي عنوان بعد.',label_label:'اسم العنوان',name_label:'اسم المستلم',phone_label:'رقم الهاتف',address_label:'العنوان',save_label:'حفظ العنوان',delete_label:'حذف',default_label:'اجعله الافتراضي',default_badge:'افتراضي',saved_text:'تم الحفظ.',error_text:'راجع الاسم ورقم الهاتف والعنوان.',full_text:'يمكنك حفظ عشرة عناوين كحد أقصى.',signin_text:'سجّل الدخول لترى عناوينك.'})])]);
 if(kind==='contact_form')return row([col([both('heading',{text:'We would love to hear from you.'},{text:'يسعدنا أن نسمع منك.'},{desktop:{level:2}}),both('text',{html:'<p>Send us your question or what you need, and we will get back to you soon.</p>'},{html:'<p>ابعتلنا سؤالك أو اللي محتاجه، وهنرد عليك في أقرب وقت.</p>'}),both('form',{title:'Contact us',name_label:'Name',email_label:'Email',phone_label:'Phone',message_label:'Message',submit_label:'Send',success_message:'Thank you! We will get back to you soon.'},{title:'تواصل معنا',name_label:'الاسم',email_label:'البريد الإلكتروني',phone_label:'رقم الموبايل',message_label:'الرسالة',submit_label:'إرسال',success_message:'شكرًا لك. سنتواصل معك قريبًا.'},{desktop:{field_name:true,field_phone:true}})])]);
 if(kind==='category_cards')return row([1,2,3].map(i=>col([art('Category artwork '+i,i%2===0),h('Category name '+i),t('One short line about this category. Replace it with your own.'),node('button',{label:'Browse category',href:'#'},{desktop:{style:'ghost'}})])));
 if(kind==='features')return node('columns',{}, {desktop:{columns:3,gap:'m'},mobile:{stack:true}},['Thoughtful by design','Made for real life','Room for your ideas'].map((title,i)=>node('column',{}, {desktop:{padding:'s'}},[node('heading',{text:title},{desktop:{level:3}}),node('text',{html:`<p>Benefit ${i+1}: explain what makes your work different, in your own words.</p>`})])));
 if(kind==='quote')return node('columns',{}, {desktop:{columns:1,gap:'m'}},[node('column',{}, {desktop:{align:'center',padding:'s'}},[both('heading',{text:SAID.en},{text:SAID.ar},{desktop:{level:2,align:'center'}}),both('text',{html:`<p>${SAID_BY.en}</p>`},{html:`<p>${SAID_BY.ar}</p>`},{desktop:{align:'center'}})])]);
 if(kind==='contact')return node('columns',{}, {desktop:{columns:1,gap:'m'}},[node('column',{}, {desktop:{padding:'s'}},[node('heading',{text:'Let’s make something meaningful.'},{desktop:{level:2}}),node('text',{html:'<p>Tell visitors how to reach you. Edit the button destination before using it on your website.</p>'}),node('button',{label:'Get in touch',href:'/contact'},{desktop:{style:'secondary'}})])]);
 // Rule zero: the default has to make the block look finished and do its job.
 // A callout that reads like body text is not a callout, so it takes the site's
 // own dark surface; the hero stays light on purpose (a light opening is a real
 // design, not a defect) and gets real spacing and a headline-sized title
 // instead; the story stays neutral between the two.
 const onDark=kind==='callout';
 const heading=node('heading',{text:kind==='callout'?'Make your next move':kind==='story'?'A story worth sharing':'Make room for something better'},{desktop:{level:kind==='hero'?1:2,...(kind==='hero'?{size:'l' as const}:{}),...(onDark?{tone:'on_dark' as const}:{})}});
 const text=node('text',{html:'<p>Your own words go here. Select any element to make this section yours.</p>'},{desktop:onDark?{tone:'on_dark' as const}:{}});
 const button=node('button',{label:'Explore more',href:'#'},{desktop:{style:onDark?'soft' as const:'primary' as const}});
 const copy=node('column',{}, {desktop:{padding:(kind==='hero'?'l':'s') as 'l'|'s',align:'start' as const}},[heading,text,button]);
 const media=node('column',{}, {},[node('image',{alt:'Editable decorative form'},{desktop:{art:kind==='story'?'sculpture_alt':'sculpture',rounded:true}})]);
 return node('columns',{}, {desktop:{columns:kind==='callout'?1:2,gap:'l' as const,...(onDark?{bleed:true,background:'dark' as const}:{})},mobile:{stack:true}},kind==='callout'?[copy]:kind==='story'?[media,copy]:[copy,media]);
}

/** Templates replace page-body composition only. The page/root identity and shared site theme remain owned by the existing page. */
export function createTemplate(tree:PageNode,kind:TemplateKind):PageNode {
 if(!templateCatalog.some(t=>t.id===kind))throw Error('Unknown template.');
 const next=structuredClone(tree),reserved=structuredClone(tree);next.children=[];
 const sequence=pageRecipes[kind];
 for(const block of sequence){const section=createPreset(reserved,block);next.children.push(section);reserved.children=[...(reserved.children??[]),section];}
 const copy:Record<TemplateKind,string[]>={studio:['Independent ideas. Thoughtfully made.','We are a small studio with a clear point of view.','A studio built around people'],service:['A fresh perspective for your next project.','We turn complex challenges into clear, useful experiences.','Services that move your work forward'],editorial:['Stories for a more considered life.','An independent journal of ideas, people and everyday discoveries.','The art of paying attention']};
 const all=nativeNodes(next),headings=all.filter(n=>n.type==='heading'),texts=all.filter(n=>n.type==='text');
 headings[0].content.en={text:copy[kind][0]};headings[0].settings.desktop={...headings[0].settings.desktop,level:1};
 texts[0].content.en={html:`<p>${copy[kind][1]}</p>`};if(headings[1])headings[1].content.en={text:copy[kind][2]};
 return next;
                                                                                                                                                                                                                                                                                            }
