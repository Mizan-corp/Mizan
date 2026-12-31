import { lazy } from "react";
import { LayoutGrid } from "lucide-react";
import type { ModuleDefinition } from "@app/framework/types";

// Restaurant & Dining Hall: what this module provides to the app (docs/MODULE_STANDARD.md). Routes are
// registered in App.tsx; menus come from the manifest's "screens" and widgets render by id
// on the role's dashboard (ADR-006 phase 5).
const definition: ModuleDefinition = {
  id: "restaurant",
  activity: "restaurant",
  kind: "business",
  status: "active",
  screens: {},
  widgets: {},
  start: {
    "restaurant.restaurant_tables": {
      label: "الصالة والطلبات", label_en: "Tables and orders", icon: LayoutGrid, to: "/restaurant/tables", perm: "restaurant:serve", sells: true,
      without: { feature: "restaurant.tables", label: "طلب تيك أواي", label_en: "New takeaway order", to: "/restaurant/orders/new" },
    },
  },
  firstSteps: {
    menu: { title: "اكتب المنيو", title_en: "Write your menu", action: "اكتب المنيو", action_en: "Write the menu", to: "/restaurant/setup/menu",
      hint: "كل صنف باسمه وسعره وقسمه.", hint_en: "Each dish with its name, price and section." },
    tables: { title: "رص الترابيزات", title_en: "Lay out your tables", action: "ضيف الترابيزات", action_en: "Add the tables", to: "/restaurant/setup/tables",
      hint: "قول عندك كام ترابيزة، وهتترقم لوحدها.", hint_en: "Say how many you have, and they are numbered for you." },
    kitchen: { title: "وصّل الطلبات للمطبخ", title_en: "Get orders to the kitchen", action: "اختار", action_en: "Choose", to: "/restaurant/setup/stations",
      hint: "على شاشة قدام اللي بيجهز، أو ورقة من طابعة هناك.", hint_en: "On a screen in front of the cook, or on paper from a printer there." },
    paper: { title: "اطبع أول ورقة في المطبخ", title_en: "Print the kitchen's first paper", action: "افتح صفحة الطباعة", action_en: "Open the printing page", to: "/print",
      hint: "افتح الصفحة على الجهاز الموصول بطابعة المطبخ، وجرّب ورقة.", hint_en: "Open the page on the device connected to the kitchen's printer, and try a paper." },
    order: { title: "خد أول طلب", title_en: "Take your first order", action: "افتح الصالة", action_en: "Open the hall", to: "/restaurant/tables",
      hint: "دوس على ترابيزة، واختار اللي طلبوه، وابعته.", hint_en: "Tap a table, pick what they ordered and send it." },
    takeaway: { title: "خد أول طلب", title_en: "Take your first order", action: "طلب تيك أواي", action_en: "New takeaway order", to: "/restaurant/orders/new",
      hint: "اختار الأصناف، وابعته للمطبخ أو خد حسابه على طول.", hint_en: "Pick the dishes, then send it to the kitchen or take the money at once." },
  },
  routes: [
    { path: "restaurant/setup/:part?", perm: "restaurant:setup", module: "restaurant", component: lazy(() => import("./screens/SetupPage")) },
    { path: "restaurant/tables", perm: "restaurant:serve", module: "restaurant", component: lazy(() => import("./screens/HallPage")) },
    { path: "restaurant/orders/:kind/:id?", perm: "restaurant:serve", module: "restaurant", component: lazy(() => import("./screens/OrderPage")) },
    { path: "restaurant/kitchen/:station?", perm: "restaurant:kitchen", module: "restaurant", component: lazy(() => import("./screens/KitchenPage")) },
    { path: "restaurant/recipes", perm: "restaurant:recipes|restaurant:waste", module: "restaurant", component: lazy(() => import("./RecipesAndWastePage")) },
  ],
};

export default definition;
