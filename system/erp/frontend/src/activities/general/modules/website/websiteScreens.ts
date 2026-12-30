// The Website module's screens (PLAN E1-15): each has its own address and its own permission (ERP-GAPS
// G6). The routes (index.ts), the sub-menu (WebsiteLayout) and /website's redirect read this one list.
export interface WebsiteScreen {
  id: "site" | "orders" | "messages" | "customers" | "delivery";
  /** Under the workspace: "/website/orders". Delivery is one of the settings' pages. */
  path: string;
  perm: string;
  label: string;
  label_en: string;
}

export const WEBSITE_SCREENS: WebsiteScreen[] = [
  { id: "site", path: "/website", perm: "site.design", label: "الموقع", label_en: "Site" },
  { id: "orders", path: "/website/orders", perm: "site.orders", label: "الطلبات", label_en: "Orders" },
  { id: "messages", path: "/website/messages", perm: "site.messages", label: "الرسائل", label_en: "Messages" },
  { id: "customers", path: "/website/customers", perm: "site.customers", label: "العملاء", label_en: "Customers" },
  { id: "delivery", path: "/settings/delivery", perm: "site.settings", label: "التوصيل", label_en: "Delivery" },
];

/** Any of the module's areas opens /website, which shows the site or goes on to the role's first screen. */
export const WEBSITE_PERM = "site.design|site.orders|site.customers|site.messages|site.settings";
