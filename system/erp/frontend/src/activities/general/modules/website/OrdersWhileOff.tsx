// /website/orders while the website is off: visitors can't order any more, and the orders already in are finished here.
// A shop with none is offered the website instead, as on /website.
import { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { PageHeader } from "@/components/app/shared";
import { PageSpinner } from "@app/components/PageSpinner";
import { syncUILang, useUILang } from "@app/platform/site/studio/uiStrings";
import { useI18nStore } from "@/i18n";
import { API_BASE } from "./api";
import { createSiteOrdersClient } from "./siteOrders";
import WebsiteOff from "./WebsiteOff";
import WebsiteOrders, { LIST } from "./WebsiteOrders";
import { inLang } from "./websiteStrings";
import "./website.css";

export default function OrdersWhileOff() {
  const locale = useI18nStore((s) => s.locale);
  useEffect(() => syncUILang(locale), [locale]); // as WebsiteLayout does
  useUILang();
  const [params] = useSearchParams();
  const list = useQuery({ queryKey: LIST, queryFn: createSiteOrdersClient({ baseUrl: API_BASE }).listOrders });
  if (list.isPending) return <PageSpinner />;
  if (list.data && !list.data.items.length) return <WebsiteOff />;
  return (
    <div className="website-module-page flex flex-col gap-6">
      <PageHeader title={inLang("طلبات الموقع", "Website orders")}
        description={inLang("الموقع مقفول ومش بياخد طلبات جديدة. الطلبات اللي جات قبل كده بتكمّلها من هنا.",
          "The website is off and takes no new orders. Finish the ones already in from here.")} />
      <WebsiteOrders apiBase={API_BASE} asked={params.get("order")} />
    </div>
  );
}
