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
    // The cloud till saves nothing when the network drops, sells whole numbers only and gives no discount.
    /offline-ready|(kept|keeps sales) (when|on)|كاشير يعمل بدون إنترنت|(تُحفظ|تحفظ|حفظ) (الفاتورة|الفواتير)|لا تضيع/i, /sold by the metre|أصناف بالمتر/i,
    /main screens in English|الشاشات الأساسية بالإنجليزية/i,
    // Enterprise is "contact us": nothing in the product backs these.
    /\bVPS\b|dedicated (server|support)|خادم مخصص|استضافة (ال)?مخصصة/i, /custom domain|نطاق (مخصص|خاص)/i, /account manager|مدير حساب/i,
    // The guides describe what exists: no discount ceiling, order matching, two-step transfers or export of every table.
    /3-?way matching/i, /بحد أقصى للنسبة/, /بمرحلة الشحن/, /كافة (الجداول|جداول)/, /\/store\/:slug/];
  it("doesn't claim ETA/ZATCA compliance, uptime, customer counts or other unsupported features", () => {
    for (const f of files) {
      const text = readFileSync(f, "utf8");
      for (const b of banned) expect(b.test(text), `${f}: ${b}`).toBe(false);
    }
  });

  it("doesn't advertise clinics while healthcare isn't offered at sign-up", () => {
    const activity = join(__dirname, "../../../../../system/core/backend/app/activities/healthcare/activity.json");
    if (JSON.parse(readFileSync(activity, "utf8")).offered !== false) return;
    // plans.ts names the activity for the workspaces already on it.
    for (const f of files.filter((f) => !f.endsWith("plans.ts"))) {
      expect(readFileSync(f, "utf8"), f).not.toMatch(/عيادات|العيادة|المراكز الطبية|مجمع طبي|\bclinics?\b|medical (cent(re|er)|polyclinic)/i);
    }
  });
});
