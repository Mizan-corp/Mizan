import { useEffect, useState } from "react";
import { motion, useReducedMotion } from "motion/react";
import { Boxes, Calculator, Globe, Layers, ShoppingCart, Truck, Users, Wrench } from "lucide-react";
import { useTranslation } from "@/i18n";
import { EASINGS } from "@/lib/motion";

interface ModuleNode {
  id: string;
  nameAr: string;
  nameEn: string;
  icon: typeof Layers;
  descriptionAr: string;
  descriptionEn: string;
  /** What the section takes from the shared data, and what it adds to it. */
  readsAr: string;
  readsEn: string;
  writesAr: string;
  writesEn: string;
  x: number; // percentage in SVG coordinate space
  y: number;
}

const MODULE_NODES: ModuleNode[] = [
  {
    id: "website",
    nameAr: "الموقع",
    nameEn: "Website",
    icon: Globe,
    descriptionAr: "يعرض الأصناف التي فتحت زرها، بسعرها وصورها من قائمة الأصناف نفسها.",
    descriptionEn: "Shows the products you've switched on, with the price and photos from the same product list.",
    readsAr: "الأصناف وأسعارها ورصيدها",
    readsEn: "Products, prices and stock",
    writesAr: "الطلبات",
    writesEn: "Orders",
    x: 50,
    y: 12,
  },
  {
    id: "till",
    nameAr: "الكاشير",
    nameEn: "Till",
    icon: ShoppingCart,
    descriptionAr: "يبيع بالباركود أو بصورة الصنف، ويخصم من مخزن الفرع مع الفاتورة.",
    descriptionEn: "Sells by barcode or photo, and takes from the branch's stock with the invoice.",
    readsAr: "الأصناف والعملاء",
    readsEn: "Products and customers",
    writesAr: "الفواتير وحركة المخزن والدرج",
    writesEn: "Invoices, stock movements and the drawer",
    x: 20,
    y: 24,
  },
  {
    id: "repairs",
    nameAr: "الصيانة",
    nameEn: "Repairs",
    icon: Wrench,
    descriptionAr: "تذكرة لكل جهاز، بكود يتابع به العميل من موقعك. تضيفها من صفحة «شكل الشغل».",
    descriptionEn: "A ticket for each device, with a code customers use to follow it on your site. You add it from the “How you work” page.",
    readsAr: "بيانات العميل والجهاز",
    readsEn: "The customer and the device",
    writesAr: "مراحل التصليح وسعره",
    writesEn: "The repair's stages and price",
    x: 80,
    y: 24,
  },
  {
    id: "purchases",
    nameAr: "المشتريات",
    nameEn: "Purchases",
    icon: Truck,
    descriptionAr: "أمر الشراء يزيد الرصيد عند الاستلام، ويحسب تكلفة الصنف من جديد.",
    descriptionEn: "Receiving a purchase order adds to the stock and works out the product's cost again.",
    readsAr: "النواقص وأسعار الموردين",
    readsEn: "Low stock and suppliers' prices",
    writesAr: "الرصيد والتكلفة وحساب المورد",
    writesEn: "Stock, cost and the supplier's account",
    x: 18,
    y: 76,
  },
  {
    id: "customers",
    nameAr: "العملاء",
    nameEn: "Customers",
    icon: Users,
    descriptionAr: "حساب لكل عميل بما عليه ومنذ متى، وحد يوقف البيع الآجل.",
    descriptionEn: "An account for each customer: what they owe, since when, and a limit that stops credit sales.",
    readsAr: "الفواتير الآجلة والدفعات",
    readsEn: "Credit invoices and payments",
    writesAr: "الرصيد وعمر الدين",
    writesEn: "The balance and the age of the debt",
    x: 82,
    y: 76,
  },
  {
    id: "accounts",
    nameAr: "الحسابات",
    nameEn: "Accounts",
    icon: Calculator,
    descriptionAr: "الخزنة والمحافظ والمصروفات من أول يوم. والقيود والميزانية عندما تشغّل المحاسبة الكاملة.",
    descriptionEn: "The safe, wallets and expenses from day one. Journal entries and the balance sheet once you switch on full accounting.",
    readsAr: "المبيعات والمشتريات والمصروفات",
    readsEn: "Sales, purchases and expenses",
    writesAr: "أرصدة الخزنة والبنك",
    writesEn: "The safe's and the bank's balances",
    x: 50,
    y: 88,
  },
];

export function MizanModularArchitectureShowcase() {
  const { locale } = useTranslation();
  const isAr = locale === "ar";
  const shouldReduceMotion = useReducedMotion();
  // The server can't know the visitor's motion setting: the pulse starts after hydration.
  const [pulse, setPulse] = useState(false);
  useEffect(() => setPulse(!shouldReduceMotion), [shouldReduceMotion]);
  const [activeNode, setActiveNode] = useState<ModuleNode>(MODULE_NODES[0]);

  // Center coordinate in 100x100 space
  const centerX = 50;
  const centerY = 50;

  return (
    <div className="relative rounded-3xl border border-[#E7D6C1] bg-[#FAF6F0] p-6 sm:p-10 overflow-hidden shadow-xl">
      {/* Background radial gradient accent */}
      <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_center,_var(--tw-gradient-stops))] from-[#FAF0E4]/60 via-transparent to-transparent pointer-events-none" />

      {/* Header Info */}
      <div className="relative z-10 max-w-2xl mx-auto text-center space-y-3 mb-8">
        <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full border border-[#DECFC0] bg-[#FAF0E4] text-xs font-semibold text-[#651E2C]">
          <Layers className="size-3.5" />
          <span>
            {isAr
              ? "الأقسام"
              : "The sections"}
          </span>
        </div>
        <h2 className="text-2xl sm:text-3xl font-bold text-[#262321] font-display">
          {isAr
            ? "كل قسم يقرأ من نفس الأصناف والمخزون"
            : "Every section reads the same products and stock"}
        </h2>
        <p className="text-sm text-[#77716E] leading-relaxed">
          {isAr
            ? "اضغط على أي قسم لتعرف ماذا يأخذ وماذا يسجّل."
            : "Click a section to see what it takes and what it records."}
        </p>
      </div>

      {/* Interactive Architecture Canvas */}
      <div className="relative z-10 grid grid-cols-1 lg:grid-cols-12 gap-8 items-center">
        {/* Canvas Diagram (7 Columns) */}
        <div className="lg:col-span-7 relative aspect-[4/3] w-full max-w-lg mx-auto bg-[#FFFFFF] rounded-2xl border border-[#E7D6C1] shadow-inner p-4 overflow-hidden">
          {/* SVG Animated Connector Paths */}
          <svg
            className="absolute inset-0 w-full h-full pointer-events-none"
            viewBox="0 0 100 100"
            preserveAspectRatio="none"
          >
            {MODULE_NODES.map((node) => {
              const isSelected = activeNode.id === node.id;
              return (
                <g key={`path-${node.id}`}>
                  {/* Base track */}
                  <line
                    x1={centerX}
                    y1={centerY}
                    x2={node.x}
                    y2={node.y}
                    stroke={isSelected ? "#651E2C" : "#E7D6C1"}
                    strokeWidth={isSelected ? 1.5 : 0.8}
                    strokeDasharray={isSelected ? "none" : "2,2"}
                    className="transition-colors duration-300"
                  />

                  {/* Animated data pulse along path when selected */}
                  {isSelected && pulse && (
                    <motion.circle
                      r="1.2"
                      fill="#B86B76"
                      animate={{
                        cx: [centerX, node.x, centerX],
                        cy: [centerY, node.y, centerY],
                      }}
                      transition={{
                        duration: 2.2,
                        repeat: Infinity,
                        ease: "easeInOut",
                      }}
                    />
                  )}
                </g>
              );
            })}
          </svg>

          {/* Center Hub: Mizan Core */}
          <motion.div
            className="absolute z-20 flex flex-col items-center justify-center p-3 rounded-2xl bg-[#35151D] text-[#FAF6F0] shadow-2xl border border-white/20"
            style={{
              left: `${centerX}%`,
              top: `${centerY}%`,
              transform: "translate(-50%, -50%)",
              width: "110px",
              height: "110px",
            }}
            animate={
              shouldReduceMotion
                ? undefined
                : {
                    boxShadow: [
                      "0 0 0 0 rgba(101,30,44,0.4)",
                      "0 0 0 12px rgba(101,30,44,0)",
                    ],
                  }
            }
            transition={{
              duration: 2.4,
              repeat: Infinity,
              ease: "easeOut",
            }}
          >
            <div className="w-8 h-8 rounded-xl bg-[#651E2C] flex items-center justify-center mb-1">
              <Boxes className="size-4 text-[#FAF6F0]" />
            </div>
            <span className="text-[11px] font-bold text-center leading-tight">
              {isAr ? "الأصناف والمخزون" : "Products and stock"}
            </span>
          </motion.div>

          {/* Peripheral Satellite Module Nodes */}
          {MODULE_NODES.map((node) => {
            const isSelected = activeNode.id === node.id;
            const Icon = node.icon;

            return (
              <motion.button
                key={node.id}
                onClick={() => setActiveNode(node)}
                aria-label={isAr ? node.nameAr : node.nameEn}
                aria-pressed={isSelected}
                whileHover={shouldReduceMotion ? undefined : { scale: 1.08 }}
                whileTap={shouldReduceMotion ? undefined : { scale: 0.95 }}
                className={`absolute z-20 flex items-center gap-2 p-2 rounded-xl transition-all text-start ${
                  isSelected
                    ? "bg-[#651E2C] text-[#FAF6F0] shadow-lg ring-2 ring-[#B86B76]/50"
                    : "bg-[#FFFFFF] text-[#262321] border border-[#E7D6C1] shadow-xs hover:border-[#651E2C]/50 hover:bg-[#FAF6F0]"
                }`}
                style={{
                  left: `${node.x}%`,
                  top: `${node.y}%`,
                  transform: "translate(-50%, -50%)",
                }}
              >
                <div
                  className={`w-7 h-7 rounded-lg flex items-center justify-center shrink-0 ${
                    isSelected
                      ? "bg-white/20 text-[#FAF6F0]"
                      : "bg-[#FAF0E4] text-[#651E2C]"
                  }`}
                >
                  <Icon className="size-3.5" />
                </div>
                <div className="hidden sm:block pe-1">
                  <div className="text-[11px] font-bold leading-tight">
                    {isAr ? node.nameAr : node.nameEn}
                  </div>
                </div>
              </motion.button>
            );
          })}
        </div>

        {/* Selected Module Detail Panel (5 Columns) */}
        <div className="lg:col-span-5 space-y-5">
          <motion.div
            key={activeNode.id}
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.35, ease: EASINGS.editorial }}
            className="rounded-2xl border border-[#E7D6C1] bg-[#FFFFFF] p-6 shadow-md space-y-4"
          >
            <h3 className="text-xl font-bold text-[#262321]">
              {isAr ? activeNode.nameAr : activeNode.nameEn}
            </h3>

            <p className="text-sm text-[#77716E] leading-relaxed">
              {isAr ? activeNode.descriptionAr : activeNode.descriptionEn}
            </p>

            <div className="pt-2 border-t border-[#E6DCD2]/70 space-y-2 text-xs">
              <div className="flex justify-between gap-4 text-[#77716E]">
                <span className="shrink-0">{isAr ? "يأخذ:" : "Takes:"}</span>
                <span className="font-semibold text-[#262321] text-end">{isAr ? activeNode.readsAr : activeNode.readsEn}</span>
              </div>
              <div className="flex justify-between gap-4 text-[#77716E]">
                <span className="shrink-0">{isAr ? "يسجّل:" : "Records:"}</span>
                <span className="font-semibold text-[#262321] text-end">{isAr ? activeNode.writesAr : activeNode.writesEn}</span>
              </div>
            </div>
          </motion.div>
        </div>
      </div>
    </div>
  );
}
