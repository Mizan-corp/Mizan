// The recipes with what each costs, and the waste. The dining room and the kitchen are in screens/.
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { UtensilsCrossed, BookOpen, Trash2, Layers, Scale, AlertTriangle, Flame } from "lucide-react";
import { Badge } from "@/components/kit/badge";
import { Button } from "@/components/kit/button";
import { Card } from "@/components/kit/card";
import { ErrorBox, Modal, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";
import { moneyIn, useCurrency } from "@app/lib/currency";
import { sound } from "@/lib/sound";
import { useAuth } from "@/stores/auth";
import { WasteDialog } from "./WasteDialog";

interface RecipeIngredient {
  id: string;
  raw_item_name: string;
  qty_per_portion: number;
  unit: string;
  unit_cost: number;
  yield_loss_pct: number;
  line_cost: number;
}

interface RecipeItem {
  id: string;
  menu_item_name: string;
  category: string;
  sale_price: number;
  yield_portions: number;
  prep_time_minutes: number;
  station: string;
  notes: string | null;
  ingredients: RecipeIngredient[];
  ingredient_count: number;
  calculated_cost: number;
  /** null: the dish has no price, so no percentage and no margin. */
  food_cost_pct: number | null;
  margin_pct: number | null;
  cost_status: "optimal" | "acceptable" | "high" | null;
}

interface IngredientsNeeded {
  total_depleted_cost: number;
  depleted_ingredients: { raw_item_name: string; unit: string; total_qty_depleted: number; total_cost: number }[];
}

interface WasteItem {
  id: string;
  item_name: string;
  qty: number;
  unit: string;
  estimated_cost: number;
  reason_code: string;
  reason_label: string;
  notes: string | null;
  logged_by: string;
  created_at: string;
}

interface WasteResponse {
  total_waste_cost: number;
  count: number;
  logs: WasteItem[];
}

function Nothing({ text }: { text: string }) {
  return <p className="rounded-xl border border-dashed border-border p-10 text-center text-sm text-muted-foreground">{text}</p>;
}

export default function RecipesAndWastePage() {
  const can = useAuth((a) => a.can);
  const maySeeRecipes = can("restaurant:recipes"), mayRecordWaste = can("restaurant:waste");
  const [tab, setTab] = useState<"recipes" | "waste">(maySeeRecipes ? "recipes" : "waste");
  const [selectedRecipe, setSelectedRecipe] = useState<RecipeItem | null>(null);
  const [isCalculating, setIsCalculating] = useState(false);
  const [needed, setNeeded] = useState<(IngredientsNeeded & { dish: string }) | null>(null);
  const [isRecordingWaste, setIsRecordingWaste] = useState(false);

  const { toast } = useToast();
  const cur = useCurrency();
  const money = (v: number) => moneyIn(v, cur);

  const recipesQuery = useQuery({
    queryKey: ["restaurant-recipes"],
    queryFn: () => api.get<RecipeItem[]>("/modules/restaurant/recipes"),
    enabled: maySeeRecipes,
  });

  const wasteQuery = useQuery({
    queryKey: ["restaurant-waste"],
    queryFn: () => api.get<WasteResponse>("/modules/restaurant/waste"),
    enabled: mayRecordWaste,
  });

  const recipes = recipesQuery.data ?? [];
  const wasteData = wasteQuery.data ?? { total_waste_cost: 0, count: 0, logs: [] };

  return (
    <div className="flex flex-col gap-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4 border-b border-border/60 pb-5">
        <div>
          <div className="flex items-center gap-2 text-xs font-semibold text-primary">
            <UtensilsCrossed className="size-4" />
            <span>وحدة المطاعم والكافيهات وإدارة الأغذية</span>
          </div>
          <h1 className="mt-1 flex items-center gap-2.5 text-2xl font-bold tracking-tight text-foreground">
            الصالة والوصفات
          </h1>
          <p className="mt-1 text-xs text-muted-foreground">
            الطاولات وتذاكر المطبخ وتكلفة الأطباق وسجل الهادر
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {([
            ["recipes", "الوصفات وتكلفتها", BookOpen, maySeeRecipes, recipes.length],
            ["waste", "الهادر والتالف", Trash2, mayRecordWaste, 0],
          ] as const).filter(([, , , allowed]) => allowed).map(([id, label, Icon, , count]) => (
            <Button
              key={id}
              variant={tab === id ? "default" : "outline"}
              size="sm"
              aria-pressed={tab === id}
              onClick={() => {
                sound.click();
                setTab(id);
              }}
              className="h-9 gap-1.5 text-xs font-bold"
            >
              <Icon className="size-3.5" />
              {label}
              {count > 0 && <span className="num ms-1 rounded-full bg-primary/20 px-1.5 text-[10px]">{count}</span>}
            </Button>
          ))}
        </div>
      </div>

      {/* Overview KPIs */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {mayRecordWaste && (
          <Card className="p-4">
            <p className="text-[11px] font-medium text-muted-foreground">إجمالي تكلفة الهادر المسجل</p>
            <div className="mt-1 flex items-baseline gap-2">
              <p className="num text-2xl font-black text-rose-600 dark:text-rose-400">{money(wasteData.total_waste_cost)}</p>
            </div>
            <p className="mt-1 text-[10px] text-muted-foreground"><span className="num font-semibold">{wasteData.count}</span> سجلات هادر وتالف</p>
          </Card>
        )}
      </div>

      {/* Tab 3: Recipe BOM & Food Costing (RES-02, RES-05, RES-10) */}
      {tab === "recipes" && (
        <div className="flex flex-col gap-4">
          <div className="rounded-xl border border-border/80 bg-card p-4">
            <h3 className="font-bold text-sm text-foreground flex items-center gap-2">
              <Scale className="size-4 text-primary" />
              وصفات الأطباق وتكلفتها
            </h3>
            <p className="mt-1 text-xs text-muted-foreground">
              تكلفة مكونات كل طبق مع ما يُفقد منها في الطهي، وهامش الربح من سعر بيعه
            </p>
          </div>

          {recipesQuery.isError && <ErrorBox message={(recipesQuery.error as Error).message} onRetry={() => recipesQuery.refetch()} />}
          {recipesQuery.data?.length === 0 && <Nothing text="لا توجد وصفات مسجلة." />}
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {recipes.map((r) => {
              const isOptimal = r.cost_status === "optimal";
              const isHigh = r.cost_status === "high";

              return (
                <Card
                  key={r.id}
                  className="overflow-hidden p-5 border-border/80 hover:border-primary/50 transition-all flex flex-col justify-between"
                >
                  <div>
                    <div className="flex items-start justify-between">
                      <div>
                        <Badge variant="outline" className="text-[10px] font-semibold text-muted-foreground mb-1.5">
                          {r.category}
                        </Badge>
                        <h3 className="font-bold text-base text-foreground">{r.menu_item_name}</h3>
                        <p className="text-[11px] text-primary flex items-center gap-1 mt-0.5">
                          <Flame className="size-3" />
                          {r.station}
                        </p>
                      </div>

                      <Badge
                        variant={r.food_cost_pct === null ? "outline" : isOptimal ? "success" : isHigh ? "destructive" : "warning"}
                        className="h-5 px-2 text-[10px] font-bold"
                      >
                        {r.food_cost_pct === null ? "بلا سعر بيع" : `تكلفة ${r.food_cost_pct}%`}
                      </Badge>
                    </div>

                    <div className="mt-4 grid grid-cols-2 gap-2 text-xs border-y border-border/50 py-3">
                      <div>
                        <span className="text-[11px] text-muted-foreground">سعر البيع:</span>
                        <p className="num text-base font-bold text-foreground">{r.sale_price > 0 ? money(r.sale_price) : "—"}</p>
                      </div>
                      <div>
                        <span className="text-[11px] text-muted-foreground">تكلفة المكونات:</span>
                        <p className="num text-base font-bold text-amber-600 dark:text-amber-400">
                          {money(r.calculated_cost)}
                        </p>
                      </div>
                      <div>
                        <span className="text-[11px] text-muted-foreground">هامش الربح:</span>
                        <p className="num font-semibold text-emerald-600 dark:text-emerald-400">
                          {r.margin_pct === null ? "—" : `${r.margin_pct}% (${money(r.sale_price - r.calculated_cost)})`}
                        </p>
                      </div>
                      <div>
                        <span className="text-[11px] text-muted-foreground">المكونات المسجلة:</span>
                        <p className="num font-semibold text-foreground">{r.ingredient_count} أصناف أولية</p>
                      </div>
                    </div>
                  </div>

                  <div className="mt-4 flex gap-2 pt-1">
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => {
                        sound.click();
                        setSelectedRecipe(r);
                      }}
                      className="flex-1 h-8 text-xs font-semibold gap-1"
                    >
                      <Layers className="size-3" />
                      المكونات
                    </Button>

                    <Button
                      variant="default"
                      size="sm"
                      onClick={async () => {
                        sound.click();
                        setIsCalculating(true);
                        try {
                          const res = await api.post<IngredientsNeeded>("/modules/restaurant/recipes/deplete", { items: [{ recipe_id: r.id, qty: 1 }] });
                          setNeeded({ ...res, dish: r.menu_item_name });
                        } catch (err: any) {
                          toast("error", err.message || "تعذر حساب المكونات");
                        } finally {
                          setIsCalculating(false);
                        }
                      }}
                      disabled={isCalculating}
                      className="h-8 text-xs font-bold gap-1"
                    >
                      <Scale className="size-3" />
                      احتياج وجبة
                    </Button>
                  </div>
                </Card>
              );
            })}
          </div>
        </div>
      )}

      {/* Tab 4: Food Waste & Spoilage Register (RES-08) */}
      {tab === "waste" && (
        <div className="flex flex-col gap-4">
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border/80 bg-card p-4">
            <div>
              <h3 className="font-bold text-sm text-foreground flex items-center gap-2">
                <Trash2 className="size-4 text-rose-500" />
                سجل الهادر والتالف
              </h3>
              <p className="mt-1 text-xs text-muted-foreground">
                ما تلف وسببه وتكلفته كما سُجّل. لا يُخصم من المخزون.
              </p>
            </div>

            <Button
              size="sm"
              onClick={() => {
                sound.click();
                setIsRecordingWaste(true);
              }}
              className="h-8 gap-1.5 text-xs font-bold bg-rose-600 hover:bg-rose-700 text-white"
            >
              <Trash2 className="size-3.5" />
              تسجيل هادر / تالف جديد
            </Button>
          </div>

          {wasteQuery.isError && <ErrorBox message={(wasteQuery.error as Error).message} onRetry={() => wasteQuery.refetch()} />}
          {wasteQuery.data?.count === 0 && <Nothing text="لم يُسجَّل هادر بعد." />}
          <div className={cn("rounded-xl border border-border/80 overflow-hidden bg-card", !wasteData.count && "hidden")}>
            <div className="overflow-x-auto">
              <table className="w-full text-right text-xs">
                <thead className="bg-muted/50 border-b border-border/60 text-muted-foreground font-semibold">
                  <tr>
                    <th className="p-3">الصنف التالف</th>
                    <th className="p-3">الكمية المسجلة</th>
                    <th className="p-3">التكلفة التقديرية</th>
                    <th className="p-3">سبب التلف</th>
                    <th className="p-3">المسؤول عن التسجيل</th>
                    <th className="p-3">ملاحظات</th>
                    <th className="p-3">التاريخ</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/50">
                  {wasteData.logs.map((w) => (
                    <tr key={w.id} className="hover:bg-muted/30">
                      <td className="p-3 font-bold text-foreground">{w.item_name}</td>
                      <td className="p-3 num font-semibold">
                        {w.qty} {w.unit}
                      </td>
                      <td className="p-3 num font-bold text-rose-600 dark:text-rose-400">
                        {money(w.estimated_cost)}
                      </td>
                      <td className="p-3">
                        <Badge
                          variant={
                            w.reason_code === "expired"
                              ? "destructive"
                              : w.reason_code === "spoiled"
                              ? "warning"
                              : "secondary"
                          }
                          className="text-[10px]"
                        >
                          {w.reason_label}
                        </Badge>
                      </td>
                      <td className="p-3 text-muted-foreground">{w.logged_by}</td>
                      <td className="p-3 text-muted-foreground text-[11px]">{w.notes || "—"}</td>
                      <td className="p-3 num text-muted-foreground">{w.created_at}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* Recipe BOM Detail Modal */}
      <Modal
        open={!!selectedRecipe}
        onClose={() => setSelectedRecipe(null)}
        title={selectedRecipe ? `مكونات طبق: ${selectedRecipe.menu_item_name}` : ""}
      >
        {selectedRecipe && (
          <div className="flex flex-col gap-4 text-xs">
            <div className="grid grid-cols-3 gap-2 rounded-xl bg-muted p-3 text-center">
              <div>
                <span className="text-[11px] text-muted-foreground">سعر البيع</span>
                <p className="num text-base font-bold text-foreground">{selectedRecipe.sale_price > 0 ? money(selectedRecipe.sale_price) : "—"}</p>
              </div>
              <div>
                <span className="text-[11px] text-muted-foreground">إجمالي تكلفة المكونات</span>
                <p className="num text-base font-bold text-amber-600 dark:text-amber-400">
                  {money(selectedRecipe.calculated_cost)}
                </p>
              </div>
              <div>
                <span className="text-[11px] text-muted-foreground">نسبة تكلفة الطعام</span>
                <p className="num text-base font-bold text-primary">{selectedRecipe.food_cost_pct === null ? "—" : `${selectedRecipe.food_cost_pct}%`}</p>
              </div>
            </div>

            <div className="rounded-xl border border-border/80 overflow-hidden">
              <table className="w-full text-right text-xs">
                <thead className="bg-muted/60 border-b border-border/60 text-muted-foreground font-semibold">
                  <tr>
                    <th className="p-2.5">المادة الأولية</th>
                    <th className="p-2.5">الكمية / وجبة</th>
                    <th className="p-2.5">هادر الطهي</th>
                    <th className="p-2.5">سعر الوحدة</th>
                    <th className="p-2.5">تكلفة الصنف</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/50">
                  {selectedRecipe.ingredients.map((ing) => (
                    <tr key={ing.id} className="hover:bg-muted/20">
                      <td className="p-2.5 font-semibold text-foreground">{ing.raw_item_name}</td>
                      <td className="p-2.5 num">
                        {ing.qty_per_portion} {ing.unit}
                      </td>
                      <td className="p-2.5 num text-amber-600 font-semibold">{ing.yield_loss_pct}%</td>
                      <td className="p-2.5 num">{money(ing.unit_cost)}</td>
                      <td className="p-2.5 num font-bold text-foreground">{money(ing.line_cost)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="rounded-lg bg-amber-500/10 border border-amber-500/30 p-2.5 text-amber-800 dark:text-amber-300 text-[11px] flex items-center gap-2">
              <AlertTriangle className="size-4 shrink-0" />
              <span>
                محطة التحضير: <strong>{selectedRecipe.station}</strong>. وقت التجهيز المتوقع: {selectedRecipe.prep_time_minutes} دقيقة.
              </span>
            </div>
          </div>
        )}
      </Modal>

      {/* What one meal needs */}
      <Modal open={!!needed} onClose={() => setNeeded(null)} title={needed ? `ما تحتاجه وجبة واحدة: ${needed.dish}` : ""}>
        {needed && (
          <div className="flex flex-col gap-4 text-xs">
            <p className="text-muted-foreground">
              تكلفة المكونات <strong className="text-foreground">{money(needed.total_depleted_cost)}</strong>. هذا حساب فقط، ولا يُخصم شيء من المخزون.
            </p>

            <div className="rounded-xl border border-border/80 overflow-hidden">
              <table className="w-full text-right text-xs">
                <thead className="bg-muted/60 border-b border-border/60 text-muted-foreground font-semibold">
                  <tr>
                    <th className="p-2.5">المكون الأولي</th>
                    <th className="p-2.5">الكمية المطلوبة</th>
                    <th className="p-2.5">التكلفة</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/50">
                  {needed.depleted_ingredients.map((item, i) => (
                    <tr key={i}>
                      <td className="p-2.5 font-semibold text-foreground">{item.raw_item_name}</td>
                      <td className="p-2.5 num font-bold text-primary">
                        {item.total_qty_depleted} {item.unit}
                      </td>
                      <td className="p-2.5 num font-bold text-amber-600 dark:text-amber-400">
                        {money(item.total_cost)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </Modal>

      <WasteDialog open={isRecordingWaste} onClose={() => setIsRecordingWaste(false)} />
    </div>
  );
}
