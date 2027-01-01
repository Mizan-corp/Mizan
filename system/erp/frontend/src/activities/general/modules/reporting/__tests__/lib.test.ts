import { describe, expect, it } from "vitest";
import type { AgingSide, CashFlowReport, ProfitReport } from "../api";
import { agingRows, bucketShare, cashFlowRows, costCard, flowLabel, monthToDate, periodCell, periodName, profitRows } from "../lib";

const profit: ProfitReport = {
  from_date: "2026-05-01", to_date: "2026-05-31", source: "operations", ledger_start: null, total_revenue: "580.00", total_returns: "100.00",
  net_revenue: "480.00", total_cogs: "300.00", gross_profit: "180.00", total_expenses: "90.00", other_income: "0.00", net_profit: "90.00",
  gross_margin: 37.5, net_margin: 18.8, expenses_detail: [{ note: "إيجار", amount: "50.00" }, { note: "شاي", amount: "40.00" }],
};

describe("the periodic ledger's periods", () => {
  it.each([
    ["2026-12", "ديسمبر 2026", "2026-12"], ["2026", "2026", "2026"], ["2026-12-19", "19 إلى 25 ديسمبر 2026", "2026-12-19 – 2026-12-25"],
    ["2026-11-28", "28 نوفمبر إلى 4 ديسمبر 2026", "2026-11-28 – 2026-12-04"], ["2026-12-26", "26 ديسمبر 2026 إلى 1 يناير 2027", "2026-12-26 – 2027-01-01"],
  ])("%s is %s", (period, says, cell) => { expect(periodName(period, false).replace(/[\u2066-\u2069]/g, "")).toBe(says); expect(periodCell(period)).toBe(cell); });
});

describe("profitRows", () => {
  it("lays the profit out as an income statement, costs negative", () => {
    const rows = profitRows(profit);
    expect(rows.map((r) => [r.label, r.amount])).toEqual([
      ["المبيعات (بدون الضريبة)", "580.00"], ["مرتجعات المبيعات", "-100.00"], ["صافي المبيعات", "480.00"],
      ["تكلفة البضاعة المباعة", "-300.00"], ["مجمل الربح", "180.00"], ["إيجار", "-50.00"], ["شاي", "-40.00"], ["صافي الربح", "90.00"],
    ]);
    expect(profitRows({ ...profit, net_profit: "-5.00" }).at(-1)?.label).toBe("صافي الخسارة");
  });
  it("says under the gross profit how much of it has no cost", () => {
    const rows = profitRows({ ...profit, uncosted: { sales: "120.00", products: 2, without_cost: 2, product_ids: [] } });
    expect(rows[5]).toEqual({ label: "منه مبيعات من غير تكلفة", amount: "120.00", kind: "line" });
    expect(profitRows({ ...profit, uncosted: { sales: "0.00", products: 0, without_cost: 0, product_ids: [] } })).toEqual(profitRows(profit));
  });
});

describe("profitRows with a cost that came after its month was closed", () => {
  it("has it on a line of its own under the cost of the rest, and the two are the whole cost", () => {
    const rows = profitRows({ ...profit, late_cost: { amount: "120.00", months: [{ month: "2026-02", amount: "120.00" }] } });
    expect(rows.slice(3, 6)).toEqual([
      { label: "تكلفة البضاعة المباعة", amount: "-180.00", kind: "line" },
      { label: "تكلفة بضاعة اتباعت في شهور مقفولة", amount: "-120.00", kind: "line", opens: "late_cost" },
      { label: "مجمل الربح", amount: "180.00", kind: "result" },
    ]);
    expect(profitRows({ ...profit, late_cost: null })).toEqual(profitRows(profit));
  });
});

describe("profitRows with what the stock lost", () => {
  it("opens the movements of each line, and keeps what counts found apart from the other income", () => {
    const rows = profitRows({ ...profit, other_income: "35.00", stock_surplus: { amount: "20.00", without_cost: 0 },
      expenses_detail: [{ note: "عجز وتلف المخزون", note_en: "Inventory shortage and damage", amount: "50.00", opens: "loss", without_cost: 2 }, { note: "شاي", amount: "40.00", opens: null, without_cost: 0 }] }).slice(5, -1);
    expect(rows).toEqual([
      { label: "عجز وتلف المخزون", amount: "-50.00", kind: "line", opens: "loss", without_cost: 2 }, { label: "شاي", amount: "-40.00", kind: "line" },
      { label: "بضاعة زادت عن المسجل", amount: "20.00", kind: "line", opens: "surplus", without_cost: 0 }, { label: "إيرادات أخرى", amount: "15.00", kind: "line" },
    ]);
  });
});

describe("costCard", () => {
  it("names the losses and what came in besides the sales, so gross less the card is the net", () => {
    const loss = (amount: string) => [{ note: "عجز الورديات", amount, opens: "shift_shortage" as const, without_cost: 0 }];
    expect(costCard(profit)).toEqual({ losses: false, besides: [] });
    expect(costCard({ ...profit, expenses_detail: loss("0.00") }).losses).toBe(false);
    expect(costCard({ ...profit, other_income: "35.00", stock_surplus: { amount: "20.00", without_cost: 0 }, expenses_detail: loss("50.00") })).toEqual({
      losses: true, besides: [{ text: "وزيادة في المخزون: {amount}", amount: "20.00" }, { text: "وإيرادات أخرى: {amount}", amount: "15.00" }],
    });
  });
});

describe("cashFlowRows", () => {
  const cf: CashFlowReport = {
    from_date: "", to_date: "", source: "ledger", ledger_start: "2026-01-01", total_in: "680.00", total_out: "110.00", net_cash_flow: "570.00",
    opening_balance: "1000.00", closing_balance: "1570.00", accounts: [],
    lines: [{ key: "sale", in: "680.00", out: "0.00", net: "680.00" }, { key: "drawer_tx", in: "0.00", out: "110.00", net: "-110.00" }],
  };
  it("labels each line and adds the totals and balances", () => {
    expect(cashFlowRows(cf)).toEqual([
      ["رصيد النقدية أول المدة", null, null, 1000], ["مبيعات محصلة", 680, 0, 680], ["حركات الأدراج اليدوية", 0, 110, -110],
      ["الإجمالي", 680, 110, 570], ["رصيد النقدية آخر المدة", null, null, 1570],
    ]);
    expect(cashFlowRows({ ...cf, opening_balance: null, closing_balance: null })).toHaveLength(3);
  });
  it("falls back to the ledger's source labels, then the key", () => {
    expect(flowLabel("held_payment")).toBe("مبالغ مدفوعة قبل الفاتورة");
    expect(flowLabel("clinic_invoice")).toBe("فاتورة عيادة");
    expect(flowLabel("something_new")).toBe("something_new");
  });
});

describe("aging", () => {
  const side: AgingSide = {
    count: 1, items: [{ id: "c", name: "عميل", total_debt: "300.00", buckets: { "0-30": "200.00", "30-60": "100.00", "60-90": "0.00", "90+": "0.00" } }],
    totals: { "0-30": "200.00", "30-60": "100.00", "60-90": "0.00", "90+": "0.00", total: "300.00" },
  };
  it("exports a row per party and the totals", () => {
    expect(agingRows(side)).toEqual([["عميل", 200, 100, 0, 0, 300], ["الإجمالي", 200, 100, 0, 0, 300]]);
  });
  it("gives each bucket's share", () => {
    expect(bucketShare(side, "0-30")).toBe(66.7);
    expect(bucketShare({ ...side, totals: { ...side.totals, total: "0.00" } }, "0-30")).toBe(0);
  });
});

describe("monthToDate", () => {
  it("runs from the first of the month to today in Egypt", () => {
    expect(monthToDate(new Date("2026-03-31T22:30:00Z"))).toEqual({ from: "2026-04-01", to: "2026-04-01" });
  });
});
