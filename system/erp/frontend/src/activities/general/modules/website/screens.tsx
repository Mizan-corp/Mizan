// The Website module's other screens, one per address (websiteScreens.ts).
import { useSearchParams } from "react-router-dom";
import { API_BASE } from "./api";
import { WebsiteLayout } from "./WebsiteLayout";
import WebsiteCustomers from "./WebsiteCustomers";
import WebsiteDelivery from "./WebsiteDelivery";
import WebsiteOrders from "./WebsiteOrders";
import WebsiteSubmissions from "./WebsiteSubmissions";

/** `?order=<id>`: the order a notification opens. */
export function OrdersScreen() {
  const [params] = useSearchParams();
  return <WebsiteLayout screen="orders"><WebsiteOrders apiBase={API_BASE} asked={params.get("order")} /></WebsiteLayout>;
}
export const MessagesScreen = () => <WebsiteLayout screen="messages"><WebsiteSubmissions apiBase={API_BASE} /></WebsiteLayout>;
export const CustomersScreen = () => <WebsiteLayout screen="customers"><WebsiteCustomers apiBase={API_BASE} /></WebsiteLayout>;
export const DeliveryScreen = () => <WebsiteLayout screen="delivery"><WebsiteDelivery apiBase={API_BASE} /></WebsiteLayout>;
