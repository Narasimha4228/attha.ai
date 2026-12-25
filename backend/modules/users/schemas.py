from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints

from backend.modules.auth.schemas import AccountType


class RegistrationProfileUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    registration_profile: dict[
        Annotated[str, StringConstraints(min_length=1, max_length=80)],
        Annotated[str, StringConstraints(max_length=2000)],
    ] = Field(max_length=100)


class UserCreateByAdmin(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    full_name: Annotated[str, StringConstraints(min_length=2, max_length=100)]
    email: EmailStr
    mobile: Annotated[str, StringConstraints(pattern=r"^\+?\d{10,15}$", max_length=16)]
    password: Annotated[str, StringConstraints(min_length=8, max_length=128)]
    account_type: AccountType
    roles: list[AccountType] = Field(default_factory=list, max_length=10)


class UserUpdateRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    full_name: Annotated[str, StringConstraints(min_length=2, max_length=100)] | None = None
    mobile: Annotated[str, StringConstraints(pattern=r"^\+?\d{10,15}$", max_length=16)] | None = None


class RoleAssignRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    account_type: AccountType | None = None
    role: AccountType | None = None


class DelegateRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    delegate_user_id: Annotated[str, StringConstraints(min_length=3, max_length=80)]
    scope: list[Annotated[str, StringConstraints(min_length=2, max_length=80)]] = Field(default_factory=list, max_length=20)
    note: Annotated[str, StringConstraints(max_length=500)] = ""


class UserPublic(BaseModel):
    user_id: str
    full_name: str
    email: str
    mobile: str
    account_type: str
    roles: list[str] = Field(default_factory=list)
    account_status: str
    company_id: str | None = None
