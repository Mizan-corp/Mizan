import { Link } from "@app/seo/LocaleLink";
import {
  BarChart3,
  ShoppingCart,
  Users,
  Layers,
  Box,
  Globe,
  Truck,
  Wallet,
  Wrench,
  Check,
  ArrowRight,
  ArrowLeft,
} from "lucide-react";
import { Button } from "@/components/kit/button";
import { MarketingLayout } from "./MarketingLayout";
import { useTranslation } from "@/i18n";
import { TRIAL_DAYS } from "@/lib/plans";
import { ProductScreen, SAMPLE_NOTE } from "./components/ProductScreen";

/** Where each module is explained in depth: its page, or its chapter of the user guide. */
const FEATURE_DETAIL: Record<string, string> = {
  till: "/docs/modules/pos",
  stock: "/features/inventory",
  suppliers: "/docs/modules/purchasing",
  money: "/docs/modules/accounting",
};

export default function FeaturesPage() {
  const { locale } = useTranslation();
  const isAr = locale === "ar";

  const coreFeatures = [
    {
      id: "website",
      titleAr: "موقع لمحلك",
      titleEn: "A website for your shop",
      descAr: "موقع بأصنافك وأسعارك تجهّزه بنفسك، والصنف الذي في المحل هو الذي على الموقع.",
      descEn: "A site with your products and prices that you set up yourself. What's in the shop is what's on the site.",
      icon: Globe,
      badgeAr: "الموقع",
      badgeEn: "Website",
      itemsAr: [
        "زر على كل صنف يظهره على الموقع أو يخفيه",
        "حتى 12 صورة للصنف، ومواصفاته في جدول",
        "الزبون يبحث ويصفّي بالسعر والماركة والقسم",
        "بالعربية والإنجليزية: تكتب أنت الاسم الإنجليزي للصنف",
      ],
      itemsEn: [
        "A switch on each product shows it on the site or hides it",
        "Up to 12 photos a product, with its specs in a table",
        "Customers search, and filter by price, brand and category",
        "In Arabic and English: you type each product's English name",
      ],
    },
    {
      id: "orders",
      titleAr: "الطلبات والتوصيل",
      titleEn: "Orders and delivery",
      descAr: "الزبون يطلب بالاسم ورقم الموبايل ويدفع عند الاستلام، والطلب يظهر عندك في ميزان.",
      descEn: "Customers order with a name and a mobile number and pay on delivery. The order shows up in Mizan.",
      icon: Truck,
      badgeAr: "الموقع",
      badgeEn: "Website",
      itemsAr: [
        "سعر توصيل لكل منطقة، أو استلام من المحل",
        "الزبون يرى موعد الوصول قبل أن يطلب",
        "تنبيه داخل ميزان عندما يصل طلب، ورسالة واتساب جاهزة ترسلها للزبون",
        "عندما تؤكد الطلب تُخصم البضاعة من المخزن",
        "مراحل الطلب تسمّيها كما تحب",
      ],
      itemsEn: [
        "A delivery price for each area, or pickup from the shop",
        "Customers see the arrival date before they order",
        "An alert inside Mizan when an order comes in, and a WhatsApp message ready for you to send",
        "Confirm an order and the goods leave your stock",
        "Name the order's stages the way you work",
      ],
    },
    {
      id: "till",
      titleAr: "الكاشير",
      titleEn: "The till",
      descAr: "تبيع بالباركود أو بالضغط على صورة الصنف، والمخزون يُخصم مع الفاتورة.",
      descEn: "Sell by barcode or by clicking the product's photo. The stock goes down with the invoice.",
      icon: ShoppingCart,
      badgeAr: "البيع",
      badgeEn: "Selling",
      itemsAr: [
        "كاش أو محفظة أو جزء من كل واحدة، وميزان يسجّل ما دُفع",
        "تكتب الكمية، ولو مترًا ونصفًا، وتعلّق الفاتورة وترجع إليها",
        "خصم على الصنف أو على الفاتورة، بحد أقصى تحدده أنت للكاشير",
        "لو انقطع الإنترنت، تبقى الفواتير على الجهاز وتُرسل عندما يرجع",
        "مرتجع للفاتورة كلها أو جزء منها، والبضاعة ترجع إلى المخزن",
      ],
      itemsEn: [
        "Cash, a mobile wallet or part of each: Mizan records what was paid",
        "Type the quantity, even a metre and a half, and hold a sale to come back to",
        "A discount on an item or the whole sale, up to the maximum you set for cashiers",
        "If the internet drops, invoices stay on the device and are sent when it's back",
        "Return all or part of an invoice, and the goods go back into stock",
      ],
    },
    {
      id: "drawer",
      titleAr: "الوردية والدرج",
      titleEn: "Shifts and the drawer",
      descAr: "تفتح الوردية بالعهدة وتغلقها بعدّ الفلوس، فتعرف الفرق في نفس اليوم.",
      descEn: "Open a shift with a float and close it by counting the cash, so you know the difference the same day.",
      icon: Wallet,
      badgeAr: "البيع",
      badgeEn: "Selling",
      itemsAr: [
        "المتوقع في الدرج محسوب من المبيعات والمرتجعات والمصروفات",
        "العجز أو الزيادة يظهر عندما تكتب المبلغ المعدود",
        "ورقة تسليم تُطبع مع الإغلاق",
        "كل كاشير يبيع على الفرع الذي حددته له",
      ],
      itemsEn: [
        "The expected cash is worked out from sales, returns and expenses",
        "Type what you counted and see if it's short or over",
        "A handover sheet to print when you close",
        "Each cashier sells in the branch you gave them",
      ],
    },
    {
      id: "repairs",
      titleAr: "تذاكر الصيانة",
      titleEn: "Repair tickets",
      descAr: "كل جهاز تستلمه له كود ومراحل حتى التسليم. تضيف القسم من صفحة «شكل الشغل».",
      descEn: "Every device you take in gets a code and stages until it's handed back. You add this section from the “How you work” page.",
      icon: Wrench,
      badgeAr: "الورشة",
      badgeEn: "Workshop",
      itemsAr: [
        "إيصال استلام يُطبع بشروط محلك",
        "رسالة واتساب مكتوبة لكل مرحلة، ترسلها بضغطة من رقم محلك",
        "العميل يتابع جهازه من موقعك بالكود ورقم موبايله",
        "سعر التصليح يوافق عليه العميل، ولو تغيّر يوافق من جديد",
      ],
      itemsEn: [
        "An intake receipt to print, with your shop's own terms",
        "A WhatsApp message written for each stage: one tap, sent from your shop's number",
        "Customers follow the device on your site with the code and their number",
        "The customer approves the repair price, and approves again if it changes",
      ],
    },
    {
      id: "stock",
      titleAr: "الأصناف والمخزون",
      titleEn: "Products and stock",
      descAr: "رصيد كل صنف في كل فرع، وكل حركة عليه مكتوبة بتاريخها.",
      descEn: "What you have of each product in each branch, with every movement and its date.",
      icon: Layers,
      badgeAr: "المخزن",
      badgeEn: "Stock",
      itemsAr: [
        "استيراد الأصناف من إكسل، حتى 5,000 صف في الملف",
        "قائمة بما وصل إلى حد الطلب",
        "ملصقات باركود بتصميم لبكرة الملصقات أو ورق A4",
        "تحويل بين الفروع بإذن صرف مطبوع",
        "تسجيل التالف بسببه، وأكثر من باركود للصنف",
      ],
      itemsEn: [
        "Import products from Excel, up to 5,000 rows a file",
        "A list of everything at its reorder level",
        "Barcode labels, laid out for a label roll or an A4 sheet",
        "Move goods between branches with a printed issue note",
        "Record damaged goods and why, and give a product several barcodes",
      ],
    },
    {
      id: "customers",
      titleAr: "العملاء والآجل",
      titleEn: "Customers and credit",
      descAr: "تعرف من عليه فلوس وكم ومنذ متى، وتحدد لكل عميل حدًا.",
      descEn: "Know who owes you, how much and since when, and set a limit for each customer.",
      icon: Users,
      badgeAr: "الحسابات",
      badgeEn: "Accounts",
      itemsAr: [
        "البيع الآجل يتوقف لو تجاوز العميل حده",
        "الديون حسب عمرها: 30 و60 و90 يومًا",
        "كشف حساب بكل حركة على الشاشة",
        "تسجيل الدفعات، والتراجع عن دفعة سُجلت بالخطأ",
        "رسالة واتساب مكتوبة برقم الفاتورة وإجماليها، ترسلها أنت",
      ],
      itemsEn: [
        "Credit sales stop when a customer passes the limit",
        "Debts by age: 30, 60 and 90 days",
        "An on-screen statement with every transaction",
        "Record payments, and reverse one entered by mistake",
        "A WhatsApp message written with the invoice's number and total, for you to send",
      ],
    },
    {
      id: "suppliers",
      titleAr: "الموردون والمشتريات",
      titleEn: "Suppliers and purchases",
      descAr: "أمر الشراء تستلمه كله أو على دفعات، وتعرف كم عليك لكل مورد.",
      descEn: "Receive a purchase order in one go or in parts, and see what you owe each supplier.",
      icon: Box,
      badgeAr: "المخزن",
      badgeEn: "Stock",
      itemsAr: [
        "تكلفة الصنف تُحسب مع كل استلام",
        "بكم اشتريت الصنف من قبل، ومن أي مورد",
        "قائمة بما تحتاج إلى شرائه، تحوّلها إلى أمر شراء",
        "مرتجع للمورد، وصورة فاتورته مع الأمر",
      ],
      itemsEn: [
        "The product's cost is worked out with each delivery",
        "What you paid for it before, and to which supplier",
        "A list of what to buy, which you turn into a purchase order",
        "Returns to a supplier, and a photo of their invoice on the order",
      ],
    },
    {
      id: "money",
      titleAr: "المصروفات والمرتبات والمحاسبة",
      titleEn: "Expenses, payroll and accounting",
      descAr: "رصيد الخزنة والمحافظ والبنك، والمرتبات من الحضور. والمحاسبة الكاملة تشغّلها عندما تحتاجها.",
      descEn: "The balance of the safe, the wallets and the bank, and pay worked out from attendance. You switch on full accounting when you need it.",
      icon: BarChart3,
      badgeAr: "الحسابات",
      badgeEn: "Accounts",
      itemsAr: [
        "المصروف يخرج من الخزنة بعد اعتماده",
        "الحضور تكتبه أو تستورده من ملف جهاز البصمة",
        "السلفة تُخصم، والباقي يُرحّل إلى الشهر التالي",
        "مع المحاسبة: قيود وميزان مراجعة وقائمة دخل وميزانية",
      ],
      itemsEn: [
        "An expense leaves the safe once it's approved",
        "Type in attendance or import your fingerprint device's file",
        "Advances are deducted, and what's left moves to next month",
        "With accounting on: journal entries, trial balance, income statement and balance sheet",
      ],
    },
  ];

  return (
    <MarketingLayout>
      <div className="py-12 sm:py-20 space-y-16 sm:space-y-24 bg-[#FAF6F0] text-[#262321]">
        {/* 1. Hero Header */}
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8 text-center space-y-5">
          <h1
            className={`text-4xl sm:text-5xl lg:text-6xl font-normal text-[#262321] tracking-tight max-w-4xl mx-auto leading-tight ${
              isAr ? "font-serif-ar" : "font-serif-en"
            }`}
          >
            {isAr
              ? "ما يفعله ميزان لمحلك"
              : "What Mizan does for your shop"}
          </h1>

          <p className="max-w-2xl mx-auto text-sm sm:text-base text-[#77716E] leading-relaxed">
            {isAr
              ? "من الموقع إلى الدرج: كل قسم وما يعطيك إياه، بالتفاصيل. وما لا يفعله ميزان الآن مكتوب في الصفحة الرئيسية."
              : "From the website to the cash drawer: what each section gives you, in detail. What Mizan doesn't do yet is listed on the home page."}
          </p>
        </div>

        {/* 2. Feature cards */}
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6 sm:gap-8">
            {coreFeatures.map((feat) => {
              const Icon = feat.icon;
              return (
                <div
                  key={feat.id}
                  className="rounded-3xl border border-[#DECFC0] bg-[#FFFFFF] p-6 sm:p-8 shadow-md hover:shadow-xl hover:-translate-y-1 transition-all flex flex-col justify-between space-y-6"
                >
                  <div className="space-y-4">
                    <div className="flex items-center justify-between">
                      <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-[#FAF0E4] text-[#651E2C] shadow-xs">
                        <Icon className="h-6 w-6" />
                      </div>
                      <span className="text-xs font-bold text-[#651E2C] bg-[#651E2C]/10 px-3 py-1 rounded-full">
                        {isAr ? feat.badgeAr : feat.badgeEn}
                      </span>
                    </div>

                    <h2
                      className={`text-xl font-bold text-[#262321] ${
                        isAr ? "font-serif-ar" : "font-serif-en text-2xl font-normal"
                      }`}
                    >
                      {isAr ? feat.titleAr : feat.titleEn}
                    </h2>

                    <p className="text-xs sm:text-sm text-[#77716E] leading-relaxed">
                      {isAr ? feat.descAr : feat.descEn}
                    </p>

                    <div className="pt-2 border-t border-[#E6DCD2] space-y-2">
                      {(isAr ? feat.itemsAr : feat.itemsEn).map((item, idx) => (
                        <div key={idx} className="flex items-start gap-2 text-xs text-[#55504D]">
                          <Check className="h-3.5 w-3.5 text-[#27835C] shrink-0 mt-0.5" />
                          <span>{item}</span>
                        </div>
                      ))}
                    </div>
                  </div>

                  {FEATURE_DETAIL[feat.id] && (
                    <Link
                      to={FEATURE_DETAIL[feat.id]}
                      className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#651E2C] hover:text-[#521723] pt-2"
                    >
                      <span>
                        {isAr ? `التفاصيل: ${feat.titleAr}` : `More about: ${feat.titleEn}`}
                      </span>
                      {isAr ? <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" /> : <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />}
                    </Link>
                  )}
                </div>
              );
            })}
          </div>
        </div>

        {/* 3. Reports */}
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <div className="rounded-3xl border border-[#DECFC0] bg-[#FAF0E4]/60 p-8 sm:p-14 shadow-xl space-y-8">
            <div className="max-w-2xl space-y-3">
              <span className="text-xs font-bold uppercase tracking-widest text-[#B86B76]">
                {isAr ? "التقارير" : "REPORTS"}
              </span>
              <h2
                className={`text-3xl sm:text-4xl font-normal text-[#262321] tracking-tight ${
                  isAr ? "font-serif-ar" : "font-serif-en"
                }`}
              >
                {isAr ? "مبيعات اليوم أول ما تفتح ميزان" : "The day's sales, as soon as you open Mizan"}
              </h2>
              <p className="text-xs sm:text-sm text-[#77716E] leading-relaxed">
                {isAr
                  ? "مبيعات المحل والموقع باليوم والشهر، والأصناف الأكثر مبيعًا، وكل كاشير باع بكم. طلب الموقع يدخل في المبيعات عندما يكتمل، وتوصيله في سطر وحده. والربح يظهر صحيحًا لو كتبت تكلفة أصنافك."
                  : "Sales from the shop and the website by day and month, your best sellers, and what each cashier sold. A website order counts as a sale once it's completed, with its delivery on a line of its own. Profit is right if you've entered what your products cost."}
              </p>
            </div>

            <div className="rounded-2xl border border-[#DECFC0] bg-[#FFFFFF] shadow-lg overflow-hidden">
              <ProductScreen name="day" className="block w-full h-auto" />
            </div>
            <p className="text-xs text-[#77716E]">{isAr ? SAMPLE_NOTE.ar : `${SAMPLE_NOTE.en} This screen is still in Arabic.`}</p>
          </div>
        </div>

        {/* 4. CTA */}
        <div className="mx-auto max-w-4xl px-4 sm:px-6 lg:px-8 text-center space-y-5">
          <h2
            className={`text-2xl sm:text-3xl lg:text-4xl font-normal text-[#262321] tracking-tight ${
              isAr ? "font-serif-ar" : "font-serif-en"
            }`}
          >
            {isAr ? `جرّبها على محلك ${TRIAL_DAYS} يومًا مجانًا` : `Try them on your shop, free for ${TRIAL_DAYS} days`}
          </h2>
          <div className="flex justify-center pt-2">
            <Button
              size="lg"
              className="bg-[#651E2C] text-[#FAF6F0] hover:bg-[#521723] rounded-full px-8 py-3.5 text-sm font-semibold shadow-lg"
              render={<Link to="/signup" />}
              nativeButton={false}
            >
              <span>{isAr ? "ابدأ التجربة المجانية" : "Start the free trial"}</span>
              {isAr ? <ArrowLeft className="h-4 w-4 ms-2" /> : <ArrowRight className="h-4 w-4 ms-2" />}
            </Button>
          </div>
        </div>
      </div>
    </MarketingLayout>
  );
}
