// Inspector labels for the page-block settings.
//
// The inspector used to print the raw setting key ("shadow") and the raw token ("m"), which
// says nothing to a user working in Arabic. One map holds the label for every key, in both
// panel languages, and one holds the tokens that read better as words. A key or token that is
// not in a map falls back to itself, so a new setting is never blank and never breaks the panel:
// adding a setting means adding one entry here, and the label test fails until you do.
//
// Mirrors the settings schema in nativeTree.ts (the keys are the schema's field names).
export type LabelLang = 'ar' | 'en';

const SETTING_LABELS: Record<string, { ar: string; en: string }> = {
  visible: { ar: 'ظاهر', en: 'Visible' },
  padding: { ar: 'الحشو الداخلي', en: 'Padding' },
  gap: { ar: 'المسافة بين العناصر', en: 'Gap' },
  background: { ar: 'الخلفية', en: 'Background' },
  background_dim: { ar: 'تعتيم صورة الخلفية', en: 'Background dim' },
  background_fit: { ar: 'شكل صورة الخلفية', en: 'Background fit' },
  background_image: { ar: 'صورة الخلفية', en: 'Background image' },
  max_width: { ar: 'أقصى عرض', en: 'Max width' },
  border: { ar: 'الحد', en: 'Border' },
  rounded: { ar: 'حواف مستديرة', en: 'Rounded corners' },
  shadow: { ar: 'الظل', en: 'Shadow' },
  gradient: { ar: 'التدرج اللوني', en: 'Gradient' },
  hover: { ar: 'الحركة عند المرور', en: 'Hover effect' },
  columns: { ar: 'عدد الأعمدة', en: 'Columns' },
  stack: { ar: 'تحت بعض على الموبايل', en: 'Stack on mobile' },
  reverse: { ar: 'عكس الترتيب', en: 'Reverse order' },
  bleed: { ar: 'يمتد لعرض الشاشة', en: 'Full-bleed' },
  width: { ar: 'العرض', en: 'Width' },
  min_height: { ar: 'أقل ارتفاع', en: 'Min height' },
  content_width: { ar: 'عرض المحتوى', en: 'Content width' },
  align: { ar: 'المحاذاة', en: 'Alignment' },
  level: { ar: 'مستوى العنوان', en: 'Heading level' },
  size: { ar: 'الحجم', en: 'Size' },
  wrap: { ar: 'التفاف النص', en: 'Text wrap' },
  tone: { ar: 'اللون', en: 'Colour tone' },
  icon: { ar: 'الأيقونة', en: 'Icon' },
  variant: { ar: 'شكل النص', en: 'Text variant' },
  style: { ar: 'الستايل', en: 'Style' },
  art: { ar: 'الرسمة', en: 'Artwork' },
  field_name: { ar: 'حقل الاسم', en: 'Name field' },
  field_phone: { ar: 'حقل الموبايل', en: 'Phone field' },
  field_email: { ar: 'حقل الإيميل', en: 'Email field' },
  layout: { ar: 'ترتيب الحقول', en: 'Field layout' },
  animation: { ar: 'حركة الدخول', en: 'Entrance animation' },
  animation_speed: { ar: 'سرعة الحركة', en: 'Animation speed' },
  animation_delay: { ar: 'تأخير الحركة', en: 'Animation delay' },
};

// The size scale and the on/off tokens: "s", "m", "l", "true" and "false" are the values the
// dropdowns carry, and these are the words a person reads in their place.
const TOKEN_LABELS: Record<string, { ar: string; en: string }> = {
  s: { ar: 'خفيف', en: 'Light' },
  m: { ar: 'متوسط', en: 'Medium' },
  l: { ar: 'قوي', en: 'Strong' },
  true: { ar: 'نعم', en: 'Yes' },
  false: { ar: 'لا', en: 'No' },
};

export function settingLabel(field: string, lang: LabelLang): string {
  return SETTING_LABELS[field]?.[lang] ?? field;
}

export function tokenLabel(token: string, lang: LabelLang): string {
  return TOKEN_LABELS[token]?.[lang] ?? token;
}

export const settingLabelKeys = (): string[] => Object.keys(SETTING_LABELS);
export const tokenLabelKeys = (): string[] => Object.keys(TOKEN_LABELS);
