import type { Faq } from "@/features/billing/pricingFaqs";

/**
 * The home page's questions, shown on the page and published as its FAQPage structured data
 * (src/seo/pages.ts): keep every answer true to the product. notYet.ts lists the limits.
 */
export const HOME_FAQS: Faq[] = [
  {
    qAr: "هل يعمل مع الطابعة وقارئ الباركود الموجودين عندي؟",
    qEn: "Will it work with the printer and barcode scanner I already have?",
    aAr: "قارئ الباركود الذي يكتب مثل لوحة المفاتيح يعمل بدون تعريف. والطباعة من المتصفح على أي طابعة معرّفة على جهازك: إيصال الكاشير بتصميم لورق 80 أو 58 مم، والفاتورة على A4. اطبع إيصالًا على طابعتك أثناء التجربة، قبل أن تشترك.",
    aEn: "A scanner that types like a keyboard works with no setup. Printing goes from the browser to any printer installed on your computer: the till's receipt is laid out for 80 or 58 mm paper, and invoices for A4. Print a receipt on your own printer during the trial, before you subscribe.",
  },
  {
    qAr: "عندي أصناف كثيرة. هل أكتبها واحدًا واحدًا؟",
    qEn: "I have a lot of products. Do I type them in one by one?",
    aAr: "لا. ترفعها من ملف إكسل، حتى 5,000 صف في الملف، وتراجع النتيجة قبل تسجيلها.",
    aEn: "No. You upload them from an Excel file, up to 5,000 rows at a time, and check the result before anything is saved.",
  },
  {
    qAr: "محلي ليس كمبيوتر ولا صيانة. هل ينفعني؟",
    qEn: "My shop isn't computers or repairs. Is it for me?",
    aAr: "نعم، لو تبيع بالقطعة أو بالمتر أو بالكيلو. الكاشير والمخزون والموقع واحد لكل محلات التجزئة، والصيانة قسم تضيفه لو احتجته. ولو أصنافك بمقاسات وألوان، راجع القائمة التي قبل الأسئلة.",
    aEn: "Yes, if you sell by the piece, the metre or the kilo. The till, the stock and the website are the same for every retail shop, and repairs is a section you add if you need it. If your products come in sizes and colours, read the list above these questions first.",
  },
  {
    qAr: "ماذا يحدث لو انقطع الإنترنت وأنا أبيع؟",
    qEn: "What happens if the internet drops while I'm selling?",
    aAr: "يكمل الكاشير البيع. تبقى الفواتير على الجهاز وتُرسل وحدها عندما يرجع الاتصال، ويُطبع إيصالها بعد الإرسال. يلزم أن تكون فتحت الكاشير على هذا الجهاز مرة وأنت متصل. أما بقية الشاشات وموقع المحل فتحتاج إلى الإنترنت.",
    aEn: "The till keeps selling. The invoices stay on the device and are sent by themselves when the connection is back, and their receipts print after that. You need to have opened the till on that device once while online. The other screens and your shop's website need the internet.",
  },
  {
    qAr: "هل يصدر ميزان الإيصال الإلكتروني للضرائب؟",
    qEn: "Does Mizan issue e-receipts to the Egyptian Tax Authority (ETA)?",
    aAr: "لا. ميزان لا يرسل الفواتير أو الإيصالات إلى منظومة مصلحة الضرائب. لو محلك مسجل في ضريبة القيمة المضافة، يظهر الرقم الضريبي والضريبة على فواتيره.",
    aEn: "No. Mizan doesn't send invoices or receipts to the tax authority's system. If your shop is registered for VAT, its tax number and the VAT appear on its invoices.",
  },
  {
    qAr: "هل شاشات ميزان بالإنجليزية؟",
    qEn: "Are Mizan's own screens in English?",
    aAr: "الأصناف والصيانة وطلبات الموقع بالعربية والإنجليزية، وبقية الشاشات أغلبها بالعربية. أما موقع محلك فباللغتين.",
    aEn: "Products, repairs and website orders are in English and Arabic. The till, stock, shifts and most other screens are still in Arabic. Your shop's website is in both languages.",
  },
];
