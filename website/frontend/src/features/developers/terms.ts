/**
 * The Mizan developer terms (step 11b), in English and Arabic. VERSION matches
 * TERMS_VERSION in system/core/backend/app/platform/developers/service.py: raise both together
 * when this text changes, so every developer is asked to accept the new version before publishing.
 * The English text controls if the two languages conflict (section 9).
 * Settled by the owner on Nov 29, 2026: Egyptian law and Cairo courts, legal@allmizan.live for
 * legal and abuse reports, paid listings and revenue share in v2 (not this version), Arabic
 * translation with English controlling.
 */

export const TERMS_VERSION = "2026-11";
/** Shown under the title; the day this text was settled. */
export const TERMS_EFFECTIVE = "2026-11-29";

export type TermsBlock = string | { list: string[] };

export interface TermsSection {
  id: string;
  title: string;
  blocks: TermsBlock[];
}

export interface TermsContent {
  title: string;
  /** One line under the title: what this is and who signs it. */
  intro: string;
  sections: TermsSection[];
}

const en: TermsContent = {
  title: "Mizan Developer Terms",
  intro: "For anyone who publishes modules, themes or packages to the Mizan community catalog. Pre-production platform: no payouts, no real money, test listings only.",
  sections: [
    {
      id: "who",
      title: "1. Who this covers",
      blocks: [
        'These terms apply to anyone who publishes modules, themes or packages (.mzmo, .mzba, .mzth) to the Mizan community catalog (a "Developer"). "Mizan" is the platform operator.',
      ],
    },
    {
      id: "account",
      title: "2. Your account",
      blocks: [
        {
          list: [
            "Keep your API keys and CLI tokens secret. You are responsible for what is done with them.",
            "Give accurate contact details. Tell us if a key leaks, and revoke it.",
          ],
        },
      ],
    },
    {
      id: "publish",
      title: "3. What you publish",
      blocks: [
        {
          list: [
            "You keep ownership of your work. You give Mizan a limited licence to host, review, package, show and deliver it to workspaces that install it.",
            "You confirm you have the right to publish it, and that it does not copy someone else's code, brand or data.",
            "Publish only packaged artifacts. Mizan does not publish your source code.",
          ],
        },
      ],
    },
    {
      id: "review",
      title: "4. Review and listing rules",
      blocks: [
        {
          list: [
            "Every listing is reviewed before it goes live. We may reject, hold or remove a listing at any time, with a reason when we can give one.",
            "A module must declare what it reads and writes. It must not ask for more access than it uses.",
            "Customer data seen through a module may be used only to run that module for that customer. No selling it. No sharing it. No copying it out of the workspace.",
            "No malware, hidden tracking, attempts to break out of the sandbox, or attempts to weaken security.",
            "Classic appearance must keep working. A theme may change look only through the shipped options.",
          ],
        },
      ],
    },
    {
      id: "removal",
      title: "5. Safety and removal",
      blocks: [
        {
          list: [
            "If a module is a security or data risk, Mizan may disable it for all workspaces right away and tell you after.",
            "You will fix reported issues in a reasonable time. Unfixed critical issues lead to removal.",
          ],
        },
      ],
    },
    {
      id: "money",
      title: "6. Money (not active yet)",
      blocks: [
        "During the pre-production period there are no paid listings and no payouts. Paid listings and the revenue share will come in a later version of these terms (v2), not this one. Any future fees, revenue share or payout terms will be added as a new version of these terms, which you must accept before you can publish under it.",
      ],
    },
    {
      id: "liability",
      title: "7. Liability",
      blocks: [
        {
          list: [
            "Your module is your responsibility. Mizan is not liable for your module's behaviour.",
            "The platform is provided as is during pre-production, with no uptime promise.",
          ],
        },
      ],
    },
    {
      id: "changes",
      title: "8. Changes and ending",
      blocks: [
        {
          list: [
            "Mizan may update these terms. A new version asks you to accept again before you can publish.",
            "You can stop publishing and ask to remove your listings at any time. We may suspend accounts that break these terms.",
          ],
        },
      ],
    },
    {
      id: "law",
      title: "9. Law, language and contact",
      blocks: [
        {
          list: [
            "These terms are governed by the laws of Egypt. The courts of Cairo, Egypt have exclusive jurisdiction over disputes under them.",
            "An Arabic translation of these terms is provided for convenience. If the Arabic and English texts conflict, the English text controls.",
            "Legal notices and abuse reports go to: legal@allmizan.live.",
          ],
        },
      ],
    },
  ],
};

const ar: TermsContent = {
  title: "شروط مطوري ميزان",
  intro: "لكل من ينشر وحدات أو مظاهر أو حزمًا في كتالوج مجتمع ميزان. المنصة في مرحلة ما قبل الإطلاق: لا مدفوعات ولا أموال حقيقية، وقوائم تجريبية فقط.",
  sections: [
    {
      id: "who",
      title: "1. على من تنطبق هذه الشروط",
      blocks: [
        "تنطبق هذه الشروط على كل من ينشر وحدات أو مظاهر أو حزمًا (.mzmo أو .mzba أو .mzth) في كتالوج مجتمع ميزان («المطور»). و«ميزان» هي الجهة المشغّلة للمنصة.",
      ],
    },
    {
      id: "account",
      title: "2. حسابك",
      blocks: [
        {
          list: [
            "حافظ على سرية مفاتيح API ورموز سطر الأوامر الخاصة بك. أنت مسؤول عن كل ما يتم باستخدامها.",
            "قدّم بيانات تواصل صحيحة. وأخبرنا إذا تسرّب مفتاح من مفاتيحك، وقم بإلغائه.",
          ],
        },
      ],
    },
    {
      id: "publish",
      title: "3. ما تنشره",
      blocks: [
        {
          list: [
            "تحتفظ بملكية عملك. وتمنح ميزان ترخيصًا محدودًا لاستضافته ومراجعته وتعبئته وعرضه وتسليمه إلى مساحات العمل التي تثبّته.",
            "تقرّ بأن لديك الحق في نشره، وأنه لا ينسخ كودًا أو علامة تجارية أو بيانات تخص الغير.",
            "انشر الحزم المجمّعة فقط. ميزان لا تنشر كودك المصدري أبدًا.",
          ],
        },
      ],
    },
    {
      id: "review",
      title: "4. قواعد المراجعة والإدراج",
      blocks: [
        {
          list: [
            "كل قائمة تُراجع قبل نشرها. ويجوز لنا رفض أي قائمة أو تعليقها أو إزالتها في أي وقت، مع ذكر السبب متى أمكن.",
            "يجب أن تعلن الوحدة ما تقرؤه وما تكتبه صراحةً، ولا يجوز أن تطلب صلاحيات أكثر مما تستخدم.",
            "بيانات العملاء التي تطلع عليها الوحدة تُستخدم فقط لتشغيل تلك الوحدة لذلك العميل. لا بيع لها ولا مشاركة ولا نسخ خارج مساحة العمل.",
            "يُمنع أي برمجيات خبيثة أو تتبع خفي أو محاولات للخروج من بيئة العزل أو لإضعاف الأمان.",
            "يجب أن يبقى المظهر الكلاسيكي يعمل كما هو. ولا يجوز للمظهر تغيير الشكل إلا من خلال الخيارات المتاحة رسميًا.",
          ],
        },
      ],
    },
    {
      id: "removal",
      title: "5. الأمان والإزالة",
      blocks: [
        {
          list: [
            "إذا شكّلت الوحدة خطرًا أمنيًا أو خطرًا على البيانات، يجوز لميزان تعطيلها فورًا لكل مساحات العمل وإبلاغك بعد ذلك.",
            "تلتزم بإصلاح المشكلات المُبلَّغ عنها خلال مدة معقولة. والمشكلات الحرجة غير المُصلَحة تؤدي إلى الإزالة.",
          ],
        },
      ],
    },
    {
      id: "money",
      title: "6. الأموال (غير مفعّلة بعد)",
      blocks: [
        "خلال مرحلة ما قبل الإطلاق لا توجد قوائم مدفوعة ولا مدفوعات للمطورين. القوائم المدفوعة ونسبة المشاركة في الإيرادات ستأتي في إصدار لاحق من هذه الشروط (v2) وليس في هذا الإصدار. أي رسوم أو نسبة مشاركة أو شروط دفع مستقبلية ستُضاف كإصدار جديد من هذه الشروط، ويجب أن توافق عليه قبل أن تنشر بموجبه.",
      ],
    },
    {
      id: "liability",
      title: "7. المسؤولية",
      blocks: [
        {
          list: [
            "وحدتك مسؤوليتك. ميزان غير مسؤولة عن سلوك وحدتك.",
            "تُقدَّم المنصة «كما هي» خلال مرحلة ما قبل الإطلاق، دون أي ضمان لاستمرارية الخدمة.",
          ],
        },
      ],
    },
    {
      id: "changes",
      title: "8. التعديلات والإنهاء",
      blocks: [
        {
          list: [
            "يجوز لميزان تحديث هذه الشروط. وأي إصدار جديد يتطلب موافقتك مرة أخرى قبل أن تتمكن من النشر.",
            "يمكنك التوقف عن النشر وطلب إزالة قوائمك في أي وقت. ويجوز لنا تعليق الحسابات التي تخالف هذه الشروط.",
          ],
        },
      ],
    },
    {
      id: "law",
      title: "9. القانون واللغة والتواصل",
      blocks: [
        {
          list: [
            "تخضع هذه الشروط لقوانين جمهورية مصر العربية. وتختص محاكم القاهرة، مصر، حصريًا بالنزاعات الناشئة عنها.",
            "تُوفَّر الترجمة العربية لهذه الشروط للتيسير. وإذا تعارض النصان العربي والإنجليزي، يسود النص الإنجليزي.",
            "تُرسَل الإشعارات القانونية وبلاغات إساءة الاستخدام إلى: legal@allmizan.live.",
          ],
        },
      ],
    },
  ],
};

export const DEVELOPER_TERMS: Record<"en" | "ar", TermsContent> = { en, ar };
