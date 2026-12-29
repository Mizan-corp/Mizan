"""Strict internal input, no inferred currency or final-price semantics."""
from decimal import Decimal
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from app.framework.manifest import PAGE_ICONS

class OfferingCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=256)
    name_en: str = Field(default="", max_length=256)
    description: str = Field(default="", max_length=5000)
    # The English page's description (E1-06); "" means it shows `description`.
    description_en: str = Field(default="", max_length=5000)
    starting_amount: Decimal = Field(default=Decimal(0), ge=0, max_digits=14, decimal_places=2, allow_inf_nan=False)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    price_kind: Literal["starting_at", "fixed", "quote"] = "starting_at"
    icon: str = ""

    @field_validator("currency")
    @classmethod
    def currency_supported(cls, value):
        # Explicit supported ISO subset, extend deliberately with UI/formatting coverage.
        if value not in {"EGP", "USD", "EUR", "GBP", "SAR", "AED", "QAR"}:
            raise ValueError("unsupported currency")
        return value

    @field_validator("icon")
    @classmethod
    def icon_of_the_site(cls, value):
        if value and value not in PAGE_ICONS:
            raise ValueError("unknown icon")
        return value

    @model_validator(mode="after")
    def no_amount_before_the_look(self):
        if self.price_kind == "quote":
            self.starting_amount = Decimal(0)
        return self

class OfferingArchive(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    is_active: bool


class OfferingUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid',strict=True)
    expected: OfferingCreate
    values: OfferingCreate


class EnquiryStatus(BaseModel):
    """Target status for a website enquiry: contacted or closed, nothing else."""
    model_config = ConfigDict(extra="forbid")
    status: Literal["contacted", "closed"]
