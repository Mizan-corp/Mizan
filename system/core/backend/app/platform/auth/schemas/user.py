import uuid
from datetime import datetime

from pydantic import AliasChoices, BaseModel, Field, field_validator

_VALID_ROLES = {"admin", "manager", "cashier", "storekeeper", "accountant", "doctor", "nurse", "receptionist", "lab_tech", "pharmacist"}


class UserCreate(BaseModel):
    username: str
    full_name: str
    role: str = "cashier"
    password: str
    # The branches they work in; left out, a shop with one branch gives that one.
    warehouse_ids: list[uuid.UUID] | None = Field(None, max_length=500)
    all_branches: bool = False
    is_manager: bool = False  # the «مدير» switch: takes money out of a safe, approves for others

    @field_validator("username", "full_name")
    @classmethod
    def trimmed(cls, v: str) -> str:
        return v.strip()

    @field_validator("role")
    @classmethod
    def validate_role(cls, v: str) -> str:
        if v not in _VALID_ROLES:
            raise ValueError(f"role must be one of: {', '.join(sorted(_VALID_ROLES))}")
        return v


class UserUpdate(BaseModel):
    full_name: str | None = Field(None, min_length=1, max_length=128)
    role: str | None = None
    is_manager: bool | None = None
    default_warehouse_id: uuid.UUID | None = None

    @field_validator("default_warehouse_id", mode="before")
    @classmethod
    def empty_is_none(cls, v):
        return None if v == "" else v

    @field_validator("role")
    @classmethod
    def validate_role(cls, v: str | None) -> str | None:
        if v is not None and v not in _VALID_ROLES:
            raise ValueError(f"role must be one of: {', '.join(sorted(_VALID_ROLES))}")
        return v


class SetUserWarehouses(BaseModel):
    warehouse_ids: list[uuid.UUID] = Field(default_factory=list, max_length=500)


class UserPasswordUpdate(BaseModel):
    current_password: str
    new_password: str


class PasswordReset(BaseModel):
    # The users screen sends new_password; older clients send password.
    password: str = Field(..., min_length=8, validation_alias=AliasChoices("password", "new_password"))


class UserAccess(BaseModel):
    """Whether they can sign in."""
    active: bool


class WorkIn(BaseModel):
    """Where someone works, as what, and what they may do: the whole of it, as it should be."""
    # What the page was showing when it was changed: refused if it isn't so any more.
    seen: str = Field(max_length=64)
    role_id: uuid.UUID
    permissions: list[str] = Field(max_length=1000)
    # The roles they can switch to, besides the one they work as.
    other_role_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    is_manager: bool
    position_id: uuid.UUID | None
    warehouse_ids: list[uuid.UUID] = Field(max_length=500)
    # «كل الفروع»: what they manage, they manage in every branch. Left out (a page opened before it was asked), it stays as it is.
    all_branches: bool | None = None


class PersonFile(BaseModel):
    """What a module keeps under someone's name, in its own words: `name` and `about`, or `none` when it keeps nothing. Its
    link opens for whoever has `permission`."""
    title: str
    title_en: str
    name: str | None
    about: str | None
    none: str
    none_en: str
    action: str
    action_en: str
    to: str
    permission: str


class WorkOut(BaseModel):
    seen: str
    # Whoever asks can't change it: this is the owner, or someone who can do more than they can.
    locked: bool
    # The role they work as, or the one it was made from when theirs differs from it.
    role_id: uuid.UUID | None
    # The code of the one they have: what is set for a role (a limit) is set for this.
    role_code: str | None
    permissions: list[str]
    other_role_ids: list[uuid.UUID]
    is_manager: bool
    position_id: uuid.UUID | None
    warehouse_ids: list[uuid.UUID]
    all_branches: bool
    # The shop has one place, so nobody is asked about «كل الفروع»: whoever manages, manages all of it.
    one_place: bool
    file: PersonFile | None = None


class UserOut(BaseModel):
    id: uuid.UUID
    username: str
    full_name: str
    role: str
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}
