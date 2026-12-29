/** Claims the product doesn't support must not come back (the PR's "Truthfulness fixes"). */
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

describe("marketing claims", () => {
  const roots = [
    join(__dirname, "../../features"),
    join(__dirname, "../../../../../system/core/frontend/src/lib/plans.ts"),
    join(__dirname, "../../../../../system/core/backend/app/catalog/plans.json"),
    join(__dirname, "../../../../../system/core/frontend/src/features/billing"),
    join(__dirname, "../pages.ts"),
    join(__dirname, "../../../public/llms.txt"),
  ];
  const files: string[] = [];
  const collect = (p: string) => {
    if (statSync(p).isDirectory()) readdirSync(p).forEach((f) => collect(join(p, f)));
    else if (/\.(ts|tsx|txt)$|plans\.json$/.test(p) && !p.includes("__tests__") && !p.includes("/developers/")) files.push(p);
  };
  roots.forEach(collect);
  const banned = [/ZATCA/, /متوافق[ةه]? مع (منظومة )?ETA/, /ETA[- ]?(tax-)?compliant/i, /e-Invoice compliance/i,
    /99\.9/, /1,500\+|\+1,500/, /Neon/, /24\/7/, /مدار الساعة/, /sub-?(10ms|2s|second)/i,
    /HIPAA|SOC ?2|ISO ?27001/i, /\bSLA\b/, /systems operational/i, /most popular|الأكثر (طلب|اختيار)/i, /Argon2/i, /secured by Paymob|آمنة عبر Paymob/i,
    /أقل من (ثاني|دقيق)|ثانيتين/, /bank reconciliation|تسوية بنكية/i, /compound units|الوحدات المركبة/i,
    // Only the till sells offline on the cloud, and its receipt prints after the sale is sent.
    /offline-ready|works (fully |completely )?offline in the cloud|كل ميزان يعمل بدون إنترنت على السحابة|لا تضيع/i,
    // A person taps and sends each WhatsApp message, from the shop's own phone.
    /automatic(ally)?[^."\n]{0,40}whatsapp|whatsapp[^."\n]{0,40}automatic|واتساب[^."\n]{0,30}(تلقائي|آلي)|(تلقائي|آلي)[^."\n]{0,30}واتساب/i,
    // A legal form, a registration or a VAT statement is the owner's to give (features/legal/business.ts).
    /شركة ميزان|عن الشركة|شركتنا|our company|Mizan (Inc|LLC|Ltd|Company)\b|sole trader|تاجر فرد|سجل تجاري|بطاقة ضريبية|commercial regist/i,
    /شامل[ةه]? (ضريبة|الضريبة|ض)|غير شامل|\+ ?14%|(incl|excl)(uding|\.)? VAT|VAT (included|excluded|inclusive|exclusive)/i,
    // Activities that were prototypes are gone (ADR-023): nothing is "coming soon".
    /coming soon|["'`(]قريب[ًا]ا["'`)]/i,
    // Nothing here has a screen in a shop's workspace: a log of who did what, a role made from scratch, a
    // branch's address, or a download of anything but the sales.
    /العمليات المهمة مسجلة|سجل التدقيق|actions are recorded|audit (log|trail)/i, /أدوار مخصصة|دور جديد|custom roles?/i, /العنوان الفعلي/,
    /(تنزّل|تنزيل|تصدير) (ال)?(أصناف|عملاء|مخزون|موردين)|(download|export) (your )?(products|customers|stock|suppliers)/i,
    // Words that fit any product.
    /seamless|effortless|empower|enterprise-grade|cutting-edge|world-class|supercharge/i,
    /منظومة متكاملة|حلول متكاملة|نظام بيئي|بدقة متناهية|تحكمًا? مطلق|تجربة استثنائية|أكثر من مجرد|الجيل الجديد/,
    /main screens in English|الشاشات الأساسية بالإنجليزية/i,
    // Enterprise is "contact us": nothing in the product backs these.
    /\bVPS\b|dedicated (server|support)|خادم مخصص|استضافة (ال)?مخصصة/i, /custom domain|نطاق (مخصص|خاص)/i, /account manager|مدير حساب/i,
    // The guides describe what exists: no discount ceiling, order matching, two-step transfers or export of every table.
    /3-?way matching/i, /بحد أقصى للنسبة/, /بمرحلة الشحن/, /كافة (الجداول|جداول)/, /\/store\/:slug/];
  it("doesn't claim ETA/ZATCA compliance, uptime, customer counts or other unsupported features", () => {
    const found = files.flatMap((f) => {
      const text = readFileSync(f, "utf8");
      return banned.flatMap((b) => { const m = text.match(b); return m ? [`${f.split("/").slice(-2).join("/")}: "${m[0]}"`] : []; });
    });
    expect(found).toEqual([]);
  });

  // An activity that isn't offered at sign-up isn't on the site at all, except to say Mizan doesn't suit it yet.
  it.each([
    [["healthcare", "dental"], /عيادات|عيادة|العيادة|المراكز الطبية|مجمع طبي|أسنان|مستشف|\bhospitals?\b|\bclinics?\b|\bdent(al|ists?)\b|medical (cent(re|er)|polyclinic)/i],
    [["restaurant"], /مطعم|مطاعم|كافيه|المطبخ|الطاولات|خصم المكونات|وصفات|\bKDS\b|\brestaurants?\b|\bcaf[eé]s?\b|\bkitchen|\brecipes?\b/i],
  ])("doesn't advertise %s while sign-up doesn't offer it", (ids, words) => {
    const activity = (id: string) => join(__dirname, `../../../../../system/core/backend/app/activities/${id}/activity.json`);
    if (ids.some((id) => JSON.parse(readFileSync(activity(id), "utf8")).offered !== false)) return;
    for (const f of files) {
      const text = readFileSync(f, "utf8")
        .replace(/SECTOR_(BADGES|PRIMARY_ROUTES)[^}]*}/g, "") // the ERP's, for workspaces already on it
        .split("\n").filter((l) => !/لا يناسبك الآن|isn't for you today/.test(l)).join("\n");
      expect(text.match(words)?.[0], f).toBeUndefined();
    }
  });
});
