"""The temporary number on the receipt of a sale made without a connection: the first of its local_id, as
«T-4F2A-91C7». The sale keeps its local_id, so either number finds it. The till writes the same one
(the frontend's pos/temporaryReceipt.ts)."""
import re
import uuid

_TYPED = re.compile(r"(?:T-?)?([0-9A-F]{4})-?([0-9A-F]{4})", re.IGNORECASE)


def temporary_number(local_id: uuid.UUID) -> str:
    first = local_id.hex[:8].upper()
    return f"T-{first[:4]}-{first[4:]}"


def temporary(typed: str) -> tuple[uuid.UUID, uuid.UUID] | None:
    """The first and last local_id with the temporary number typed; None when it isn't one."""
    found = _TYPED.fullmatch(typed.strip())
    first = found and found[1] + found[2]
    return (uuid.UUID(first + "0" * 24), uuid.UUID(first + "f" * 24)) if first else None
