/**
 * What Mizan doesn't do yet, shown on the home page before the questions so a shop knows before it
 * subscribes. One entry per limit: the pull request that ships it deletes its entry here, and adds the
 * feature to the pages it belongs on. An "also" comment names the other text that
 * says the same thing.
 */
export interface NotYet {
  id: string;
  titleAr: string;
  titleEn: string;
  textAr: string;
  textEn: string;
  link?: { href: string; ar: string; en: string };
}

export const NOT_YET: NotYet[] = [
  {
    // also: faqs.ts "ETA".
    id: "tax-receipt",
    titleAr: "الإيصال الإلكتروني والفاتورة الإلكترونية",
    titleEn: "E-receipts and e-invoices for the tax authority",
    textAr: "ميزان غير مرتبط بمنظومة الضرائب. لو اسم محلك في قرار إلزام من المصلحة، فميزان لا يكفيك الآن. تأكد برقمك الضريبي من صفحة الاستعلام على موقع المصلحة.",
    textEn: "Mizan isn't connected to the Egyptian Tax Authority. If a decision by the authority names your shop, Mizan isn't enough for you today. Check your tax number on the authority's inquiry page.",
    link: { href: "https://www.eta.gov.eg/ar/ereceipt-inquiry", ar: "صفحة الاستعلام", en: "Inquiry page" },
  },
  {
    // also: faqs.ts "another kind of shop".
    id: "sizes-colours",
    titleAr: "المقاسات والألوان",
    titleEn: "Sizes and colours",
    textAr: "كل مقاس أو لون يُسجَّل كصنف مستقل.",
    textEn: "Each size or colour is entered as a product of its own.",
  },
  {
    id: "card-payment",
    titleAr: "الدفع بالبطاقة على موقع محلك",
    titleEn: "Card payment on your shop's website",
    textAr: "الزبون يدفع عند الاستلام أو في المحل.",
    textEn: "Customers pay on delivery or at the shop.",
  },
];
