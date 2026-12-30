// Inspector labels for the page-block settings.
//
// The inspector used to print the raw setting key ("shadow") and the raw token ("m", "hairline",
// "cover"), which says nothing to a user working in Arabic. One map holds the label for every
// key, in both panel languages, and one holds every token a dropdown can show. A key or token
// that is not in a map falls back to itself, so a new setting is never blank and never breaks
// the panel: adding a setting or a token means adding one entry here, and the label test fails
// until you do.
//
// Mirrors the settings schema in nativeTree.ts (the keys are the schema's field names, the
// tokens are the values its choice lists carry).
export type LabelLang = 'ar' | 'en';

type Labels = { ar: string; en: string };

const SETTING_LABELS: Record<string, Labels> = {
  visible: { ar: 'ظاهر', en: 'Visible' },
  padding: { ar: 'الحشو الداخلي', en: 'Padding' },
  gap: { ar: 'المسافة بين العناصر', en: 'Gap' },
  background: { ar: 'الخلفية', en: 'Background' },
  background_dim: { ar: 'تعتيم صورة الخلفية', en: 'Background dim' },
  background_fit: { ar: 'شكل صورة الخلفية', en: 'Background fit' },
  background_image: { ar: 'صورة الخلفية', en: 'Background image' },
  max_width: { ar: 'أقصى عرض', en: 'Max width' },
  border: { ar: 'الحد', en: 'Border' },
  rounded: { ar: 'الأركان الدائرية', en: 'Rounded corners' },
  shadow: { ar: 'الظل', en: 'Shadow' },
  gradient: { ar: 'التدرّج اللوني', en: 'Gradient' },
  hover: { ar: 'حركة الماوس', en: 'Hover' },
  columns: { ar: 'عدد الأعمدة', en: 'Columns' },
  stack: { ar: 'فوق بعض على الموبايل', en: 'Stack on mobile' },
  reverse: { ar: 'ترتيب معكوس', en: 'Reverse order' },
  bleed: { ar: 'خارج حدود الصفحة', en: 'Bleed' },
  width: { ar: 'العرض', en: 'Width' },
  min_height: { ar: 'أقل ارتفاع', en: 'Min height' },
  content_width: { ar: 'عرض المحتوى', en: 'Content width' },
  align: { ar: 'المحاذاة', en: 'Alignment' },
  level: { ar: 'مستوى العنوان', en: 'Heading level' },
  size: { ar: 'الحجم', en: 'Size' },
  wrap: { ar: 'طريقة كسر السطر', en: 'Line wrapping' },
  surface: { ar: 'لون الشريط', en: 'Surface' },
  crumbs: { ar: 'مسار الصفحة', en: 'Breadcrumbs' },
  search: { ar: 'بحث الموقع', en: 'Site search' },
  tone: { ar: 'اللون', en: 'Tone' },
  icon: { ar: 'الأيقونة', en: 'Icon' },
  variant: { ar: 'شكل النص', en: 'Text style' },
  style: { ar: 'الستايل', en: 'Style' },
  art: { ar: 'الرسمة', en: 'Artwork' },
  frame: { ar: 'إطار الصورة', en: 'Image frame' },
  mode: { ar: 'طريقة عرض الصور', en: 'How pictures show' },
  aspect: { ar: 'شكل الفيديو أو الخريطة', en: 'Video or map shape' },
  height: { ar: 'الارتفاع', en: 'Height' },
  field_name: { ar: 'حقل الاسم', en: 'Name field' },
  field_phone: { ar: 'حقل الموبايل', en: 'Phone field' },
  field_email: { ar: 'حقل الإيميل', en: 'Email field' },
  layout: { ar: 'ترتيب الحقول', en: 'Field layout' },
  animation: { ar: 'حركة الدخول', en: 'Entrance animation' },
  animation_speed: { ar: 'سرعة الحركة', en: 'Animation speed' },
  animation_delay: { ar: 'تأخير الحركة', en: 'Animation delay' },
  // The shop's blocks (ADR-020 Phase 2).
  per_page: { ar: 'عدد المنتجات في الصفحة', en: 'Products per page' },
  filters: { ar: 'الفلاتر', en: 'Filters' },
  sort: { ar: 'الترتيب الأول', en: 'Default sort' },
  scope: { ar: 'المنتجات', en: 'Products' },
  related: { ar: 'منتجات مشابهة', en: 'Similar products' },
  whatsapp: { ar: 'اطلب على واتساب', en: 'Order on WhatsApp' },
  source: { ar: 'المنتجات اللي تظهر', en: 'Which products' },
  limit: { ar: 'العدد', en: 'How many' },
  f1_icon: { ar: 'أيقونة الكارت 1', en: 'Card 1 icon' },
  f2_icon: { ar: 'أيقونة الكارت 2', en: 'Card 2 icon' },
  f3_icon: { ar: 'أيقونة الكارت 3', en: 'Card 3 icon' },
  f4_icon: { ar: 'أيقونة الكارت 4', en: 'Card 4 icon' },
};

// Every token a choice list can carry. "s", "m", "l" and true / false are the values the
// dropdowns store; these are the words a person reads in their place. One token can mean
// something different in one setting (a border's "strong" is a thick line, not the size
// scale's قوي), which FIELD_TOKEN_LABELS handles.
const TOKEN_LABELS: Record<string, Labels> = {
  // The size scale, everywhere a size is chosen.
  s: { ar: 'خفيف', en: 'Light' },
  m: { ar: 'متوسط', en: 'Medium' },
  l: { ar: 'قوي', en: 'Strong' },
  true: { ar: 'نعم', en: 'Yes' },
  false: { ar: 'لا', en: 'No' },
  // Spacing: none, extra small, small, medium, large, extra large.
  none: { ar: 'بدون', en: 'None' },
  xs: { ar: 'أصغر', en: 'Smallest' },
  xl: { ar: 'أكبر', en: 'Largest' },
  // Alignment and layout.
  start: { ar: 'البداية', en: 'Start' },
  center: { ar: 'النص', en: 'Center' },
  end: { ar: 'النهاية', en: 'End' },
  stack: { ar: 'فوق بعض', en: 'Stacked' },
  inline: { ar: 'في سطر واحد', en: 'In one line' },
  // Width.
  auto: { ar: 'تلقائي', en: 'Auto' },
  full: { ar: 'كامل العرض', en: 'Full width' },
  half: { ar: 'نص', en: 'Half' },
  third: { ar: 'تلث', en: 'A third' },
  two_thirds: { ar: 'تلثين', en: 'Two thirds' },
  three_fifths: { ar: 'تلات أخماس', en: 'Three fifths' },
  fit: { ar: 'على قد المحتوى', en: 'Fit the content' },
  narrow: { ar: 'ضيق', en: 'Narrow' },
  normal: { ar: 'عادي', en: 'Normal' },
  wide: { ar: 'واسع', en: 'Wide' },
  // Surfaces and colour.
  background: { ar: 'خلفية الصفحة', en: 'Page background' },
  card: { ar: 'لون الكارت', en: 'Card' },
  primary: { ar: 'الأساسي', en: 'Primary' },
  secondary: { ar: 'ثانوي', en: 'Secondary' },
  dark: { ar: 'غامق', en: 'Dark' },
  dark_raised: { ar: 'غامق مرتفع', en: 'Dark raised' },
  muted: { ar: 'هادي', en: 'Muted' },
  on_dark: { ar: 'على الغامق', en: 'On dark' },
  brand: { ar: 'بلون الماركة', en: 'Brand colour' },
  soft: { ar: 'ناعم', en: 'Soft' },
  ghost: { ar: 'شفاف', en: 'Ghost' },
  // Borders, corners, backgrounds.
  hairline: { ar: 'رفيع', en: 'Hairline' },
  strong: { ar: 'قوي', en: 'Strong' },
  cover: { ar: 'تغطية', en: 'Cover' },
  square: { ar: 'مربع', en: 'Square' },
  end_band: { ar: 'شريط جانبي', en: 'Side band' },
  // Galleries, videos, maps and dividers.
  grid: { ar: 'شبكة', en: 'Grid' },
  slider: { ar: 'شريط بيتحرّك', en: 'Slider' },
  '16:9': { ar: 'عريض (16:9)', en: 'Wide (16:9)' },
  '4:3': { ar: 'أقل عرض (4:3)', en: 'Less wide (4:3)' },
  '1:1': { ar: 'مربع (1:1)', en: 'Square (1:1)' },
  solid: { ar: 'خط متصل', en: 'Solid line' },
  dashed: { ar: 'خط متقطع', en: 'Dashed line' },
  dotted: { ar: 'خط منقط', en: 'Dotted line' },
  // Hover.
  lift: { ar: 'يرتفع', en: 'Lift' },
  glow: { ar: 'لمعة', en: 'Glow' },
  // Text.
  body: { ar: 'نص عادي', en: 'Body text' },
  eyebrow: { ar: 'عنوان صغير', en: 'Eyebrow' },
  note: { ar: 'ملاحظة', en: 'Note' },
  check_list: { ar: 'قائمة بعلامات صح', en: 'Check list' },
  bullet_list: { ar: 'قائمة نقط', en: 'Bullet list' },
  number_list: { ar: 'قائمة أرقام', en: 'Numbered list' },
  balance: { ar: 'متوازن', en: 'Balanced' },
  // Artwork.
  sculpture: { ar: 'تمثال', en: 'Sculpture' },
  sculpture_alt: { ar: 'تمثال بديل', en: 'Alternate sculpture' },
  // Motion.
  fade: { ar: 'ظهور تدريجي', en: 'Fade in' },
  rise: { ar: 'صعود هادي', en: 'Rise' },
  slide: { ar: 'انزلاق', en: 'Slide' },
  zoom: { ar: 'تقريب ناعم', en: 'Zoom' },
  quick: { ar: 'سريع', en: 'Quick' },
  slow: { ar: 'بطيء', en: 'Slow' },
  short: { ar: 'قصير', en: 'Short' },
  long: { ar: 'طويل', en: 'Long' },
  // The bounded icon set (nativeIcons.tsx): the same names, said in words.
  Wrench: { ar: 'مفتاح ربط', en: 'Wrench' },
  Laptop: { ar: 'لابتوب', en: 'Laptop' },
  Smartphone: { ar: 'موبايل', en: 'Smartphone' },
  ShieldCheck: { ar: 'درع وتأكيد', en: 'Shield check' },
  Truck: { ar: 'شاحنة', en: 'Truck' },
  Check: { ar: 'علامة صح', en: 'Check' },
  Star: { ar: 'نجمة', en: 'Star' },
  Headphones: { ar: 'هيدفون', en: 'Headphones' },
  Cpu: { ar: 'معالج', en: 'Processor' },
  BatteryCharging: { ar: 'بطارية بتتشحن', en: 'Battery charging' },
  Camera: { ar: 'كاميرا', en: 'Camera' },
  Home: { ar: 'بيت', en: 'Home' },
  Mail: { ar: 'إيميل', en: 'Mail' },
  MapPin: { ar: 'دبوس مكان', en: 'Map pin' },
  ArrowRight: { ar: 'سهم لليمين', en: 'Arrow right' },
  Sparkles: { ar: 'لمعة', en: 'Sparkles' },
  Clock: { ar: 'ساعة', en: 'Clock' },
  CreditCard: { ar: 'كارت دفع', en: 'Credit card' },
  Package: { ar: 'طرد', en: 'Package' },
  Heart: { ar: 'قلب', en: 'Heart' },
  ShoppingBag: { ar: 'شنطة شرا', en: 'Shopping bag' },
  BookOpen: { ar: 'كتاب مفتوح', en: 'Book open' },
  Stethoscope: { ar: 'سماعة طبيب', en: 'Stethoscope' },
  HardDriveDownload: { ar: 'تحميل للقرص', en: 'Hard drive download' },
  MemoryStick: { ar: 'ذاكرة', en: 'Memory stick' },
  MonitorCog: { ar: 'شاشة بإعدادات', en: 'Monitor cog' },
  Network: { ar: 'شبكة', en: 'Network' },
  Globe: { ar: 'عالم', en: 'Globe' },
  Building2: { ar: 'مبنى', en: 'Building' },
  MessageCircle: { ar: 'رسالة', en: 'Message circle' },
  Banknote: { ar: 'فلوس', en: 'Banknote' },
  Search: { ar: 'بحث', en: 'Search' },
  Phone: { ar: 'تليفون', en: 'Phone' },
  Fan: { ar: 'مروحة', en: 'Fan' },
  KeyRound: { ar: 'مفتاح', en: 'Key' },
  Keyboard: { ar: 'كيبورد', en: 'Keyboard' },
  Monitor: { ar: 'شاشة', en: 'Monitor' },
  PlugZap: { ar: 'فيشة شحن', en: 'Charging plug' },
  // The title band's size.
  compact: { ar: 'مضغوط', en: 'Compact' },
};

// A token that means something else in one setting than it does everywhere else.
const FIELD_TOKEN_LABELS: Record<string, Record<string, Labels>> = {
  border: {
    strong: { ar: 'عريض', en: 'Thick' },
    hairline: { ar: 'رفيع', en: 'Thin' },
  },
  content_width: {
    full: { ar: 'كامل', en: 'Full' },
  },
  per_page: {
    '12': { ar: '12 منتج', en: '12 products' },
    '24': { ar: '24 منتج', en: '24 products' },
  },
  sort: {
    new: { ar: 'الأحدث', en: 'Newest' },
    price_asc: { ar: 'السعر: من الأقل', en: 'Price: low to high' },
    price_desc: { ar: 'السعر: من الأعلى', en: 'Price: high to low' },
    name: { ar: 'الاسم', en: 'Name' },
  },
  scope: {
    all: { ar: 'كل المنتجات', en: 'All products' },
    route: { ar: 'قسم عنوان الصفحة', en: 'The category the address names' },
  },
  source: {
    new: { ar: 'الأحدث', en: 'Newest' },
    category: { ar: 'قسم واحد', en: 'One category' },
  },
};

export function settingLabel(field: string, lang: LabelLang): string {
  return SETTING_LABELS[field]?.[lang] ?? field;
}

export function tokenLabel(token: string, lang: LabelLang, field?: string): string {
  const entry = (field ? FIELD_TOKEN_LABELS[field]?.[token] : undefined) ?? TOKEN_LABELS[token];
  return entry?.[lang] ?? token;
}

export const settingLabelKeys = (): string[] => Object.keys(SETTING_LABELS);
export const tokenLabelKeys = (): string[] => Object.keys(TOKEN_LABELS);
export const fieldTokenLabelKeys = (): string[] => Object.keys(FIELD_TOKEN_LABELS);
