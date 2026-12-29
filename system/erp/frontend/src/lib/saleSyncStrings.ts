// Sales saved on the device, in English (Arabic is the key; lib/erpStrings).
import { addErpStrings } from "./erpStrings";

addErpStrings({
  "أُرسلت الفواتير المحفوظة على هذا الجهاز ({n})": "Invoices saved on this device were sent ({n})",
  "لم يقبل الخادم بعض الفواتير المحفوظة. افتح نقطة البيع لتعرف السبب.": "The server refused some saved invoices. Open the point of sale to see why.",
  "هذه الشاشة تحتاج إلى اتصال": "This screen needs a connection",
  "لم تُحمَّل هذه الشاشة": "This screen didn’t load",
  "تُفتح بعد عودة الاتصال. نقطة البيع تعمل دون اتصال.": "It opens when the connection is back. The point of sale works without one.",
  "نقطة البيع": "Point of sale",
  "إعادة المحاولة": "Try again",
  "لم تُفتح الوردية التي بدأتها دون اتصال: {why}": "The shift you opened offline wasn’t opened: {why}",
  "لم تُفتح الوردية التي بدأها زميلك دون اتصال: {why}": "The shift your colleague opened offline wasn’t opened: {why}",
});
