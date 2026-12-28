// Record forms' own words in English (E1-06b): Arabic first (the key), English beside it
// (lib/erpStrings). Field and section names come from the server in both languages.
import { addErpStrings } from "@app/lib/erpStrings";

addErpStrings({
  "تفاصيل أكتر": "Other details",
  "•••• محفوظ ومخفي، اكتب لتغييره": "•••• Saved and hidden; type to change it",
  "— اختر —": "— Choose —",
  // BilingualField
  "عربي": "Arabic",
  "إنجليزي (اختياري)": "English (optional)",
  "{name} بالعربي": "{name} in Arabic",
  "{name} بالإنجليزي": "{name} in English",
  "عريض": "Bold",
  "مائل": "Italic",
  "قائمة نقاط": "Bulleted list",
  "قائمة مرقمة": "Numbered list",
  "{name}: تنسيق": "{name}: formatting",
});
