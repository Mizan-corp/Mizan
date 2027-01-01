from __future__ import annotations

import uuid
from datetime import date as date_type
from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

# A payroll month, "YYYY-MM" (query parameters use the same pattern).
MONTH_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"
Month = Annotated[str, StringConstraints(pattern=MONTH_PATTERN)]
# "HH:MM" or "HH:MM:SS", 24-hour.
TIME_PATTERN = r"^([01]\d|2[0-3]):[0-5]\d(:[0-5]\d)?$"
ClockTime = Annotated[str, StringConstraints(pattern=TIME_PATTERN)]
Money = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]


class EmployeeCreate(BaseModel):
    """Schema for creating an HR employee (hr_employees table)."""
    emp_code: str | None = Field(None, max_length=32)
    user_id: uuid.UUID | None = None
    name: str = Field(..., min_length=1, max_length=128)
    position: str | None = Field(None, max_length=64)
    monthly_salary: Money = Decimal("0")
    shift_schedule: str | None = Field(None, max_length=64)
    shift_id: str | None = Field(None, max_length=32)
    hire_date: date_type | None = None
    ignore_lateness: bool = False
    max_lateness_before_overtime_cancellation: int | None = Field(None, ge=0, le=1440)  # None: lateness cancels no overtime
    branch_id: uuid.UUID | None = None


class EmployeeUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=128)
    user_id: uuid.UUID | None = None
    position: str | None = Field(None, max_length=64)
    monthly_salary: Money | None = None
    shift_schedule: str | None = Field(None, max_length=64)
    shift_id: str | None = Field(None, max_length=32)
    hire_date: date_type | None = None
    # The last day worked, of a stopped employee (services/employees.py).
    left_on: date_type | None = None
    is_active: bool | None = None
    ignore_lateness: bool | None = None
    max_lateness_before_overtime_cancellation: int | None = Field(None, ge=0, le=1440)
    # The branch they work in (null: none), and the day they moved to it: today when not sent (services/employee_branches.py).
    branch_id: uuid.UUID | None = None
    branch_from: date_type | None = None


class Said(BaseModel):
    ar: str
    en: str


class TurningOut(BaseModel):
    """`records`: whether the shop records attendance now (null: it never said). `then`: what changing that does to its months."""
    records: bool | None
    then: Said | None


class AttendanceCreate(BaseModel):
    """A day of attendance saved by hand: it is marked edited (by whom, why), and a later CSV
    import doesn't overwrite it."""
    employee_id: uuid.UUID
    work_date: date_type
    check_in: ClockTime | None = None
    check_out: ClockTime | None = None
    status: Literal["present", "absent", "leave", "mission", "excuse"] = "present"
    notes: str | None = Field(None, max_length=1000)
    edit_reason: str | None = Field(None, max_length=500)
    excuse_no_late: bool = False
    excuse_no_early: bool = False
    excuse_allow_overtime: bool = False
    shift_override: str | None = Field(None, max_length=32)


class AttendanceDay(BaseModel):
    """A recorded day. `branch`: the one they were in then, in a shop with several; `own`: the reader's, whose days somebody else changes."""
    id: uuid.UUID
    employee_id: uuid.UUID
    emp_name: str
    work_date: date_type
    check_in: datetime | None
    check_out: datetime | None
    status: str
    edited: bool | None
    edit_reason: str | None
    notes: str | None
    shift_override: str | None
    excuse_no_late: bool | None
    excuse_no_early: bool | None
    excuse_allow_overtime: bool | None
    branch: str | None
    own: bool


class AttendanceDays(BaseModel):
    """`closed`: the month's salaries are approved, so its days are only read."""
    items: list[AttendanceDay]
    total: int
    page: int
    page_size: int
    closed: bool


class AttendancePerson(BaseModel):
    """Somebody whose attendance the reader records: who they are and their shift, never their pay. `own`: the reader."""
    id: uuid.UUID
    name: str
    emp_code: str | None
    position: str | None
    shift_name: str | None
    shift_start: str | None
    shift_end: str | None
    shift_schedule: str | None
    own: bool


class ShiftHours(BaseModel):
    id: str
    name: str
    start_time: str
    end_time: str


class AttendanceChoices(BaseModel):
    people: list[AttendancePerson]
    shifts: list[ShiftHours]


class AttendanceImported(BaseModel):
    """What an attendance file does, or did (`saved`): days added, changed and left out, and why. `kept`: the days it says otherwise
    of, which stay as they are recorded until a person changes them. `not_yours`: the days a branch's manager doesn't bring in, counted
    without a name."""
    saved: bool
    added: int
    updated: int
    skipped: int
    total: int
    errors: list[str]
    kept: list[str]
    not_yours: list[str] = []


class PayrollCalculate(BaseModel):
    month: Month
    employee_id: uuid.UUID | None = None


class PayrollUpdate(BaseModel):
    """A payroll entry's manual adjustments (while its month is draft or in review). The status is
    the month's, never set by hand."""
    model_config = ConfigDict(extra="forbid")

    bonus: Money = Decimal("0")
    deductions: Money = Decimal("0")
    drawer_variance: Annotated[Decimal, Field(ge=-10**9, le=10**9, max_digits=12, decimal_places=2)] = Decimal("0")
    notes: str | None = Field(None, max_length=1000)
    # The note was written now, where the screen says it is printed on the payslip. An older app doesn't say it.
    notes_on_slip: bool = False


class HrRecordType(str, Enum):
    """An HR money record: an advance is cash paid now and deducted from the salary; a deduction
    lowers the salary, a bonus raises it (no cash moves for either)."""
    advance = "سلفة"
    deduction = "خصم"
    bonus = "مكافأة"


class AdvanceCreate(BaseModel):
    employee_id: uuid.UUID
    amount: Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]
    date: date_type | None = None
    note: str | None = Field(None, max_length=1000)
    record_type: HrRecordType = HrRecordType.advance
    # An advance is paid out now: from a safe (or bank account) or a wallet.
    safe_id: uuid.UUID | None = None
    wallet_id: uuid.UUID | None = None
    client_id: uuid.UUID | None = None  # or the Idempotency-Key header


class AdvanceCancel(BaseModel):
    reason: str | None = Field(None, max_length=500)


class EarlierRecord(BaseModel):
    """What the month being prepared does with a record from an earlier one."""
    state: Literal["collect", "left_out", "settled"]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""

    @model_validator(mode="after")
    def _says_why(self):
        if self.state != "collect" and not self.reason:
            raise ValueError("اكتب السبب")
        return self


class AccountOut(BaseModel):
    """A Mizan account an employee may be linked to. `active`: it can sign in; `employee_id`: the working employee it is
    linked to already."""
    id: uuid.UUID
    name: str
    username: str
    active: bool
    employee_id: uuid.UUID | None


class BranchOut(BaseModel):
    id: uuid.UUID
    name: str


class AccountsOut(BaseModel):
    """What an employee's form chooses from. `branches`: none in a shop of one place, which isn't asked."""
    items: list[AccountOut]
    branches: list[BranchOut]
    counts_from: date_type  # an account linked today: its shifts from this day on (services/shortages.py)


class ShortageDecision(BaseModel):
    """`amount`: how much of the shift's shortage is deducted, 0 for nothing. `shortage`: what it was on the screen."""
    amount: Money
    shortage: Money


class ShortageDecided(BaseModel):
    shift_id: uuid.UUID
    deducted: Decimal


class EarlierRecordDecided(BaseModel):
    id: uuid.UUID
    state: Literal["collect", "left_out", "settled"]


class PayrollPay(BaseModel):
    """Where the month's salaries are paid from."""
    safe_id: uuid.UUID | None = None
    wallet_id: uuid.UUID | None = None


class ShiftCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    start_time: ClockTime
    end_time: ClockTime
    description: str = Field("", max_length=1000)


class ShiftUpdate(BaseModel):
    """Only the fields sent change; a stopped shift is not offered for new employees."""
    name: str | None = Field(None, min_length=1, max_length=128)
    start_time: ClockTime | None = None
    end_time: ClockTime | None = None
    description: str | None = Field(None, max_length=1000)
    is_active: bool | None = None


class HRSettingsValues(BaseModel):
    """The payroll engine's settings. Anything else is refused (a bad value used to break every
    payroll run)."""
    model_config = ConfigDict(extra="forbid")

    # False: the shop doesn't record attendance and salaries are paid whole; null: it hasn't said.
    records_attendance: bool | None = None
    days_in_month: int | None = Field(None, ge=1, le=31)
    grace_period_minutes: int | None = Field(None, ge=0, le=240)
    late_penalty_multiplier: Decimal | None = Field(None, ge=0, le=10)
    missing_checkout_penalty_hours: Decimal | None = Field(None, ge=0, le=24)
    apply_missing_checkout_penalty: bool | None = None
    overtime_enabled: bool | None = None
    weekend_paid: bool | None = None
    # What used to be fixed (HR-12); the defaults are those values (services/payroll_engine.SETTINGS).
    weekend_day: int | None = Field(None, ge=0, le=6)  # Monday 0 … Sunday 6; Friday 4
    day_start_hour: int | None = Field(None, ge=0, le=12)
    paid_leave_days: int | None = Field(None, ge=0, le=31)
    default_shift_start_hour: ClockTime | None = None
    default_shift_end_hour: ClockTime | None = None


class HRSettingsUpdate(BaseModel):
    settings: HRSettingsValues = Field(default_factory=HRSettingsValues)
