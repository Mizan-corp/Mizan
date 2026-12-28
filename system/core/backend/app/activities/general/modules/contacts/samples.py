"""Contacts: the sample customers and suppliers, for framework/samples.py."""
from app.framework.samples import Samples, Table

SAMPLES = Samples(tables=(
    Table("customers", column="customer_id", flagged=True, system=("balance",), headline=True),
    Table("suppliers", column="supplier_id", flagged=True, system=("balance",)),
))
