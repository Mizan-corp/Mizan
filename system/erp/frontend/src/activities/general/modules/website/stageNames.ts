// A website order's stage as the workspace names it (ERP-GAPS G3, Settings › Stages), in the screen's
// language: the English name on an English screen when the stage has one, otherwise the Arabic.
// Shared by the orders list and the customers' orders.
import type { OrderStage } from "./siteOrders";

/** The fixed names, for an answer that carries no stages (a server before stages). */
export const ORDER_STATUS_LABELS: Record<string, string> = {
  pending: "جديد",
  confirmed: "مؤكد",
  preparing: "بيتحضّر",
  out_for_delivery: "في الطريق",
  completed: "مكتمل",
  cancelled: "ملغي",
};

export function stageLabel(stages: readonly OrderStage[] | undefined, id: string, lang: "ar" | "en"): string {
  const stage = stages?.find((s) => s.id === id);
  if (stage) return (lang === "en" && stage.name_en) || stage.name;
  return ORDER_STATUS_LABELS[id] ?? id;
}
