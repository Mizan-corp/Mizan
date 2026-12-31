"""What an import's routes answer (ADR-019), the same for every kind of record.

A key an answer doesn't have stays out of it (`response_model_exclude_unset`): `batch_id` only when
something was imported, `movements_reversed` only where there is stock."""
from typing import Literal

from pydantic import BaseModel, ConfigDict


class Message(BaseModel):
    message: str
    message_en: str


class Issue(Message):
    line: int
    kind: Literal["error", "warning"]


class Label(BaseModel):
    key: str
    label: str
    label_en: str


class ColumnOut(Label):
    required: bool
    help: str
    help_en: str


class Choice(BaseModel):
    value: str
    label: str
    label_en: str


class OptionOut(Label):
    type: Literal["choice", "bool"]
    default: bool | str
    choices: list[Choice] | None
    help: str
    help_en: str


class Limits(BaseModel):
    rows: int
    bytes: int


class NumberExample(BaseModel):
    """A number of the file as written, and what it is with each mark opening the decimals."""
    line: int
    text: str
    dot: str
    comma: str


class NumberQuestion(Label):
    """A column whose numbers can be read two ways ("1,500": 1500 or 1.5). The person says which mark opens the
    decimals, for the whole column; until then nothing is imported."""
    count: int
    examples: list[NumberExample]
    answer: Literal["dot", "comma"] | None


class SameName(BaseModel):
    """A row known only by its name, which is there already or is in the file again. The person can say it is a new
    record: `as_new` in the settings, {line: seen}, which holds only while `seen` records have the name."""
    line: int
    name: str
    seen: int
    unclear: bool  # which record it is can't be told: left out until the person says
    as_new: bool


class SampleRow(BaseModel):
    """`values` has the fields named by `preview_columns`."""
    line: int
    action: Literal["create", "update", "skip"]
    values: dict[str, str | None]


class PreviewCounts(BaseModel):
    rows: int
    create: int
    update: int
    skip: int
    errors: int
    warnings: int


class RunCounts(BaseModel):
    """What was done, or, when nothing was imported, what would have been (`create`, `update`, `skip`)."""
    rows: int
    errors: int
    warnings: int
    created: int = 0
    updated: int = 0
    skipped: int = 0
    create: int = 0
    update: int = 0
    skip: int = 0


class _File(BaseModel):
    entity: str
    file_name: str
    sheet: str | None
    headers: list[str]
    columns: list[ColumnOut]
    mapping: dict[str, int | None]
    options: dict[str, bool | int | float | str | None]  # the person's choices, and what the importer worked out from them
    option_defs: list[OptionOut]
    limits: Limits
    problems: list[Message]
    numbers: list[NumberQuestion]
    same_names: list[SameName] = []
    preview_columns: list[Label]
    issues: list[Issue]
    error_file: str | None  # base64 .xlsx of the rows to fix


class Preview(_File):
    counts: PreviewCounts
    sample: list[SampleRow]
    notes: list[Message]


class Result(_File):
    committed: bool
    mode: Literal["all", "valid"]
    counts: RunCounts
    notes: list[Message] = []
    batch_id: str | None = None


class BatchCounts(BaseModel):
    """As they were kept with the import."""
    model_config = ConfigDict(extra="allow")
    created: int = 0
    updated: int = 0
    skipped: int = 0
    errors: int = 0


class Batch(BaseModel):
    id: str
    entity: str
    file_name: str | None
    mode: str | None
    counts: BatchCounts
    status: Literal["done", "undone"]
    created_at: str | None
    created_by_name: str | None
    undone_at: str | None
    undone_by_name: str | None
    can_undo: bool
    reasons: list[Message]


class Undone(Batch):
    """`kept`: what couldn't be put back, and why."""
    removed: int = 0
    restored: int = 0
    stopped: int = 0
    movements_reversed: int = 0
    balances_reversed: int = 0
    kept: list[Message] = []


class Job(BaseModel):
    """An import, or undoing one, that carries on after its press was answered. `done` of `total`: rows of an import, steps
    of an undo. `result` or `undone` once `done`; `error` when it `stopped`, with nothing saved."""
    id: str
    kind: Literal["import", "undo"]
    status: Literal["waiting", "running", "done", "stopped"]
    file_name: str | None
    created_at: str
    created_by_name: str | None
    done: int
    total: int
    result: Result | None
    undone: Undone | None
    error: Message | None


class CurrentJob(BaseModel):
    job: Job | None
