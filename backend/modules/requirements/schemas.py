from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class RequirementCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    title: Annotated[str, StringConstraints(min_length=4, max_length=120)]
    industry: Annotated[str, StringConstraints(min_length=2, max_length=80)]
    process: Annotated[str, StringConstraints(min_length=2, max_length=100)]
    quantity: int = Field(gt=0)
    targetDate: datetime | None = None
    description: Annotated[str, StringConstraints(min_length=20, max_length=4000)]
    material: Annotated[str, StringConstraints(max_length=120)] | None = None
    location_state: Annotated[str, StringConstraints(max_length=100)] | None = None
    budget_paise: int | None = Field(default=None, ge=0)
    required_certifications: list[str] = Field(default_factory=list, max_length=20)
    required_machinery: list[str] = Field(default_factory=list, max_length=20)


class RequirementUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    title: Annotated[str, StringConstraints(min_length=4, max_length=120)] | None = None
    industry: Annotated[str, StringConstraints(min_length=2, max_length=80)] | None = None
    process: Annotated[str, StringConstraints(min_length=2, max_length=100)] | None = None
    quantity: int | None = Field(default=None, gt=0)
    targetDate: datetime | None = None
    description: Annotated[str, StringConstraints(min_length=20, max_length=4000)] | None = None
    material: Annotated[str, StringConstraints(max_length=120)] | None = None
    location_state: Annotated[str, StringConstraints(max_length=100)] | None = None
    budget_paise: int | None = Field(default=None, ge=0)
    required_certifications: list[str] | None = Field(default=None, max_length=20)
    required_machinery: list[str] | None = Field(default=None, max_length=20)


class RequirementDocumentInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    file_name: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    document_type: Annotated[str, StringConstraints(max_length=60)] = "drawing"
    revision: Annotated[str, StringConstraints(max_length=20)] = "A"
    vault_object_id: Annotated[str, StringConstraints(max_length=100)] | None = None
    checksum_sha256: Annotated[str, StringConstraints(max_length=64)] | None = None


class BomItemInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    part_number: Annotated[str, StringConstraints(min_length=1, max_length=80)]
    description: Annotated[str, StringConstraints(min_length=2, max_length=300)]
    material: Annotated[str, StringConstraints(max_length=100)] = ""
    quantity: float = Field(gt=0)
    unit: Annotated[str, StringConstraints(max_length=20)] = "pcs"
    specification: Annotated[str, StringConstraints(max_length=500)] = ""


class BomPayload(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    items: list[BomItemInput] = Field(min_length=1, max_length=500)


class SpecificationInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    parameter: Annotated[str, StringConstraints(min_length=1, max_length=100)]
    value: Annotated[str, StringConstraints(min_length=1, max_length=500)]
    unit: Annotated[str, StringConstraints(max_length=40)] = ""
    tolerance: Annotated[str, StringConstraints(max_length=80)] = ""
    metadata: dict[str, Any] = Field(default_factory=dict, max_length=30)


class CreateRfqFromRequirement(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    title: Annotated[str, StringConstraints(min_length=4, max_length=160)] | None = None
    due_date: datetime
    instructions: Annotated[str, StringConstraints(max_length=2000)] = ""
    vendor_ids: list[str] = Field(default_factory=list, max_length=50)
