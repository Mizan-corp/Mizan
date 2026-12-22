"""Request bodies for the Simple Studio build and its preview (ADR-017 D4)."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator, model_validator

from .kit import ROLES

HEX = r"^#[0-9A-Fa-f]{6}$"


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NameIn(_In):
    ar: str | None = Field(default=None, max_length=80)
    en: str | None = Field(default=None, max_length=80)


class LogoIn(_In):
    kind: Literal["upload", "name", "none"]
    url: str | None = Field(default=None, max_length=300)
    style: Literal["cairo", "plex-arabic", "exo"] | None = None

    @model_validator(mode="after")
    def _one_shape(self):
        if self.kind == "upload" and (not self.url or not self.url.startswith(("/", "https://")) or self.style):
            raise ValueError("an uploaded logo needs its url and no style")
        if self.kind == "name" and (not self.style or self.url):
            raise ValueError("a name logo needs its style and no url")
        if self.kind == "none" and (self.url or self.style):
            raise ValueError("no logo carries no url or style")
        return self


class ColorsIn(_In):
    primary: str = Field(pattern=HEX)
    dark: str = Field(pattern=HEX)
    background: str | None = Field(default=None, pattern=HEX)
    card: str | None = Field(default=None, pattern=HEX)
    foreground: str | None = Field(default=None, pattern=HEX)


class SellsIn(_In):
    products: StrictBool
    services: StrictBool
    track: StrictBool
    accounts: StrictBool


class ProductsIn(_In):
    # all_active: the products active now, as an explicit list (a v4 snapshot, never future ones).
    # none: which products are on the site stays as it is; the display choices are still recorded.
    selection: Literal["all_active", "none"]
    show_prices: StrictBool
    show_images: StrictBool
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    consent_version: str = Field(max_length=120)
    wording: str = Field(max_length=120)


class ServicesIn(_In):
    selection: Literal["all_active", "none"]
    show_description: StrictBool
    show_starting_price: StrictBool
    consent_version: str = Field(max_length=120)


class BuildIn(_In):
    state_token: str = Field(pattern=r"^[0-9a-f]{64}$")
    name: NameIn
    whatsapp: str | None = Field(default=None, max_length=32, pattern=r"^\+?[0-9][0-9 ()-]{5,31}$")
    logo: LogoIn
    colors: ColorsIn
    languages: list[Literal["ar", "en"]] = Field(min_length=1, max_length=2)
    activity: str = Field(pattern=r"^[a-z][a-z0-9_]{0,31}$")
    sells: SellsIn
    products: ProductsIn | None = None
    services: ServicesIn | None = None
    existing: Literal["keep"] = "keep"
    # Owner pages (by slug) to replace with the kit's page, and "chrome" for header, footer
    # and colours the owner made: the old draft is snapshotted, the live site is untouched.
    replace: list[Literal[ROLES + ("chrome",)]] = Field(default_factory=list, max_length=len(ROLES) + 1)

    @field_validator("languages", "replace")
    @classmethod
    def _unique(cls, value):
        if len(set(value)) != len(value):
            raise ValueError("each entry once")
        return value


class PublishIn(_In):
    """One press of «انشر» (ADR-017 D5). `audience_version` is the connected-data audience
    wording the button showed: publishing is the approval. `state_token` is the one the
    checklist was computed from."""
    audience_version: str = Field(max_length=120)
    state_token: str = Field(pattern=r"^[0-9a-f]{64}$")
