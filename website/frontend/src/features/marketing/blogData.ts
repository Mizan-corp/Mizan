export interface BlogPost {
  slug: string;
  title: string;
  titleEn: string;
  excerpt: string;
  category: "engineering" | "retail" | "accounting" | "hardware";
  categoryLabel: string;
  readTime: string;
  date: string;
  /** The same date, ISO (structured data and the sitemap). */
  published: string;
  author: {
    name: string;
    role: string;
    avatar: string;
  };
  content: {
    intro: string;
    bodySections: {
      title: string;
      text: string;
      codeBlock?: {
        lang: string;
        code: string;
      };
    }[];
    conclusion: string;
  };
}

export const BLOG_POSTS: BlogPost[] = [
  {
    slug: "postgresql-rls-multi-tenancy",
    title: "كيف يعزل ميزان بيانات كل محل عن غيره داخل قاعدة البيانات نفسها؟",
    titleEn: "How Mizan keeps each shop's data apart, inside the database itself",
    excerpt:
      "كيف تعزل قاعدة البيانات نفسها بيانات كل منشأة عن غيرها، بدلًا من الاعتماد على تذكّر المبرمج لشرط واحد في كل استعلام.",
    category: "engineering",
    categoryLabel: "هندسة البرمجيات",
    readTime: "دقيقتان",
    date: "28 أكتوبر 2026",
    published: "2026-10-28",
    author: {
      name: "ميزان",
      role: "Mizan ERP",
      avatar: "/assets/marketing/avatar-1.webp",
    },
    content: {
      intro:
        "في نظام يخدم محلات كثيرة من قاعدة بيانات واحدة، أخطر خطأ هو أن يرى محل بيانات محل آخر. يمكن أن يكون لكل محل قاعدة بيانات وحده، فتصبح كل ترقية عملًا مكررًا. ويمكن الاكتفاء بشرط WHERE tenant_id = :id في كل استعلام، فيكفي أن ينساه مبرمج مرة واحدة. ميزان يكتب الشرط، ويجعل قاعدة البيانات تفرضه أيضًا بميزة Row-Level Security في PostgreSQL.",
      bodySections: [
        {
          title: "1. ما هو Row-Level Security (RLS)؟",
          text:
            "Row-Level Security ميزة في PostgreSQL تحدد الصفوف التي تستطيع كل جلسة قراءتها أو تعديلها. تُطبَّق السياسة داخل قاعدة البيانات، فلا يصل إلى التطبيق أي صف خارجها.",
        },
        {
          title: "2. كيف يفعل ميزان سياسة الأمان؟",
          text:
            "كل طلب من مستخدم مسجل دخوله يحمل رقم مساحة عمله في توكن موقَّع. قبل قراءة أي بيانات، يضبط ميزان هذا الرقم في معاملة قاعدة البيانات، ثم يتأكد أن المستخدم يتبعها فعلًا:",
          codeBlock: {
            lang: "sql",
            code: "-- رقم مساحة العمل الحالية، لهذه المعاملة فقط\nSET LOCAL app.tenant_id = 'c935140b-71a2-4c28-9bc3-7a9120489912';\n\n-- حتى لو نسي المبرمج شرط WHERE،\n-- تعيد قاعدة البيانات أصناف هذا المحل فقط\nSELECT id, name, retail_price FROM products;",
          },
        },
        {
          title: "3. والجداول الجديدة؟",
          text:
            "كل جدول يخص محلًا يُبنى على قالب واحد في الكود اسمه TenantScoped، يضيف إليه عمود tenant_id والربط بمساحة العمل. وقبل كل إصدار يتأكد فحص آلي من أن السياسة مفعّلة على هذه الجداول كلها.",
        },
      ],
      conclusion:
        "الشرط مكتوب في الكود، وقاعدة البيانات تفرضه من تحته. فإذا نسيه مبرمج في استعلام، لا تظهر بيانات محل لمحل آخر.",
    },
  },
  // The post on ESC/POS commands and a Saudi tax QR was withdrawn (it described code Mizan doesn't have); nginx sends its address to /blog.
  {
    slug: "why-modular-erps-win",
    title: "شغّل الأقسام التي تحتاجها، وأضف الباقي عندما يكبر شغلك",
    titleEn: "Switch on the parts you need, and add the rest as you grow",
    excerpt:
      "ما الذي تبدأ به في ميزان، وما الذي يتغير عندما تضيف قسمًا أو تفتح نشاطًا ثانيًا.",
    category: "accounting",
    categoryLabel: "إدارة الأعمال",
    readTime: "دقيقة واحدة",
    date: "19 أكتوبر 2026",
    published: "2026-10-19",
    author: {
      name: "ميزان",
      role: "Mizan ERP",
      avatar: "/assets/marketing/avatar-3.webp",
    },
    content: {
      intro:
        "محل واحد بكاشير واحد لا يحتاج إلى كل ما تحتاجه شركة بفروع ومحاسب. لذلك ينقسم ميزان إلى أقسام يسمّيها «الوحدات»، وتختار منها ما يناسب شغلك اليوم.",
      bodySections: [
        {
          title: "1. ابدأ بما تستخدمه",
          text:
            "عند إنشاء حسابك تختار نشاطك، كبقالة أو صيدلية أو أدوات كهربائية، فتبدأ بالأقسام المناسبة له. ومن شاشة «الوحدات» تضيف قسمًا عندما تحتاجه، كالصيانة.",
        },
        {
          title: "2. الأقسام تعمل على البيانات نفسها",
          text:
            "ما يبيعه الكاشير يُخصم من مخزون الفرع، وتجده في التقارير، من غير أن تكتبه مرة ثانية. وإذا شغّلت المحاسبة، تُسجَّل المبيعات والمشتريات والمصروفات والمرتبات قيودًا في دفتر واحد.",
        },
        {
          title: "3. نشاط ثانٍ مختلف",
          text:
            "إذا كان عندك بقالة وفتحت صيدلية، تضيف لها مساحة عمل من لوحة المالك نفسها. لكل مساحة بياناتها وموظفوها واشتراكها.",
        },
      ],
      conclusion:
        "لا تحتاج إلى تشغيل كل شيء من أول يوم. ابدأ بالبيع والمخزون، وأضف الباقي عندما يطلبه شغلك.",
    },
  },
  // The post on a till that keeps sales offline was withdrawn when the cloud till didn't. nginx sends its address to /blog.
];
