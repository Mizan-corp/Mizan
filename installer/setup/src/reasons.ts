import type { Progress } from "./api";

/** What Setup says for each `why` an error comes with (engine.py, update.py, postgres.py, install.rs). Only what the title
 *  above it hasn't said: that the installed version is still there. The English is in «التفاصيل». */
const REASONS: Record<string, string> = {
  administrator: "ميزان على هذا الجهاز ثبّته مسؤول الجهاز. شغّل برنامج التثبيت بصلاحية المسؤول (sudo).",
  backup: "تعذّر أخذ نسخة احتياطية من البيانات قبل التحديث.",
  database: "تعذّر تجهيز قاعدة البيانات.",
  disk: "المساحة الفارغة على هذا الجهاز لا تكفي. أفرغ مساحة، ثم حاول مرة أخرى.",
  files: "ملفات التثبيت ناقصة. نزّل برنامج التثبيت من جديد.",
  in_use: "برنامج آخر ما زال يستخدم ملفات ميزان. أغلق نوافذ ميزان على هذا الجهاز أو أعد تشغيله، ثم حاول مرة أخرى.",
  licence: "هذا الترخيص غير صالح. نزّله من جديد من لوحة المالك.",
  newer: "على هذا الجهاز إصدار أحدث من الذي يحمله برنامج التثبيت هذا.",
  no_answer: "الإصدار الجديد لم يستجب.",
  not_restored: "الإصدار السابق على هذا الجهاز، لكن البيانات بقيت كما تركها التحديث. بياناتك من قبل التحديث محفوظة في نسخة على هذا الجهاز. انسخ التفاصيل وأرسلها إلى الدعم.",
  no_start: "لم يبدأ ميزان العمل بعد تركيبه.",
  other_kind: "هذا الترخيص لنوع تثبيت آخر غير الموجود على هذا الجهاز (جهاز واحد أو شبكة محلية).",
  other_shop: "هذا الترخيص لمنشأة أخرى غير التي على هذا الجهاز.",
  permission: "يلزم إذن المسؤول. حاول مرة أخرى، ووافق حين يسألك ويندوز.",
  service: "تعذّر ضبط ميزان ليعمل مع تشغيل الجهاز.",
};

export const UNKNOWN = "حدثت مشكلة لم نتوقعها. انسخ التفاصيل وأرسلها إلى الدعم.";
const STOPPED = "ميزان متوقف الآن: أعد تشغيل الجهاز ليعمل.";

export function reason(p: Progress): string {
  const why = (p.why && REASONS[p.why]) || UNKNOWN;
  return p.stopped ? `${why} ${STOPPED}` : why;
}
