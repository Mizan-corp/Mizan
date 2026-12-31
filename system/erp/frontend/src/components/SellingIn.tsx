// The first time somebody goes to sell from «كل فروعي»: the till works in one branch, said before the first invoice is in it.
import { useState } from "react";
import { Button, Modal, Select } from "@/components/ui";
import { useAuth } from "@/stores/auth";
import { useErpText } from "@app/lib/erpStrings";
import { useBranch } from "./AppShell";
import { called } from "./BranchNote";
import { useBranchView } from "./branchView";

export function SellingIn() {
  const { t, tf, en } = useErpText();
  const { warehouses, branchId, branchName, setBranchId } = useBranch();
  const { all } = useBranchView();
  const key = `mizan.sells-in.${useAuth((s) => s.user?.id)}`;
  const [told, setTold] = useState(() => localStorage.getItem(key) === "1");
  if (!all || told || !branchId) return null;
  const start = () => { localStorage.setItem(key, "1"); setTold(true); };
  return (
    <Modal open mustRead onClose={start} title={tf("هتبيع في {branch}", { branch: en ? branchName : called(branchName) })}>
      <div className="flex flex-col gap-4">
        <p className="m-0 text-sm leading-relaxed text-muted-foreground">{t("الكاشير بيشتغل في فرع واحد: الفواتير والوردية والمخزون بيتسجلوا عليه. لو عايز فرع تاني، اختاره هنا، أو من اسم الفرع فوق في أي وقت.")}</p>
        <Select aria-label={t("الفرع")} className="h-11" value={branchId} onChange={(e) => setBranchId(e.target.value)}>
          {warehouses.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
        </Select>
        <Button className="h-11" onClick={start}>{t("ابدأ البيع")}</Button>
      </div>
    </Modal>
  );
}
