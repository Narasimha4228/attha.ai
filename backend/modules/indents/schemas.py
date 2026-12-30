"""Pydantic v2 schemas for Principal Indent Management (OpenAPI 3.1 compatible)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

IndentCategory = Literal[
    "raw_materials",
    "manufacturing_components",
    "manufacturing_job_work",
    "engineering_services",
    "industrial_services",
    "complete_project",
    "collaborative_manufacturing",
]

IndentPriority = Literal["normal", "urgent", "critical"]

ManufacturingArrangement = Literal[
    "single_participant",
    "collaborative_multiple",
    "complete_turnkey",
]

IndentStatus = Literal[
    "DRAFT",
    "SUBMITTED",
    "TECHNICAL_REVIEW",
    "FINANCIAL_REVIEW",
    "FINAL_APPROVAL",
    "APPROVED",
    "RETURNED",
    "REJECTED",
    "ON_HOLD",
    "CANCELLED",
    "RFQ_CREATED",
]

WorkflowMode = Literal["sequential", "parallel", "hybrid"]

ApprovalStage = Literal["TECHNICAL_REVIEW", "FINANCIAL_REVIEW", "FINAL_APPROVAL"]

ApprovalDecision = Literal["PENDING", "APPROVED", "REJECTED", "RETURNED"]

DocumentCategory = Literal[
    "engineering_drawing",
    "boq_sheet",
    "technical_specification",
    "quality_standard",
    "reference_image",
    "other",
]


class TechnicalRequirements(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    item_name: str = Field(default="", max_length=200)
    item_description: str = Field(default="", max_length=4000)
    material_grade: str = Field(default="", max_length=200)
    dimensions: str = Field(default="", max_length=200)
    manufacturing_process: str = Field(default="", max_length=200)
    technical_specifications: str = Field(default="", max_length=5000)
    quality_standards: str = Field(default="", max_length=500)
    drawing_reference: str = Field(default="", max_length=200)


class IndentItemCreate(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
        json_schema_extra={
            "example": {
                "item_code": "BOQ-001",
                "item_description": "CNC Machined Aluminium 6061 Motor Housing",
                "quantity": 500,
                "unit": "Nos",
                "estimated_unit_price_paise": 145000,
                "technical_specifications": "Tolerance ±0.02 mm, hard anodized finish",
                "quality_requirements": "ISO 9001:2015, 100% CMM report",
            }
        },
    )
    item_code: str = Field(min_length=1, max_length=60)
    item_description: str = Field(min_length=2, max_length=500)
    quantity: float = Field(gt=0)
    unit: str = Field(min_length=1, max_length=40)
    estimated_unit_price_paise: int = Field(ge=0)
    technical_specifications: str = Field(default="", max_length=2000)
    quality_requirements: str = Field(default="", max_length=1000)


class IndentItemUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    item_code: str | None = Field(default=None, min_length=1, max_length=60)
    item_description: str | None = Field(default=None, min_length=2, max_length=500)
    quantity: float | None = Field(default=None, gt=0)
    unit: str | None = Field(default=None, min_length=1, max_length=40)
    estimated_unit_price_paise: int | None = Field(default=None, ge=0)
    technical_specifications: str | None = Field(default=None, max_length=2000)
    quality_requirements: str | None = Field(default=None, max_length=1000)


class IndentCreate(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
        json_schema_extra={
            "example": {
                "title": "Precision Motor Housing Batch Q2",
                "project_id": "AT-PRJ-DEMO01",
                "project_cost_centre": "CC-PROD-2027-01",
                "department": "Production",
                "category": "manufacturing_components",
                "priority": "urgent",
                "description": "Batch manufacturing of 500 anodized Al-6061 motor housings with CMM inspection reports.",
                "technical_requirements": {
                    "item_name": "Motor Housing MH-204",
                    "material_grade": "Aluminium 6061-T6",
                    "manufacturing_process": "CNC Machining",
                    "quality_standards": "ISO 9001:2015, AQL 2.5",
                },
                "estimated_budget_paise": 72500000,
                "currency": "INR",
                "required_delivery_date": "2027-02-15T00:00:00Z",
                "delivery_location": "Pune Chakan Plant, Maharashtra",
                "manufacturing_arrangement": "collaborative_multiple",
                "declaration_accepted": True,
            }
        },
    )
    title: str = Field(min_length=3, max_length=200)
    project_id: str | None = Field(default=None, max_length=100)
    project_cost_centre: str = Field(default="", max_length=120)
    department: str = Field(min_length=2, max_length=120)
    category: IndentCategory
    priority: IndentPriority = "normal"
    description: str = Field(min_length=10, max_length=5000)
    technical_requirements: TechnicalRequirements = Field(default_factory=TechnicalRequirements)
    estimated_budget_paise: int = Field(default=0, ge=0)
    currency: str = Field(default="INR", min_length=3, max_length=3)
    required_delivery_date: datetime | None = None
    delivery_location: str = Field(default="", max_length=300)
    delivery_instructions: str = Field(default="", max_length=2000)
    manufacturing_arrangement: ManufacturingArrangement = "single_participant"
    special_instructions: str = Field(default="", max_length=2000)
    inspection_requirements: str = Field(default="", max_length=2000)
    packaging_requirements: str = Field(default="", max_length=2000)
    remarks: str = Field(default="", max_length=2000)
    declaration_accepted: bool = False
    workflow_mode: WorkflowMode = "sequential"
    initial_items: list[IndentItemCreate] = Field(default_factory=list, max_length=200)


class IndentUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    title: str | None = Field(default=None, min_length=3, max_length=200)
    project_id: str | None = Field(default=None, max_length=100)
    project_cost_centre: str | None = Field(default=None, max_length=120)
    department: str | None = Field(default=None, min_length=2, max_length=120)
    category: IndentCategory | None = None
    priority: IndentPriority | None = None
    description: str | None = Field(default=None, min_length=10, max_length=5000)
    technical_requirements: TechnicalRequirements | None = None
    estimated_budget_paise: int | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    required_delivery_date: datetime | None = None
    delivery_location: str | None = Field(default=None, max_length=300)
    delivery_instructions: str | None = Field(default=None, max_length=2000)
    manufacturing_arrangement: ManufacturingArrangement | None = None
    special_instructions: str | None = Field(default=None, max_length=2000)
    inspection_requirements: str | None = Field(default=None, max_length=2000)
    packaging_requirements: str | None = Field(default=None, max_length=2000)
    remarks: str | None = Field(default=None, max_length=2000)
    declaration_accepted: bool | None = None
    workflow_mode: WorkflowMode | None = None


class IndentSubmitPayload(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    workflow_mode: WorkflowMode | None = None
    remarks: str = Field(default="", max_length=1000)


class IndentReasonPayload(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    reason: str = Field(default="", max_length=1500)


class DocumentUploadUrlRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    file_name: str = Field(min_length=1, max_length=240)
    content_type: str = Field(default="application/octet-stream", max_length=120)
    category: DocumentCategory = "engineering_drawing"
    size_bytes: int = Field(gt=0, le=15 * 1024 * 1024)


class DocumentMetadataCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    file_name: str = Field(min_length=1, max_length=240)
    category: DocumentCategory = "engineering_drawing"
    content_type: str = Field(default="application/octet-stream", max_length=120)
    size_bytes: int = Field(default=0, ge=0, le=15 * 1024 * 1024)
    upload_token: str | None = Field(default=None, max_length=120)
    description: str = Field(default="", max_length=1000)
    checksum_sha256: str | None = Field(default=None, max_length=128)


class ApproverAssignmentItem(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    stage: ApprovalStage
    approver_user_id: str = Field(min_length=2, max_length=100)
    sequence_order: int = Field(default=1, ge=1, le=10)
    required: bool = True


class AssignApproversPayload(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    workflow_mode: WorkflowMode = "sequential"
    assignments: list[ApproverAssignmentItem] = Field(min_length=1, max_length=20)


class ApprovalDecisionPayload(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    remarks: str = Field(default="", max_length=2000)
    reference_documents: list[str] = Field(default_factory=list, max_length=20)


class GenerateRfqPayload(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    title: str | None = Field(default=None, max_length=220)
    instructions: str = Field(default="", max_length=3000)
    due_date: datetime | None = None
    invite_vendor_ids: list[str] = Field(default_factory=list, max_length=50)
    run_ai_matching: bool = True
    auto_invite_top_n: int = Field(default=0, ge=0, le=10)
    allow_additional: bool = False
