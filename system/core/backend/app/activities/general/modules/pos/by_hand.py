"""Which rows of a drawer are cancelled as drawer rows: the ones somebody typed into it, and nothing else.

Money that is also recorded somewhere else (an invoice, a safe, a payment taken before there is a bill) has another side. A
row cancelled by itself would leave that side as it was, so it is undone where it was made.

The rule says what may be cancelled. A type of row, or a link to something else, that is added later is refused until it is
allowed here."""
from app.activities.general.modules.pos.models import DrawerTxType, ManualDrawerTxType

TYPED = frozenset(ManualDrawerTxType)
SALES = frozenset({DrawerTxType.sale.name, DrawerTxType.return_.name})  # as the table has them: «return_»
# What typing a row fills (service.add_transaction), and what delete_drawer_transaction reads with it. Its wallet, when it has
# one, is put right in the same step.
FILLED = frozenset({
    "id", "tenant_id", "shift_id", "type", "amount", "note", "category_id", "payment_method", "wallet_id", "created_by", "created_at",
    "cancelled_at", "cancelled_by", "is_demo", "shift_status", "warehouse_id"})

OF_A_SALE = "هذه العملية تخص فاتورة — ألغِ الفاتورة أو سجّل مرتجعاً بدلاً من حذفها"
BEFORE_A_BILL = "دي فلوس مدفوعة قبل الفاتورة. صحّحها أو ردّها من الشغل اللي اتدفعت عليه، مش من هنا"
TO_A_SAFE = ("الفلوس دي اتسلمت للخزنة ودخلت رصيدها، فمش بتتلغي من الدرج. لو لازم ترجع: مدير معاه صلاحية المالية يعمل «سحب» من الخزنة، "
             "وبعده تتسجّل في الدرج «إيداع» بنفس المبلغ، من فلوس المحل")
BACK_TO_A_CUSTOMER = "الفلوس دي رجعت لعميل من كشف حسابه، ودينه رجع عليه. لو رجّعها للدرج، سجّلها دفعة جديدة منه"
ELSEWHERE = "الحركة دي مرتبطة بحاجة تانية اتسجّلت معاها، فمش بتتلغي من الدرج. صحّحها من المكان اللي اتسجّلت منه"


def undone_elsewhere(row: dict) -> str | None:
    """Where to undo a row that isn't cancelled from the drawer; None when it is.

    A customer's payment into the drawer is cancelled from it too: contacts gives him his debt back in the same step."""
    kind = str(row["type"])
    links = {name for name, value in row.items() if value is not None} - FILLED
    if kind in SALES or "ref_id" in links:
        return OF_A_SALE
    if "held_payment_id" in links:
        return BEFORE_A_BILL
    if kind == "revenue_delivery":
        return TO_A_SAFE
    if kind == "withdrawal" and links == {"customer_payment_id"}:
        return BACK_TO_A_CUSTOMER
    if kind in TYPED and (not links or (kind == "deposit" and links == {"customer_payment_id"})):
        return None
    return ELSEWHERE
