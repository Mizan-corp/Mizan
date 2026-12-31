// Safes, bank accounts and payment wallets: create, edit, stop and bring back; deposit, withdraw
// (a manager with finance), wallet → safe transfers and a wallet's reset to zero (recorded as an
// adjustment). Whoever holds the shop's cash by name is here until it is put in a safe, spent or withdrawn.
// Every movement carries a client id, so a retried request never moves the money twice.
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeftRight, Banknote, History, Pencil, Plus, Power, RotateCcw, UserRound, Wallet } from "lucide-react";
import { Skeleton } from "@/components/kit/skeleton";
import { ListRow, ListRows, ResponsiveList } from "@/components/app/list";
import { Money } from "@/components/app/shared";
import { api } from "@/lib/api";
import { D, dateTime, readAmount } from "@/lib/format";
import { AmountInput, StillNeeded } from "@app/components/AmountInput";
import { moneyIn, useCurrency } from "@app/lib/currency";
import { useErpText } from "@app/lib/erpStrings";
import { sound } from "@/lib/sound";
import { useAuth } from "@/stores/auth";
import { Badge, Button, ConfirmDialog, Empty, ErrorBox, Input, Modal, Select, Spinner, useToast } from "@/components/ui";
import { newClientId, SAFE_TYPE_LABEL, type Safe, type WalletRow } from "../api";
import { cashSafeOf, useAccountPlaces } from "@app/components/accounts";
import { called, useOwnBranches } from "@app/components/BranchNote";
import { SampleTag } from "@app/components/SampleTag";
import type { ExpenseForm } from "../lib";

type Move = { kind: "deposit" | "withdraw" | "carry"; safe: Safe } | { kind: "transfer"; wallet: WalletRow };
type SafeType = keyof typeof SAFE_TYPE_LABEL;
type SafeForm = { id?: string; name: string; location: string; safe_type: SafeType; warehouse_id: string };
type WalletForm = { id?: string; name: string; type: string; phone: string; warehouse_id: string };
type Stop = { what: "safe"; row: Safe } | { what: "wallet"; row: WalletRow };

const WALLET_TYPES: Record<string, string> = {
  vodafone_cash: "فودافون كاش",
  orange_cash: "أورنج كاش",
  etisalat_cash: "اتصالات كاش",
  instapay: "إنستاباي",
  mobile: "محفظة إلكترونية",
  bank: "حساب بنكي",
  cash: "نقدي",
};

export function TreasuryWorkspace({ onExpense }: { onExpense: (start: Partial<ExpenseForm>) => void }) {
  const { en, t, tf, lang } = useErpText();
  const { whose } = useAccountPlaces();
  const qc = useQueryClient();
  const { toast } = useToast();
  const can = useAuth((s) => s.can);
  const isManager = useAuth((s) => !!s.user?.is_manager);
  const manage = can("finance");
  const [showStopped, setShowStopped] = useState(false);
  const safes = useQuery({
    queryKey: ["safes", { all: showStopped }],
    queryFn: () => api.get<Safe[]>("/safes", { include_inactive: showStopped ? "true" : undefined, people: "true" }),
  });
  const wallets = useQuery({
    queryKey: ["wallets", { all: showStopped }],
    queryFn: () => api.get<WalletRow[]>("/wallets", { include_inactive: showStopped ? "true" : undefined }),
  });

  const [move, setMove] = useState<Move | null>(null);
  const [clientId, setClientId] = useState("");
  const [amount, setAmount] = useState("");
  const [note, setNote] = useState("");
  const [income, setIncome] = useState(false);
  const [toSafe, setToSafe] = useState("");
  const [safeForm, setSafeForm] = useState<SafeForm | null>(null);
  const [walletForm, setWalletForm] = useState<WalletForm | null>(null);
  const [stop, setStop] = useState<Stop | null>(null);
  const [history, setHistory] = useState<{ what: "safe" | "wallet"; id: string; name: string } | null>(null);
  const [resetting, setResetting] = useState<{ wallet: WalletRow; clientId: string } | null>(null);
  const cur = useCurrency();
  const moneyEGP = (v: string | number) => moneyIn(v, cur);

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["safes"] });
    qc.invalidateQueries({ queryKey: ["wallets"] });
  };
  const openMove = (m: Move) => {
    setMove(m);
    setClientId(newClientId());
    setAmount(m.kind !== "transfer" && m.safe.safe_type === "person" ? D(m.safe.balance ?? 0).toFixed(2) : "");
    setNote("");
    setIncome(false);
    setToSafe(m.kind === "carry" ? (cashSafes[0] ?? (banks.length === 1 ? banks[0] : null))?.id ?? "" : m.kind === "transfer" ? cashSafeOf(activeSafes, m.wallet.warehouse_id) : "");
  };

  const needs = [move?.kind === "transfer" && !toSafe && "الخزنة المستلمة", move?.kind === "carry" && !toSafe && "المكان اللي هتروحه الفلوس",
    !readAmount(amount, 2)?.gt(0) && "المبلغ"].filter(Boolean) as string[];
  const act = useMutation({
    mutationFn: () => {
      sound.click();
      const a = readAmount(amount, 2)!.toFixed(2);
      const m = move!;
      if (m.kind === "transfer")
        return api.post("/safes/transfer", { from_wallet_id: m.wallet.id, to_safe_id: toSafe, amount: a, note: note || null, client_id: clientId });
      if (m.kind === "carry")
        return api.post(`/safes/${m.safe.id}/move`, { to_safe_id: toSafe, amount: a, note: note || null, client_id: clientId });
      if (m.kind === "deposit") return api.post(`/safes/${m.safe.id}/deposit`, { amount: a, notes: note || null, income, client_id: clientId });
      return api.post(`/safes/${m.safe.id}/withdraw`, { amount: a, note: note || null, client_id: clientId });
    },
    onSuccess: () => {
      sound.success();
      toast("success", t("تم تسجيل الحركة"));
      setMove(null);
      refresh();
    },
    onError: () => sound.error(),
  });

  const saveSafe = useMutation({
    mutationFn: (f: SafeForm) => {
      const body = { name: f.name.trim(), location: f.location.trim() || null, safe_type: f.safe_type, warehouse_id: f.warehouse_id || null };
      return f.id ? api.put(`/safes/${f.id}`, body) : api.post("/safes", body);
    },
    onSuccess: (_r, f) => {
      sound.success();
      toast("success", f.id ? t("حُفظت الخزنة") : t("أُضيفت الخزنة"));
      setSafeForm(null);
      refresh();
    },
    onError: () => sound.error(),
  });

  const saveWallet = useMutation({
    mutationFn: (f: WalletForm) => {
      const body = { name: f.name.trim(), type: f.type, phone: f.phone.trim() || null, warehouse_id: f.warehouse_id || null };
      return f.id ? api.put(`/wallets/${f.id}`, body) : api.post("/wallets", body);
    },
    onSuccess: (_r, f) => {
      sound.success();
      toast("success", f.id ? t("حُفظت المحفظة") : t("أُضيفت المحفظة"));
      setWalletForm(null);
      refresh();
    },
    onError: () => sound.error(),
  });

  const setActive = useMutation({
    mutationFn: ({ what, id, active }: { what: "safe" | "wallet"; id: string; active: boolean }) => {
      const base = what === "safe" ? "/safes" : "/wallets";
      return active ? api.post(`${base}/${id}/activate`) : api.del(`${base}/${id}`);
    },
    onSuccess: (_r, v) => {
      sound.success();
      toast("success", v.active ? t("أُعيد التفعيل") : t("تم الإيقاف"));
      setStop(null);
      refresh();
    },
    onError: (e) => {
      sound.error();
      setStop(null);
      toast("error", (e as Error).message);
    },
  });

  const reset = useMutation({
    mutationFn: (r: { wallet: WalletRow; clientId: string }) =>
      api.post(`/wallets/${r.wallet.id}/reset-balance`, { client_id: r.clientId }),
    onSuccess: () => {
      sound.success();
      toast("success", t("صُفّر رصيد المحفظة بحركة تسوية"));
      setResetting(null);
      refresh();
    },
    onError: (e) => {
      sound.error();
      setResetting(null);
      toast("error", (e as Error).message);
    },
  });

  const { company, mine } = useOwnBranches(), own = company ? "" : mine[0]?.id ?? "";
  const byBranch = [...(safes.data ?? []), ...(wallets.data ?? [])].some((a) => a.warehouse_id);
  const places = (safes.data ?? []).filter((s) => s.safe_type !== "person");
  const people = (safes.data ?? []).filter((s) => s.safe_type === "person");
  const holding = people.filter((s) => showStopped || !D(s.balance ?? 0).isZero());
  const activeSafes = places.filter((s) => s.is_active);
  // Cash in somebody's hand goes to a cash safe first: the shop's main one, which is its first, then the shifts' own.
  const banks = activeSafes.filter((s) => s.safe_type === "bank");
  const cashSafes = activeSafes.filter((s) => s.safe_type !== "bank")
    .sort((a, b) => Number(a.safe_type === "temporary") - Number(b.safe_type === "temporary") || (a.created_at ?? "").localeCompare(b.created_at ?? ""));
  const byOwner = move?.kind === "withdraw" && move.safe.safe_type === "person";
  const loading = safes.isLoading || wallets.isLoading;
  const failed = safes.isError ? safes : wallets.isError ? wallets : null;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <label className="flex items-center gap-2 text-xs font-medium text-muted">
          <input type="checkbox" checked={showStopped} onChange={(e) => setShowStopped(e.target.checked)} />
          {t("إظهار الخزائن والمحافظ الموقوفة")}
        </label>
        {manage && (
          <div className="flex gap-2">
            <Button size="sm" className="gap-1.5 text-xs font-bold"
                    onClick={() => setSafeForm({ name: "", location: "", safe_type: "permanent", warehouse_id: own })}>
              <Plus className="size-4" /> {t("خزنة أو حساب بنكي")}
            </Button>
            <Button size="sm" variant="outline" className="gap-1.5 text-xs font-bold"
                    onClick={() => setWalletForm({ name: "", type: "vodafone_cash", phone: "", warehouse_id: own })}>
              <Plus className="size-4" /> {t("محفظة")}
            </Button>
          </div>
        )}
      </div>

      {loading ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-44 w-full rounded-2xl" />)}
        </div>
      ) : failed ? (
        <ErrorBox message={(failed.error as Error).message} onRetry={() => { safes.refetch(); wallets.refetch(); }} />
      ) : (
        <>
          <section>
            <h2 className="text-base font-bold text-ink">{t("الخزائن والحسابات البنكية")}</h2>
            <p className="mb-4 text-xs text-muted">{t("منها تُصرف المصروفات ودفعات الموردين والرواتب، وإليها تدخل التحصيلات.")}</p>
            {!places.length ? (
              <Empty text={t("لا توجد خزائن بعد")} hint={t("أضف خزنة لتتمكن من اعتماد المصروفات وتحصيل دفعات العملاء خارج الوردية.")}
                     icon={<Banknote className="size-10" />} />
            ) : (
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                {places.map((s) => (
                  <div key={s.id} className={`rounded-2xl border border-line bg-card p-5 space-y-4 shadow-xs ${s.is_active ? "" : "opacity-60"}`}>
                    <div className="flex items-center justify-between gap-2">
                      <span className="flex items-center gap-2 font-bold text-ink">
                        <Banknote className="size-5 text-amber-500" /> <bdi lang={lang(s.name)}>{s.name}</bdi> <SampleTag show={s.is_demo} />
                      </span>
                      <div className="flex items-center gap-1">
                        {!s.is_active && <Badge tone="danger">{t("موقوفة")}</Badge>}
                        <Badge tone="muted">{t(SAFE_TYPE_LABEL[s.safe_type as SafeType] ?? s.safe_type)}</Badge>
                      </div>
                    </div>
                    {byBranch && <p className="text-xs text-muted">{whose(s)}</p>}
                    {s.location && <p className="text-xs text-muted" lang={lang(s.location)}>{s.location}</p>}
                    {s.theirs === false ? <p className="text-xs text-muted">{t("بتودّع فيها بس. رصيدها والصرف منها للمدير العام.")}</p> : (
                      <div>
                        <span className="text-xs text-muted block mb-1">{t("الرصيد الحالي")}</span>
                        <p className="num text-2xl font-black text-primary">{s.balance != null ? moneyEGP(s.balance) : "—"}</p>
                      </div>
                    )}
                    {manage && (
                      <div className="flex flex-wrap gap-2 pt-2 border-t border-line/60">
                        {s.is_active && (
                          <>
                            <Button variant="outline" size="sm" className="flex-1 font-bold text-xs" onClick={() => openMove({ kind: "deposit", safe: s })}>
                              {t("إيداع")}
                            </Button>
                            {isManager && s.theirs !== false && (
                              <Button variant="outline" size="sm" className="flex-1 font-bold text-xs" onClick={() => openMove({ kind: "withdraw", safe: s })}>
                                {en ? "Withdraw" : "سحب"}
                              </Button>
                            )}
                          </>
                        )}
                        {s.theirs !== false && <>
                        <Button variant="ghost" size="icon" aria-label={tf("سجل {name}", { name: s.name })} className="size-8 px-0!"
                                onClick={() => setHistory({ what: "safe", id: s.id, name: s.name })}>
                          <History className="size-4" />
                        </Button>
                        <Button variant="ghost" size="icon" aria-label={tf("تعديل {name}", { name: s.name })} className="size-8 px-0!"
                                onClick={() => setSafeForm({ id: s.id, name: s.name, location: s.location ?? "", safe_type: s.safe_type as SafeType, warehouse_id: s.warehouse_id ?? "" })}>
                          <Pencil className="size-4" />
                        </Button>
                        <Button variant="ghost" size="icon" aria-label={s.is_active ? tf("إيقاف {name}", { name: s.name }) : tf("تفعيل {name}", { name: s.name })} className="size-8 px-0!"
                                disabled={setActive.isPending}
                                onClick={() => (s.is_active ? setStop({ what: "safe", row: s }) : setActive.mutate({ what: "safe", id: s.id, active: true }))}>
                          <Power className="size-4" />
                        </Button>
                        </>}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </section>

          {!!holding.length && (
            <section>
              <h2 className="text-base font-bold text-ink">{t("فلوس مع أشخاص")}</h2>
              <p className="mb-4 text-xs text-muted">{t("نقدية خرجت من درج وردية وقت القفل، ولسه مع حد من الفريق. دي فلوس المحل لحد ما تتحط في خزنة، أو تتصرف، أو ياخدها المالك.")}</p>
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                {holding.map((s) => (
                  <div key={s.id} className="rounded-2xl border border-line bg-card p-5 space-y-4 shadow-xs">
                    <div className="flex items-center justify-between gap-2">
                      <span className="flex min-w-0 items-center gap-2 font-bold text-ink">
                        <UserRound className="size-5 shrink-0 text-primary" /> <bdi lang={lang(s.name)}>{s.name}</bdi>
                      </span>
                      {manage && (
                        <Button variant="ghost" size="icon" aria-label={tf("سجل {name}", { name: s.name })} className="size-8 px-0!"
                                onClick={() => setHistory({ what: "safe", id: s.id, name: s.name })}>
                          <History className="size-4" />
                        </Button>
                      )}
                    </div>
                    <div>
                      <span className="text-xs text-muted block mb-1">{t("الرصيد الحالي")}</span>
                      <p className="num text-2xl font-black text-ink">{s.balance != null ? moneyEGP(s.balance) : "—"}</p>
                    </div>
                    {manage && !D(s.balance ?? 0).isZero() && (
                      <div className="flex flex-wrap gap-2 pt-2 border-t border-line/60">
                        <Button size="sm" className="flex-1 font-bold text-xs" onClick={() => openMove({ kind: "carry", safe: s })}>
                          {t("انقل لخزنة")}
                        </Button>
                        <Button variant="outline" size="sm" className="flex-1 font-bold text-xs" onClick={() => onExpense({ source: `safe:${s.id}` })}>
                          {t("مصروف")}
                        </Button>
                        {isManager && (
                          <Button variant="outline" size="sm" className="flex-1 font-bold text-xs" onClick={() => openMove({ kind: "withdraw", safe: s })}>
                            {t("خدها المالك")}
                          </Button>
                        )}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </section>
          )}

          <section>
            <h2 className="text-base font-bold text-ink">{t("محافظ الدفع الإلكتروني")}</h2>
            <p className="mb-4 text-xs text-muted">{t("فودافون كاش وإنستاباي وغيرها: تدخلها مبيعات المحفظة ويُحوَّل رصيدها إلى خزنة.")}</p>
            {!wallets.data?.length ? (
              <Empty text={t("لا توجد محافظ")} hint={t("أضف محفظة لتقبل الدفع الإلكتروني في نقطة البيع.")} icon={<Wallet className="size-10" />} />
            ) : (
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                {wallets.data.map((w) => (
                  <div key={w.id} className={`rounded-2xl border border-line bg-card p-5 space-y-4 shadow-xs ${w.is_active ? "" : "opacity-60"}`}>
                    <div className="flex items-center justify-between gap-2">
                      <span className="flex items-center gap-2 font-bold text-ink">
                        <Wallet className="size-5 text-primary" /> <bdi lang={lang(w.name)}>{w.name}</bdi> <SampleTag show={w.is_demo} />
                      </span>
                      <div className="flex items-center gap-1">
                        {!w.is_active && <Badge tone="danger">{t("موقوفة")}</Badge>}
                        <Badge tone="brand">{t(WALLET_TYPES[w.type] ?? w.type)}</Badge>
                      </div>
                    </div>
                    {byBranch && <p className="text-xs text-muted">{whose(w)}</p>}
                    {w.phone && <p className="num text-xs text-muted" dir="ltr">{w.phone}</p>}
                    {w.theirs === false ? <p className="text-xs text-muted">{t("رصيدها والصرف منها للمدير العام.")}</p> : (
                      <div>
                        <span className="text-xs text-muted block mb-1">{t("الرصيد المتاح")}</span>
                        <p className="num text-xl font-black text-ink">{w.balance != null ? moneyEGP(w.balance) : "—"}</p>
                      </div>
                    )}
                    {manage && w.theirs !== false && (
                      <div className="flex flex-wrap gap-2 pt-2 border-t border-line/60">
                        {w.is_active && (
                          <Button variant="outline" size="sm" className="flex-1 font-bold text-xs gap-1.5"
                                  disabled={!activeSafes.length} onClick={() => openMove({ kind: "transfer", wallet: w })}>
                            <ArrowLeftRight className="size-3.5" /> {t("تحويل إلى خزنة")}
                          </Button>
                        )}
                        {w.balance != null && !D(w.balance).isZero() && (
                          <Button variant="ghost" size="icon" aria-label={tf("تصفير رصيد {name}", { name: w.name })} className="size-8 px-0!"
                                  disabled={reset.isPending} onClick={() => setResetting({ wallet: w, clientId: newClientId() })}>
                            <RotateCcw className="size-4" />
                          </Button>
                        )}
                        <Button variant="ghost" size="icon" aria-label={tf("سجل {name}", { name: w.name })} className="size-8 px-0!"
                                onClick={() => setHistory({ what: "wallet", id: w.id, name: w.name })}>
                          <History className="size-4" />
                        </Button>
                        <Button variant="ghost" size="icon" aria-label={tf("تعديل {name}", { name: w.name })} className="size-8 px-0!"
                                onClick={() => setWalletForm({ id: w.id, name: w.name, type: w.type, phone: w.phone ?? "", warehouse_id: w.warehouse_id ?? "" })}>
                          <Pencil className="size-4" />
                        </Button>
                        <Button variant="ghost" size="icon" aria-label={w.is_active ? tf("إيقاف {name}", { name: w.name }) : tf("تفعيل {name}", { name: w.name })} className="size-8 px-0!"
                                disabled={setActive.isPending}
                                onClick={() => (w.is_active ? setStop({ what: "wallet", row: w }) : setActive.mutate({ what: "wallet", id: w.id, active: true }))}>
                          <Power className="size-4" />
                        </Button>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </section>
        </>
      )}

      {/* Deposit / withdraw / transfer */}
      <Modal open={!!move} onClose={() => setMove(null)}
             title={!move ? "" : move.kind === "transfer" ? tf("تحويل من {name} إلى خزنة", { name: move.wallet.name })
               : move.kind === "carry" ? tf("نقل فلوس من {name}", { name: move.safe.name })
               : move.kind === "deposit" ? tf("إيداع في {name}", { name: move.safe.name })
               : byOwner ? tf("فلوس مع {name} خدها المالك", { name: move.safe.name }) : tf("سحب من {name}", { name: move.safe.name })}>
        <form className="flex flex-col gap-4"
              onSubmit={(e) => {
                e.preventDefault();
                if (!act.isPending && !needs.length) act.mutate();
              }}>
          {move?.kind === "transfer" && (
            <div>
              <label htmlFor="move-safe" className="mb-1 block text-xs font-semibold text-muted">{t("الخزنة المستلمة *")}</label>
              <Select id="move-safe" value={toSafe} onChange={(e) => setToSafe(e.target.value)}>
                <option value="">{t("— اختر الخزنة —")}</option>
                {activeSafes.map((s) => <option key={s.id} value={s.id} lang={lang(s.name)}>{s.name}</option>)}
              </Select>
            </div>
          )}
          {move?.kind === "carry" && (
            <div>
              <label htmlFor="move-to" className="mb-1 block text-xs font-semibold text-muted">{t("بتروح فين *")}</label>
              <Select id="move-to" value={toSafe} onChange={(e) => setToSafe(e.target.value)}>
                <option value="">{t("— اختر المكان —")}</option>
                {[...cashSafes, ...banks].map((s) => <option key={s.id} value={s.id} lang={lang(s.name)}>{s.name}</option>)}
                {people.length > 1 && (
                  <optgroup label={t("مع شخص تاني")}>
                    {people.filter((s) => s.id !== move.safe.id && s.is_active).map((s) => <option key={s.id} value={s.id} lang={lang(s.name)}>{s.name}</option>)}
                  </optgroup>
                )}
              </Select>
            </div>
          )}
          <div>
            <label htmlFor="move-amount" className="mb-1 block text-xs font-semibold text-muted">{tf("المبلغ ({currency}) *", { currency: cur })}</label>
            <AmountInput id="move-amount" autoFocus={move?.kind !== "carry"} className="text-lg font-bold" positive value={amount} onChange={setAmount} />
          </div>
          <div>
            <label htmlFor="move-note" className="mb-1 block text-xs font-semibold text-muted">{t("البيان")}</label>
            <Input id="move-note" maxLength={500} value={note} onChange={(e) => setNote(e.target.value)}
                   placeholder={move?.kind === "carry" || byOwner ? undefined : move?.kind === "withdraw" ? t("سبب السحب ومن استلم المبلغ") : t("مصدر المبلغ")} />
          </div>
          {move?.kind === "deposit" && (
            <div>
              <label htmlFor="move-source" className="mb-1 block text-xs font-semibold text-muted">{t("الفلوس دي")}</label>
              <Select id="move-source" className="w-full" value={income ? "income" : ""} onChange={(e) => setIncome(e.target.value === "income")}>
                <option value="">{t("فلوس المحل: من المالك، أو من مكان تاني")}</option>
                <option value="income">{t("إيراد من غير البيع")}</option>
              </Select>
            </div>
          )}
          {move?.kind !== "transfer" && (
            <p className="text-[11px] text-muted">
              {move?.kind === "carry" ? tf("الرصيد {amount}. النقل مش مصروف، ومش بيقلّل الربح.", { amount: moneyEGP(move.safe.balance ?? 0) })
                : move?.kind === "deposit" ? (income ? t("هتتحسب في الأرباح كإيراد آخر.") : t("مش هتتحسب في الأرباح. نقدية الوردية بتتورّد من شاشة الوردية."))
                : <>{byOwner ? t("اللي خده المالك مش مصروف، ومش بيقلّل الربح. لو الفلوس دي اتصرفت على المحل، اختار")
                      : t("السحب مش بيقلّل الربح. لو الفلوس دي اتصرفت على المحل، اختار")}{" "}
                    <button type="button" className="font-bold text-primary underline"
                            onClick={() => move?.kind === "withdraw" && onExpense({ amount, description: note, source: `safe:${move.safe.id}` })}>{t("«مصروف»")}</button>.</>}
            </p>
          )}
          {act.isError && <ErrorBox message={(act.error as Error).message} />}
          <StillNeeded items={needs} />
          <Button type="submit" className="w-full h-11 font-bold text-xs rounded-xl" disabled={act.isPending || needs.length > 0}>
            {act.isPending ? <Spinner /> : t("تأكيد العملية")}
          </Button>
        </form>
      </Modal>

      {/* Create / edit a safe */}
      <Modal open={!!safeForm} onClose={() => setSafeForm(null)} title={safeForm?.id ? t("تعديل الخزنة") : t("خزنة أو حساب بنكي جديد")}>
        {safeForm && (
          <form className="flex flex-col gap-4"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (!saveSafe.isPending && safeForm.name.trim()) saveSafe.mutate(safeForm);
                }}>
            <div>
              <label htmlFor="safe-name" className="mb-1 block text-xs font-semibold text-muted">{t("الاسم *")}</label>
              <Input id="safe-name" autoFocus maxLength={128} value={safeForm.name}
                     onChange={(e) => setSafeForm({ ...safeForm, name: e.target.value })} />
            </div>
            <div>
              <label htmlFor="safe-type" className="mb-1 block text-xs font-semibold text-muted">{t("النوع")}</label>
              <Select id="safe-type" value={safeForm.safe_type}
                      onChange={(e) => setSafeForm({ ...safeForm, safe_type: e.target.value as SafeType })}>
                {Object.entries(SAFE_TYPE_LABEL).map(([k, v]) => <option key={k} value={k}>{t(v)}</option>)}
              </Select>
            </div>
            <div>
              <label htmlFor="safe-location" className="mb-1 block text-xs font-semibold text-muted">{t("المكان أو رقم الحساب")}</label>
              <Input id="safe-location" maxLength={256} value={safeForm.location}
                     onChange={(e) => setSafeForm({ ...safeForm, location: e.target.value })} />
            </div>
            <WhoseField id="safe-branch" value={safeForm.warehouse_id} onChange={(warehouse_id) => setSafeForm({ ...safeForm, warehouse_id })} />
            {saveSafe.isError && <ErrorBox message={(saveSafe.error as Error).message} />}
            <Button type="submit" className="w-full h-10 font-bold" disabled={saveSafe.isPending || !safeForm.name.trim()}>
              {saveSafe.isPending ? <Spinner /> : t("حفظ")}
            </Button>
          </form>
        )}
      </Modal>

      {/* Create / edit a wallet */}
      <Modal open={!!walletForm} onClose={() => setWalletForm(null)} title={walletForm?.id ? t("تعديل المحفظة") : t("محفظة جديدة")}>
        {walletForm && (
          <form className="flex flex-col gap-4"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (!saveWallet.isPending && walletForm.name.trim()) saveWallet.mutate(walletForm);
                }}>
            <div>
              <label htmlFor="wallet-name" className="mb-1 block text-xs font-semibold text-muted">{t("الاسم *")}</label>
              <Input id="wallet-name" autoFocus maxLength={128} value={walletForm.name}
                     onChange={(e) => setWalletForm({ ...walletForm, name: e.target.value })} />
            </div>
            <div>
              <label htmlFor="wallet-type" className="mb-1 block text-xs font-semibold text-muted">{t("النوع")}</label>
              <Select id="wallet-type" value={walletForm.type} onChange={(e) => setWalletForm({ ...walletForm, type: e.target.value })}>
                {Object.entries(WALLET_TYPES).map(([k, v]) => <option key={k} value={k}>{t(v)}</option>)}
                {!(walletForm.type in WALLET_TYPES) && <option value={walletForm.type}>{walletForm.type}</option>}
              </Select>
            </div>
            <div>
              <label htmlFor="wallet-phone" className="mb-1 block text-xs font-semibold text-muted">{t("رقم المحفظة")}</label>
              <Input id="wallet-phone" className="num" dir="ltr" maxLength={32} value={walletForm.phone}
                     onChange={(e) => setWalletForm({ ...walletForm, phone: e.target.value })} />
            </div>
            <WhoseField id="wallet-branch" value={walletForm.warehouse_id} onChange={(warehouse_id) => setWalletForm({ ...walletForm, warehouse_id })} />
            {saveWallet.isError && <ErrorBox message={(saveWallet.error as Error).message} />}
            <Button type="submit" className="w-full h-10 font-bold" disabled={saveWallet.isPending || !walletForm.name.trim()}>
              {saveWallet.isPending ? <Spinner /> : t("حفظ")}
            </Button>
          </form>
        )}
      </Modal>

      <ConfirmDialog
        open={!!stop}
        onClose={() => setStop(null)}
        onConfirm={() => stop && setActive.mutate({ what: stop.what, id: stop.row.id, active: false })}
        title={stop ? tf("إيقاف {name}", { name: stop.row.name }) : ""}
        message={t("لا يُستخدم بعد الإيقاف في الدفع أو التحصيل، ويبقى سجله كما هو. لا يُوقف إلا إذا كان رصيده صفراً.")}
        confirmLabel={t("إيقاف")}
      />

      <ConfirmDialog
        open={!!resetting}
        onClose={() => setResetting(null)}
        onConfirm={() => resetting && !reset.isPending && reset.mutate(resetting)}
        title={tf("تصفير رصيد {name}", { name: resetting?.wallet.name ?? "" })}
        message={tf("يُسجَّل الفرق ({amount}) حركة تسوية في سجل المحفظة ويُرحَّل للدفاتر، ولا يُمسح شيء. استخدمه حين لا يطابق الرصيد ما في المحفظة فعلاً؛ لنقل المال إلى خزنة استخدم «تحويل إلى خزنة».",
                    { amount: resetting?.wallet.balance != null ? moneyEGP(resetting.wallet.balance) : "" })}
        confirmLabel={t("تصفير الرصيد")}
      />

      <HistoryModal target={history} onClose={() => setHistory(null)} />
    </div>
  );
}

interface Movement {
  id: string;
  tx_type: string;
  amount: string;
  note: string | null;
  created_at: string;
  user_name?: string | null;
}

const TX_LABEL: Record<string, string> = {
  deposit: "إيداع", withdraw: "سحب", sale: "بيع", return: "مرتجع", expense: "مصروف", expense_reversed: "إلغاء مصروف",
  safe_transfer: "تحويل إلى خزنة", adjustment: "تسوية", customer_payment: "تحصيل", customer_payment_reversal: "عكس تحصيل",
  held: "مدفوع قبل الفاتورة", held_corrected: "تصحيح مدفوع قبل الفاتورة", held_back: "ردّ مدفوع قبل الفاتورة",
};

/** The branch an account belongs to. A shop of one branch isn't asked, and who works in some of them adds to those. */
function WhoseField({ id, value, onChange }: { id: string; value: string; onChange: (branch: string) => void }) {
  const { t, en } = useErpText();
  const { company, mine } = useOwnBranches();
  if (company && mine.length < 2) return null;
  return (
    <div>
      <label htmlFor={id} className="mb-1 block text-xs font-semibold text-muted">{t("الفرع")}</label>
      <Select id={id} value={value} onChange={(e) => onChange(e.target.value)} aria-describedby={`${id}-means`}>
        {company && <option value="">{t("كل الشركة")}</option>}
        {mine.map((b) => <option key={b.id} value={b.id}>{en ? b.name : called(b.name)}</option>)}
      </Select>
      <p id={`${id}-means`} className="mt-1 text-xs text-muted">
        {t(value ? "بتيجي الأول في شغل الفرع ده، واللي شغال في فرع تاني بس مش هيشوفها." : "بتظهر لكل الفروع.")}
      </p>
    </div>
  );
}

function HistoryModal({ target, onClose }: { target: { what: "safe" | "wallet"; id: string; name: string } | null; onClose: () => void }) {
  const { en, t, tf, lang } = useErpText();
  const cur = useCurrency();
  const rows = useQuery({
    queryKey: ["treasury-history", target?.what, target?.id],
    queryFn: () => api.get<Movement[]>(`/${target!.what === "safe" ? "safes" : "wallets"}/${target!.id}/history`),
    enabled: !!target,
  });
  const kind = (m: Movement) => (en && m.tx_type === "customer_payment" ? "Collection" : t(TX_LABEL[m.tx_type] ?? m.tx_type));
  const goesOut = (m: Movement) => m.tx_type === "withdraw" || Number(m.amount) < 0;
  return (
    <Modal open={!!target} onClose={onClose} title={tf("آخر الحركات — {name}", { name: target?.name ?? "" })} wide>
      {rows.isLoading ? (
        <div className="grid place-items-center p-8"><Spinner /></div>
      ) : rows.isError ? (
        <ErrorBox message={(rows.error as Error).message} onRetry={() => rows.refetch()} />
      ) : !rows.data?.length ? (
        <Empty text={t("لا توجد حركات بعد")} />
      ) : (
        <ResponsiveList tableFrom={560} table={<div className="overflow-x-auto rounded-xl border border-line">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-line bg-elevated/50 text-xs font-bold text-muted">
                <th className="p-3 text-start">{t("التاريخ")}</th>
                <th className="p-3 text-start">{t("الحركة")}</th>
                <th className="p-3 text-start">{t("البيان")}</th>
                <th className="p-3 text-end">{t("المبلغ")}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line/60">
              {rows.data.map((m) => {
                const out = goesOut(m);
                return (
                  <tr key={m.id}>
                    <td className="num p-3 text-xs text-muted">{dateTime(m.created_at)}</td>
                    <td className="p-3 text-xs">{kind(m)}</td>
                    <td className="p-3 text-xs text-muted" lang={lang(`${m.note ?? ""}${m.user_name ?? ""}`)}>{m.note || "—"}{m.user_name ? ` · ${m.user_name}` : ""}</td>
                    <td className={`num p-3 text-end font-bold ${out ? "text-rose-600" : "text-emerald-600 dark:text-emerald-400"}`}>
                      {moneyIn(D(m.amount).abs(), cur)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>}>
          <ListRows label={t("الحركة")}>
            {rows.data.map((m) => (
              <ListRow key={m.id} wholeName title={m.note ? <span lang={lang(m.note)}>{m.note}</span> : kind(m)}
                       amount={<Money sign={goesOut(m) ? "−" : "+"} value={D(m.amount).abs().toString()} currency={cur} className={goesOut(m) ? "" : "text-success-ink"} />}
                       details={[dateTime(m.created_at), m.user_name && <span lang={lang(m.user_name)}>{m.user_name}</span>]}
                       aside={m.note && kind(m)} />
            ))}
          </ListRows>
        </ResponsiveList>
      )}
    </Modal>
  );
}
