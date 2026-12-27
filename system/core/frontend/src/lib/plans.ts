import data from "../../../backend/app/catalog/plans.json";

/* The plans come from the one plans file, app/catalog/plans.json, which billing also enforces.
   Never type a price, limit or plan feature here or in a screen. */

type Lang = "ar" | "en";
export type Text = Record<Lang, string>;

export interface PlanLimits {
  max_users: number;
  max_branches: number;
  /** Confirmed sales invoices a month (see INVOICE_LIMIT). */
  max_monthly_sales: number;
  max_storage_mb: number;
}

export interface Plan {
  id: string;
  name: string;
  /** The plan's short name in badges and lists ("البداية" / "Starter"). */
  short: Text;
  /** Null: sold by agreement, "contact us" instead of a price, and no online checkout. */
  price_egp: number | null;
  price_annual_egp: number | null;
  popular?: boolean;
  tagline: string;
  features: string[];
  limits: PlanLimits;
  /** English copy for the English pages (ADR-016); same claims as the Arabic. */
  en: { name: string; tagline: string; features: string[] };
}

export const ANNUAL_MONTHS: number = data.annual_months_charged;
export const UNLIMITED_FROM: Record<keyof PlanLimits, number | null> = data.unlimited_from;
export const TRIAL_DAYS: number = data.trial.days;
export const TRIAL_SUMMARY: Text = data.trial.summary;
export const ALL_ACTIVITIES: Text = data.all_activities;
export const INVOICE_LIMIT: { counts: Text; rule: Text } = data.invoice_limit;

/** How a shop pays today (no online payment yet). */
export const HOW_TO_PAY: Text = data.how_to_pay;

/** Setup by our team, and the launch offer while the plans file has one. */
export const SETUP: { label: Text; price: Text; offer: Text | null } = {
  label: data.setup.label,
  price: {
    ar: `${data.setup.label.ar}: ${data.setup.price_egp.toLocaleString("en-US")} ج.م مرة واحدة.`,
    en: `${data.setup.label.en}: ${data.setup.price_egp.toLocaleString("en-US")} EGP, once.`,
  },
  offer: data.setup.first_shops_free
    ? {
        ar: `مجانًا لأول ${data.setup.first_shops_free} محلات.`,
        en: `Free for the first ${data.setup.first_shops_free} shops.`,
      }
    : null,
};

export const PLANS: Plan[] = data.plans.map((p) => ({
  id: p.id,
  name: p.name.ar,
  short: p.short_name,
  price_egp: p.price_monthly_egp,
  price_annual_egp: p.price_monthly_egp == null ? null : p.price_monthly_egp * ANNUAL_MONTHS,
  popular: p.popular,
  tagline: p.tagline.ar,
  features: p.features.ar,
  limits: p.limits,
  en: { name: p.name.en, tagline: p.tagline.en, features: p.features.en },
}));

export const planById = (id: string): Plan | undefined => PLANS.find((p) => p.id === id);

/** Whether a limit is shown as unlimited (billing still enforces the number). */
export const isUnlimited = (key: keyof PlanLimits, n: number) => {
  const from = UNLIMITED_FROM[key];
  return from != null && n >= from;
};

/** A limit as the pricing pages print it: "5", "5,000", "5 GB" or unlimited. */
export function limitText(key: keyof PlanLimits, n: number, lang: Lang): string {
  if (isUnlimited(key, n)) return lang === "ar" ? "بلا حدود" : "Unlimited";
  if (key === "max_storage_mb") return `${(n / 1024).toLocaleString("en-US")} ${lang === "ar" ? "جيجابايت" : "GB"}`;
  return n.toLocaleString("en-US");
}

export const LIMIT_LABELS: Record<keyof PlanLimits, Text> = {
  max_users: { ar: "المستخدمون", en: "Users" },
  max_branches: { ar: "الفروع والمخازن", en: "Branches and warehouses" },
  max_monthly_sales: { ar: "فواتير البيع المؤكدة شهريًا", en: "Confirmed sales invoices a month" },
  max_storage_mb: { ar: "مساحة التخزين", en: "Storage" },
};

export type ComparisonValue = boolean | Text;
export const COMPARISON: { label: Text; values: Record<string, ComparisonValue> }[] = data.comparison;

/** An activity at sign-up. The ones on offer (activity.json "offered") carry `label_en` and one plain
 * line per language saying what the owner gets, only what exists (plans.test.ts checks them). */
export interface SectorOption {
  value: string;
  label: string;
  desc: string;
  label_en?: string;
  tagline?: string;
  tagline_en?: string;
}

export const SECTOR_OPTIONS: SectorOption[] = [
  { value: "retail", label: "تجارة، تجزئة، وسوبرماركت (Retail)", label_en: "Retail", desc: "سوبرماركت ومحلات ومعارض: بيع بالباركود والميزان، ومخزون وحسابات",
    tagline: "بيع بالباركود والميزان، ومخزون وحسابات لمحلك", tagline_en: "Barcode and scale-label sales, stock and accounts for your shop" },
  { value: "electronics", label: "محل صيانة وإلكترونيات (Repair & electronics shop)", desc: "لابتوبات وموبايلات وإكسسوارات، وصيانة أجهزة بكود متابعة للعميل" },
  { value: "fashion", label: "محل ملابس (Fashion retail)", desc: "ملابس رجالي وحريمي وأطفال: كاشير ومخزون القطع، وموقع بيستقبل الطلبات" },
  { value: "restaurant", label: "مطاعم، كافيهات، وضيافة (Restaurant)", desc: "إدارة صالة، طاولات، وشاشات مطبخ KDS تفاعلية وRestaurant-POS" },
  { value: "pharmacy", label: "صيدليات ومستلزمات طبية (Pharmacy)", label_en: "Pharmacy", desc: "دواء، تشغيلات، تواريخ صلاحية، رقابة صرف وتأمين صحي",
    tagline: "بيع الأدوية من الأقرب انتهاءً، ومتابعة التشغيلات والمخزون", tagline_en: "Medicines sold nearest expiry first, with batches and stock tracked" },
  { value: "healthcare", label: "عيادات ومراكز طبية ومستشفيات (Healthcare)", label_en: "Healthcare", desc: "ملفات مرضى، حجز مواعيد، روشتات، وفواتير تأمين طبي",
    tagline: "مواعيد وملفات مرضى وروشتات وفواتير ومطالبات تأمين", tagline_en: "Appointments, patient files, prescriptions, billing and insurance claims" },
  { value: "dental", label: "عيادة أسنان (Dental clinic)", desc: "ملفات المرضى ومواعيد الكشف، والعلاجات وأسعارها، وموقع للعيادة" },
  // Building trades: a till, stock, purchases and accounts, each on its own card.
  { value: "plumbing", label: "سباكة ومواد بناء", label_en: "Plumbing and building supplies", desc: "أدوات صحية ومواسير ومواد بناء: كاشير ومخزون ومشتريات وحسابات",
    tagline: "كاشير ومخزون ومشتريات وحسابات لمحلات السباكة ومواد البناء", tagline_en: "Till, stock, purchases and accounts for plumbing and building supply shops" },
  { value: "electrical", label: "أدوات كهربائية", label_en: "Electrical supplies", desc: "محلات الأدوات والمستلزمات الكهربائية: كاشير ومخزون ومشتريات وحسابات",
    tagline: "كاشير ومخزون ومشتريات وحسابات لمحلات الأدوات الكهربائية", tagline_en: "Till, stock, purchases and accounts for electrical supply shops" },
  { value: "tiles", label: "سيراميك وبلاط", label_en: "Ceramics and tiles", desc: "معارض السيراميك والبلاط: كاشير ومخزون ومشتريات وحسابات",
    tagline: "كاشير ومخزون ومشتريات وحسابات لمعارض السيراميك والبلاط", tagline_en: "Till, stock, purchases and accounts for tile showrooms" },
  { value: "paint", label: "دهانات", label_en: "Paints", desc: "محلات الدهانات: كاشير ومخزون ومشتريات وحسابات",
    tagline: "كاشير ومخزون ومشتريات وحسابات لمحلات الدهانات", tagline_en: "Till, stock, purchases and accounts for paint shops" },
];

export const PALETTE_OPTIONS = [
  { value: "mizan", hue: 350, label: "ميزان الفاخر (Warm Editorial Luxury)", desc: "الهوية الرسمية الفاخرة لمنظومة ميزان — درجات العنابي الملكي والأكس بلود وخلفية العاج الدافئ", swatch: "#651E2C" },
  { value: "slate", hue: 240, label: "سليت متوازن (Neutral SaaS)", desc: "مظهر حيادي راقٍ يعتمد على الحدود الدقيقة والتباين الصريح", swatch: "oklch(0.42 0.02 250)" },
  { value: "cobalt", hue: 250, label: "أزرق مؤسسي (Enterprise Cobalt)", desc: "نمط أنظمة تخطيط الموارد الكبرى (SAP / Oracle) ذو طابع رسمي", swatch: "oklch(0.45 0.16 250)" },
  { value: "emerald", hue: 155, label: "زمردي مالي (Emerald Ledger)", desc: "مثالي للدفاتر المالية، التدقيق المحاسبي، وإدارة الخزائن", swatch: "oklch(0.48 0.14 155)" },
  { value: "amber", hue: 75, label: "عنبري دافئ (Warm POS & Food)", desc: "مخصص للمطاعم والكافيهات ونقاط البيع السريعة لراحة العين", swatch: "oklch(0.58 0.16 75)" },
  { value: "monokai", hue: 255, label: "تباين داكن فائق (Terminal Contrast)", desc: "تباين بصري حاد وسواد عميق لشاشات الكاشير والمستودعات", swatch: "oklch(0.2 0.01 255)" },
];

export interface SectorModuleItem {
  id: string;
  label: string;
  desc: string;
  label_en?: string;
  desc_en?: string;
  badge?: string;
  defaultChecked?: boolean;
}

export const SECTOR_PRIMARY_ROUTES: Record<string, string> = {
  healthcare: "/clinic",
  restaurant: "/restaurant/tables",
  pharmacy: "/pharmacy",
  fashion: "/pos",
  retail: "/pos",
  electronics: "/pos",
  dental: "/clinic",
  plumbing: "/pos",
  electrical: "/pos",
  tiles: "/pos",
  paint: "/pos",
};

// What a workspace of each activity on offer starts with, only what exists. plans.test.ts holds the ids
// to the modules the activity installs and both languages to plain words.
const TILL: SectorModuleItem = { id: "pos", label: "الكاشير", desc: "بيع بالباركود، نقدي أو آجل، وطباعة الفاتورة",
  label_en: "Till", desc_en: "Barcode sales, cash or on credit, with a printed receipt" };
const STOCK: SectorModuleItem = { id: "inventory", label: "المخزون", desc: "رصيد كل صنف في كل فرع، والجرد والتحويل بين الفروع",
  label_en: "Stock", desc_en: "Each product's stock in each branch, counts and transfers between branches" };
const PURCHASES: SectorModuleItem = { id: "purchases", label: "المشتريات والموردون", desc: "أوامر الشراء واستلام البضاعة وحسابات الموردين",
  label_en: "Purchases and suppliers", desc_en: "Purchase orders, goods received and supplier accounts" };
const CASH: SectorModuleItem = { id: "finance", label: "الخزائن والمصروفات", desc: "حركة الخزائن والمصروفات وتقفيل الوردية",
  label_en: "Cash boxes and expenses", desc_en: "Cash box movements, expenses and closing the shift" };
const STAFF: SectorModuleItem = { id: "hr", label: "الموظفون والرواتب", desc: "الحضور والسلف وكشف الرواتب الشهري",
  label_en: "Staff and payroll", desc_en: "Attendance, advances and the monthly payroll" };
const INVOICES: SectorModuleItem = { id: "sales", label: "الفواتير وعروض الأسعار", desc: "فواتير البيع والمرتجعات وعروض الأسعار",
  label_en: "Invoices and quotations", desc_en: "Sales invoices, returns and quotations" };
const BUILDING_TRADE_MODULES: SectorModuleItem[] = [TILL, STOCK, PURCHASES, CASH];

export const SECTOR_MODULES_MAP: Record<string, SectorModuleItem[]> = {
  healthcare: [
    { id: "healthcare_clinic", label: "العيادة", desc: "المواعيد وملفات المرضى والروشتات والتحاليل والفواتير ومطالبات التأمين",
      label_en: "Clinic", desc_en: "Appointments, patient files, prescriptions, lab requests, billing and insurance claims" },
    { id: "pharmacy", label: "صيدلية العيادة", desc: "الأدوية وبدائلها بالاسم العلمي، وسجل الأدوية المراقبة",
      label_en: "Clinic pharmacy", desc_en: "Medicines, alternatives with the same scientific name, and the controlled-drugs log" },
    { ...STOCK, label: "المستلزمات والمخزون", label_en: "Supplies and stock" },
    CASH, STAFF,
  ],
  restaurant: [
    { id: "restaurant", label: "إدارة الصالة والطاولات التفاعلية", desc: "خريطة الطاولات اللحظية، نقل وحجز الطاولات، وتقسيم الفواتير", badge: "صالة", defaultChecked: true },
    { id: "kitchen_kds", label: "شاشات المطبخ الذكية (KDS)", desc: "وصول الطلبات اللحظي لرؤساء الأقسام، مؤقتات الطهي، وتنبيه الجاهزية", badge: "مطبخ", defaultChecked: true },
    { id: "pos", label: "كاشير ونقطة بيع المطاعم السريعة", desc: "فواتير لمسية سريعة، تعديلات الوجبات (Modifiers)، وخدمة التوصيل", badge: "كاشير", defaultChecked: true },
    { id: "recipe_bom", label: "شجرة الوصفات وحسم المكونات (BOM)", desc: "استهلاك المواد الخام من المستودع مع كل وجبة لمراقبة الهالك بدقة", badge: "تكاليف", defaultChecked: true },
    { id: "inventory", label: "مخزن الأغذية والمشروبات (F&B)", desc: "تتبع صلاحيات اللحوم والخضار، التوريد الدوري، وتنبيهات النواقص", badge: "مخزون", defaultChecked: true },
    { id: "finance", label: "تقفيل الوردية اليومية (Z-Report)", desc: "مطابقة درج النقدية، محافظ الدفع وتطبيقات التوصيل (طلبات/هنقرستيشن)", badge: "مالية", defaultChecked: true },
  ],
  pharmacy: [
    { id: "pharmacy", label: "الصيدلية", desc: "الأدوية وبدائلها بالاسم العلمي، وسجل الأدوية المراقبة",
      label_en: "Pharmacy", desc_en: "Medicines, alternatives with the same scientific name, and the controlled-drugs log" },
    { id: "batches", label: "التشغيلات والصلاحية", desc: "البيع من الأقرب انتهاءً، ومنع بيع المنتهي",
      label_en: "Batches and expiry", desc_en: "Sells the nearest expiry first and refuses expired stock" },
    TILL, STOCK, PURCHASES, CASH,
  ],
  plumbing: BUILDING_TRADE_MODULES,
  electrical: BUILDING_TRADE_MODULES,
  tiles: BUILDING_TRADE_MODULES,
  paint: BUILDING_TRADE_MODULES,
  electronics: [
    { id: "pos", label: "كاشير وفواتير البيع", desc: "بيع الأجهزة والإكسسوارات بالباركود، والفواتير والمرتجعات", badge: "كاشير", defaultChecked: true },
    { id: "inventory", label: "المنتجات والمخزون", desc: "حالة المنتج (جديد، مستعمل، مجدد)، الضمان بالشهور، ومحتويات العلبة", badge: "مخزون", defaultChecked: true },
    { id: "website", label: "الموقع وتتبع الصيانة", desc: "تذاكر الصيانة بمراحلها وكود متابعة للعميل، وطلبات الموقع", badge: "صيانة", defaultChecked: true },
    { id: "helpdesk", label: "خدمات الصيانة وطلبات الخدمة", desc: "الخدمات اللي بتعرضها على الموقع وطلبات العملاء ليها", badge: "خدمات", defaultChecked: true },
    { id: "purchases", label: "المشتريات وقطع الغيار", desc: "توريدات الموردين وقطع الغيار وفواتير الشراء", badge: "مشتريات", defaultChecked: true },
    { id: "finance", label: "الخزينة والمالية", desc: "الخزينة والمصروفات وتقفيل اليومية", badge: "مالية", defaultChecked: true },
  ],
  dental: [
    { id: "healthcare_clinic", label: "ملفات المرضى والمواعيد", desc: "ملف لكل مريض بالحساسيات والأمراض المزمنة والتأمين، ومواعيد الكشف بجدول كل طبيب", badge: "أساسي", defaultChecked: true },
    { id: "helpdesk", label: "العلاجات وأسعارها", desc: "العلاجات اللي بتعرضها على موقع العيادة بسعر يبدأ من، واستفسارات المرضى عنها", badge: "علاجات", defaultChecked: true },
    { id: "website", label: "موقع العيادة", desc: "صفحات العيادة وعلاجاتها، وزرار واتساب واتصال للمرضى", badge: "موقع", defaultChecked: true },
    { id: "finance", label: "الخزينة والإيرادات", desc: "تحصيل الكشوفات والعلاجات، والمصروفات وتقفيل اليومية", badge: "مالية", defaultChecked: true },
    { id: "hr", label: "الأطباء والمساعدين", desc: "ملفات الفريق والحضور والمرتبات", badge: "فريق", defaultChecked: true },
  ],
  retail: [
    { ...TILL, desc: "بيع بالباركود وملصقات الميزان، نقدي أو آجل، وطباعة الفاتورة", desc_en: "Barcode and scale-label sales, cash or on credit, with a printed receipt" },
    STOCK, INVOICES, PURCHASES, CASH, STAFF,
  ],
  fashion: [
    { id: "pos", label: "كاشير وفواتير البيع", desc: "بيع القطع بالباركود، والفواتير والمرتجعات والاستبدال من الكاشير", badge: "كاشير", defaultChecked: true },
    { id: "inventory", label: "القطع والمخزون", desc: "لمين القطعة، خامتها وطريقة العناية بيها، والموديل في الصور، وأرصدة الفروع", badge: "مخزون", defaultChecked: true },
    { id: "website", label: "الموقع وطلباته", desc: "موقع بيعرض القطع ويستقبل الطلبات بمراحلها: جديد، مؤكد، اتشحن، اتسلّم", badge: "أونلاين", defaultChecked: true },
    { id: "purchases", label: "المشتريات والموردين", desc: "توريدات المصانع والموردين وفواتير الشراء", badge: "مشتريات", defaultChecked: true },
    { id: "finance", label: "الخزينة والمالية", desc: "الخزينة والمصروفات وتقفيل اليومية", badge: "مالية", defaultChecked: true },
  ],
};

export function getSectorModules(sector: string): SectorModuleItem[] {
  return SECTOR_MODULES_MAP[sector] || SECTOR_MODULES_MAP.retail;
}

export function getSectorDefaultFeatures(sector: string): string[] {
  const mods = getSectorModules(sector);
  return mods.filter((m) => m.defaultChecked !== false).map((m) => m.id);
}

export const FEATURE_OPTIONS = getSectorModules("retail").map((m) => ({
  value: m.id,
  label: m.label,
  desc: m.desc,
}));

export const SECTOR_BADGES: Record<string, string> = {
  healthcare: "عيادات ومستشفيات",
  dental: "عيادة أسنان",
  restaurant: "مطاعم وضيافة",
  pharmacy: "صيدلية ومستلزمات",
  plumbing: "سباكة ومواد بناء",
  electrical: "كهرباء",
  tiles: "سيراميك وبلاط",
  paint: "دهانات",
  retail: "تجزئة وسوبرماركت",
  fashion: "محل ملابس",
};
