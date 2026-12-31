import { Component, type ReactNode } from "react";
import { CloudOff } from "lucide-react";
import { Button } from "@/components/kit/button";
import { Empty } from "@/components/ui";
import { useConnection } from "@app/lib/connection";
import { useErpText } from "@app/lib/erpStrings";
import { useSelling } from "@app/lib/selling";
import { TenantLink } from "@app/lib/tenant";
import "@app/lib/saleSyncStrings";

/** A screen's code that couldn't be fetched, in each browser's words. */
const NOT_LOADED = /dynamically imported module|importing a module script failed|error loading dynamically|unable to preload/i;

function NotLoaded() {
  const { t } = useErpText();
  const reachable = useConnection((s) => s.reachable);
  const till = (useSelling()?.to ?? "/pos") === "/pos";
  return (
    <Empty
      icon={<CloudOff className="size-10" strokeWidth={1.25} />}
      text={t(reachable ? "لم تُحمَّل هذه الشاشة" : "هذه الشاشة تحتاج إلى اتصال")}
      hint={reachable ? undefined : t(till ? "تُفتح بعد عودة الاتصال. نقطة البيع تعمل دون اتصال." : "تُفتح بعد عودة الاتصال.")}
      action={
        <div className="flex flex-wrap justify-center gap-2">
          {till && <Button nativeButton={false} render={<TenantLink to="/pos" />} className="h-11">{t("نقطة البيع")}</Button>}
          <Button variant="outline" className="h-11" onClick={() => window.location.reload()}>{t("إعادة المحاولة")}</Button>
        </div>
      }
    />
  );
}

/** Keeps the shell when a screen's code can't be loaded (no connection, and never opened on this
 * device). Any other error goes on to the app's own boundary. Moving to another `path` starts again. */
export class ScreenBoundary extends Component<{ path: string; children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  componentDidUpdate(before: { path: string }) {
    if (before.path !== this.props.path && this.state.error) this.setState({ error: null });
  }

  render() {
    const { error } = this.state;
    if (!error) return this.props.children;
    if (!NOT_LOADED.test(error.message ?? "")) throw error;
    return <NotLoaded />;
  }
}
