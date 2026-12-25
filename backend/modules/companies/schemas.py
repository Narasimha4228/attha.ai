from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, HttpUrl, StringConstraints


ShortText = Annotated[str, StringConstraints(min_length=2, max_length=160)]
OptionalText = Annotated[str, StringConstraints(max_length=500)]
ProfileMap = dict[
    Annotated[str, StringConstraints(min_length=1, max_length=80)],
    Annotated[str, StringConstraints(max_length=4000)],
]


class CompanyVerificationUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    verification_status: Literal["verified", "pending_verification", "rejected"]


class CompanyCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    company_name: ShortText
    registered_name: OptionalText | None = None
    company_type: ShortText
    industry: ShortText
    sector: ShortText
    gst_number: Annotated[str, StringConstraints(max_length=20)] | None = None
    cin_number: Annotated[str, StringConstraints(max_length=30)] | None = None
    email: EmailStr
    mobile: Annotated[str, StringConstraints(pattern=r"^\+?\d{10,15}$", max_length=16)]
    website: HttpUrl | None = None
    state: ShortText
    district: ShortText
    city: ShortText
    address: Annotated[str, StringConstraints(min_length=2, max_length=300)]
    pincode: Annotated[str, StringConstraints(pattern=r"^\d{6}$")]
    description: OptionalText | None = None
    establishment_year: int | None = Field(default=None, ge=1800, le=2100)
    manufacturing_processes: list[Annotated[str, StringConstraints(min_length=2, max_length=100)]] = Field(default_factory=list, max_length=100)
    machinery_capabilities: list[Annotated[str, StringConstraints(min_length=2, max_length=100)]] = Field(default_factory=list, max_length=100)
    production_capacity: float | None = Field(default=None, ge=0)
    registration_profile: dict[str, str | int | float | bool | None] = Field(default_factory=dict, max_length=150)


class CompanyUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    company_name: ShortText | None = None
    registered_name: OptionalText | None = None
    company_type: ShortText | None = None
    industry: ShortText | None = None
    sector: ShortText | None = None
    gst_number: Annotated[str, StringConstraints(max_length=20)] | None = None
    cin_number: Annotated[str, StringConstraints(max_length=30)] | None = None
    email: EmailStr | None = None
    mobile: Annotated[str, StringConstraints(pattern=r"^\+?\d{10,15}$", max_length=16)] | None = None
    website: HttpUrl | None = None
    state: ShortText | None = None
    district: ShortText | None = None
    city: ShortText | None = None
    address: Annotated[str, StringConstraints(min_length=2, max_length=300)] | None = None
    pincode: Annotated[str, StringConstraints(pattern=r"^\d{6}$")] | None = None
    description: OptionalText | None = None
    establishment_year: int | None = Field(default=None, ge=1800, le=2100)
    manufacturing_processes: list[str] | None = Field(default=None, max_length=100)
    machinery_capabilities: list[str] | None = Field(default=None, max_length=100)
    production_capacity: float | None = Field(default=None, ge=0)
    registration_profile: dict[str, str | int | float | bool | None] | None = Field(default=None, max_length=150)


class CompanyMemberInput(BaseModel):
    email: EmailStr


class CompanySearchQuery(BaseModel):
    name: Annotated[str, StringConstraints(max_length=100)] | None = None
    industry: Annotated[str, StringConstraints(max_length=100)] | None = None
    sector: Annotated[str, StringConstraints(max_length=100)] | None = None
    company_type: Annotated[str, StringConstraints(max_length=100)] | None = None
    state: Annotated[str, StringConstraints(max_length=100)] | None = None
    district: Annotated[str, StringConstraints(max_length=100)] | None = None
    city: Annotated[str, StringConstraints(max_length=100)] | None = None
    verification_status: Literal["verified", "pending_verification", "rejected"] | None = None
    manufacturing_process: Annotated[str, StringConstraints(max_length=100)] | None = None
    machinery_capability: Annotated[str, StringConstraints(max_length=100)] | None = None
    min_capacity: float | None = Field(default=None, ge=0)
    max_capacity: float | None = Field(default=None, ge=0)
    page: int = Field(default=1, ge=1)
    limit: int = Field(default=10, ge=1, le=100)
    sort_by: Literal["company_name", "registered_at"] = "company_name"
    sort_order: Literal["asc", "desc"] = "asc"
