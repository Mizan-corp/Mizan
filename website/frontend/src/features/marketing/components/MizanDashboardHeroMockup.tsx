import { motion, useReducedMotion } from "motion/react";
import { Info } from "lucide-react";
import { useTranslation } from "@/i18n";
import { ProductScreen, SAMPLE_NOTE } from "./ProductScreen";

/** The hero's picture: the till, and the same laptop on the shop's website. */
export function MizanDashboardHeroMockup() {
  const { locale } = useTranslation();
  const isAr = locale === "ar";
  const shouldReduceMotion = useReducedMotion();

  return (
    <div className="relative w-full max-w-4xl mx-auto">
      <div className="relative z-10 rounded-2xl sm:rounded-3xl border border-white/15 bg-[#FAF6F0] overflow-hidden shadow-[0_25px_60px_-15px_rgba(38,14,21,0.5)]">
        <ProductScreen name="till" eager className="block w-full h-auto" />
      </div>

      <motion.div
        animate={shouldReduceMotion ? undefined : { y: [4, -4, 4] }}
        transition={shouldReduceMotion ? undefined : { duration: 5.2, repeat: Infinity, ease: "easeInOut" }}
        className="absolute bottom-0 end-3 sm:-end-4 z-20 w-[27%] max-w-[190px] rounded-xl sm:rounded-3xl overflow-hidden border-2 sm:border-4 border-[#FAF6F0] shadow-2xl"
      >
        <ProductScreen name="product-phone" eager className="block w-full h-auto" />
      </motion.div>

      <p className="mt-4 flex min-h-12 max-w-[64%] items-start gap-1.5 text-[11px] sm:text-xs leading-relaxed text-[#E7D6C1]/90">
        <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        <span>{isAr ? SAMPLE_NOTE.ar : `${SAMPLE_NOTE.en} The till is in Arabic.`}</span>
      </p>
    </div>
  );
}

export default MizanDashboardHeroMockup;
