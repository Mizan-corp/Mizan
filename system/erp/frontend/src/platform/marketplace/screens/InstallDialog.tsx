/** Before a module is turned on: the other modules that come on with it, as the server will turn them on. */
import { Button, Modal, Spinner } from "@/components/ui";
import { useErpText } from "@app/lib/erpStrings";
import type { ModuleManifest } from "@app/stores/modules";
import "../marketplaceStrings";

export function InstallDialog({ module, comesWith, busy, onClose, onInstall }: {
  module: ModuleManifest | null;
  comesWith: ModuleManifest[];
  busy: boolean;
  onClose: () => void;
  onInstall: (module: ModuleManifest) => void;
}) {
  const { t, tf, named } = useErpText();
  return (
    <Modal open={!!module} onClose={onClose} title={module ? tf("تثبيت وحدة «{name}»", { name: named(module.name, module.name_en) }) : ""}>
      <form className="flex flex-col gap-4 text-sm" onSubmit={(e) => { e.preventDefault(); if (module) onInstall(module); }}>
        <div className="flex flex-col gap-2">
          <p>{t("هتتثبّت معاها كمان:")}</p>
          <ul className="flex list-disc flex-col gap-1 ps-5">
            {comesWith.map((m) => <li key={m.id} className="font-semibold">{named(m.name, m.name_en)}</li>)}
          </ul>
          <p className="text-muted-foreground">{t("هيظهروا في القوايم للي معاه صلاحيتهم.")}</p>
        </div>
        <div className="flex gap-2">
          <Button type="submit" disabled={busy}>{busy ? <Spinner /> : t("تثبيت الوحدات")}</Button>
          <Button type="button" variant="outline" onClick={onClose}>{t("إلغاء")}</Button>
        </div>
      </form>
    </Modal>
  );
}
