/**
 * The pricing page's questions. Also the website's FAQPage structured data, so keep them true to
 * the terms (website/frontend/src/features/legal/documents.ts) and visible on the page.
 */
import { HOW_TO_PAY, TRIAL_DAYS } from "@/lib/plans";

export interface Faq {
  qAr: string;
  qEn: string;
  aAr: string;
  aEn: string;
}

export const PRICING_FAQS: Faq[] = [
  {
    qAr: "هل أحتاج بطاقة بنكية لأبدأ التجربة؟",
    qEn: "Do I need a bank card to start the trial?",
    aAr: `لا. تبدأ ${TRIAL_DAYS} يومًا بدون أي وسيلة دفع، في حدود باقة التجربة.`,
    aEn: `No. You get ${TRIAL_DAYS} days with no payment details, within the trial plan's limits.`,
  },
  {
    qAr: "كيف أدفع الاشتراك؟",
    qEn: "How do I pay?",
    aAr: HOW_TO_PAY.ar,
    aEn: HOW_TO_PAY.en,
  },
  {
    qAr: "هل يتجدد الاشتراك تلقائيًا؟",
    qEn: "Does the subscription renew by itself?",
    aAr: "لا. تدفع شهرًا أو سنة مقدمًا، ولو لم تدفع المدة التالية ينتهي الاشتراك مع آخر المدة المدفوعة.",
    aEn: "No. You pay for a month or a year in advance. If you don't pay for the next one, the subscription ends with the period you paid for.",
  },
  {
    qAr: "ماذا يحدث لو تجاوزت حد الفواتير؟",
    qEn: "What happens if I go over the invoice limit?",
    aAr: "يستمر البيع كالمعتاد، وتُسجَّل كل فاتورة. يصلك تنبيه عند 80% من الحد وعند بلوغه، لتنتقل إلى باقة أكبر لو كان هذا حجم شغلك كل شهر. ويبدأ العدّ من جديد أول كل شهر.",
    aEn: "You keep selling and every invoice is recorded. You get a notice at 80% of the limit and when you reach it, so you can move to a bigger plan if you sell this much every month. The count starts again on the 1st.",
  },
  {
    qAr: "ماذا يحدث لبياناتي لو أوقفت الاشتراك؟",
    qEn: "What happens to my data if I stop?",
    aAr: "تبقى محفوظة. تدخل وتراها وتنزّل مبيعاتك إكسل، ولا تسجّل شيئًا جديدًا حتى تجدد.",
    aEn: "It's kept. You can sign in, look at it and download your sales to Excel, but you can't record anything new until you renew.",
  },
  {
    qAr: "هل يمكنني استرداد فلوسي؟",
    qEn: "Can I get my money back?",
    aAr: "نعم، لو طلبت خلال 14 يومًا من أول دفعة لمساحة العمل. نرد المبلغ كاملًا إلى وسيلة الدفع نفسها. التفاصيل في سياسة الاسترداد.",
    aEn: "Yes, if you ask within 14 days of a workspace's first payment. We return the full amount to the same payment method. The refund policy has the details.",
  },
];
