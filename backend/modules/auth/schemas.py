from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, StringConstraints, model_validator


class AccountType(StrEnum):
    BUYER = "buyer"
    VENDOR = "vendor"
    MANUFACTURER = "manufacturer"
    FACILITATION_CENTRE = "facilitation_centre"
    ENGINEERING_CONSULTANT = "engineering_consultant"
    QUALITY_INSPECTOR = "quality_inspector"
    PROJECT_MANAGEMENT_CONSULTANT = "project_management_consultant"
    FINANCIAL_CONSULTANT = "financial_consultant"
    CONSULTANT = "consultant"
    ADMINISTRATOR = "administrator"
    FINANCE_OFFICER = "finance_officer"
    FINANCE_PARTNER = "finance_partner"
    AUDITOR = "auditor"
    SECURITY_OFFICER = "security_officer"


class RegisterRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    full_name: Annotated[str, StringConstraints(min_length=2, max_length=100)]
    email: EmailStr
    mobile: Annotated[str, StringConstraints(pattern=r"^\+?\d{10,15}$", max_length=16)]
    password: Annotated[str, StringConstraints(min_length=8, max_length=128)]
    confirm_password: Annotated[str, StringConstraints(min_length=8, max_length=128)]
    account_type: AccountType
    company_name: Annotated[str, StringConstraints(min_length=2, max_length=160)] | None = None
    gst_number: Annotated[str, StringConstraints(max_length=20)] | None = None
    state: Annotated[str, StringConstraints(min_length=2, max_length=100)] | None = None
    district: Annotated[str, StringConstraints(min_length=2, max_length=100)] | None = None
    address: Annotated[str, StringConstraints(min_length=2, max_length=300)] | None = None
    accepted_terms: bool = False

    @model_validator(mode="after")
    def validate_password_and_company(self):
        if self.password != self.confirm_password:
            raise ValueError("Password and confirm_password must match")
        classes = sum([
            any(c.islower() for c in self.password),
            any(c.isupper() for c in self.password),
            any(c.isdigit() for c in self.password),
            any(not c.isalnum() for c in self.password),
        ])
        if classes < 2:
            raise ValueError("Password must combine at least two character types (lowercase, uppercase, digit, symbol)")
        if not self.accepted_terms:
            raise ValueError("Terms of Service and Privacy Policy must be accepted")
        return self


class LoginRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    identifier: Annotated[str, StringConstraints(min_length=3, max_length=254)] | None = None
    email: EmailStr | None = None
    password: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    remember_me: bool = False

    @model_validator(mode="after")
    def require_login_identifier(self):
        if not self.identifier and not self.email:
            raise ValueError("Email address or mobile number is required")
        return self


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    token: Annotated[str, StringConstraints(min_length=20, max_length=300)]
    password: Annotated[str, StringConstraints(min_length=8, max_length=128)]
    confirm_password: Annotated[str, StringConstraints(min_length=8, max_length=128)]

    @model_validator(mode="after")
    def validate_password_match(self):
        if self.password != self.confirm_password:
            raise ValueError("Password and confirm_password must match")
        classes = sum([
            any(c.islower() for c in self.password),
            any(c.isupper() for c in self.password),
            any(c.isdigit() for c in self.password),
            any(not c.isalnum() for c in self.password),
        ])
        if classes < 2:
            raise ValueError("Password must combine at least two character types (lowercase, uppercase, digit, symbol)")
        return self


class VerifyTokenRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    token: Annotated[str, StringConstraints(min_length=4, max_length=256)]


class OtpSendRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    destination: Annotated[str, StringConstraints(min_length=5, max_length=254)]
    channel: Annotated[str, StringConstraints(pattern=r"^(sms|email)$")] = "sms"


class OtpVerifyRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    destination: Annotated[str, StringConstraints(min_length=5, max_length=254)]
    code: Annotated[str, StringConstraints(pattern=r"^\d{4,8}$")]


class MfaVerifyRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    code: Annotated[str, StringConstraints(pattern=r"^\d{6}$")]
