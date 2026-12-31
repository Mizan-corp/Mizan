"""What turning a part of HR on or off does, and how it works with those that are on (framework/shape.py)."""
from collections.abc import Callable

from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.hr.services.attendance_feature import turning


async def says(db: AsyncSession, part: str, on: bool) -> tuple[str, str] | None:
    return await turning(db, not on) if part == "attendance" else None


def area_line(on: Callable[[str], bool]) -> tuple[str, str]:
    pay = ("المرتب بالحضور", "Paid by attendance") if on("attendance") else ("المرتب كامل كل شهر", "The full salary every month")
    more = ("، ومعاه السلف", ", with advances") if on("advances") else ("", "")
    return f"{pay[0]}{more[0]}.", f"{pay[1]}{more[1]}."
