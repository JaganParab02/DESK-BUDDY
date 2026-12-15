"""Shared API and AI command schemas; unknown fields are rejected."""
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, TypeAdapter, field_validator

NonEmpty = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
DeviceId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]

class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

class UserCreate(StrictModel):
    username: NonEmpty
    email: EmailStr
    password: Annotated[str, StringConstraints(min_length=10, max_length=72)]

    @field_validator("password")
    @classmethod
    def password_byte_limit(cls, value: str) -> str:
        if "\x00" in value or len(value.encode("utf-8")) > 72:
            raise ValueError("Password must be at most 72 UTF-8 bytes")
        return value

class TokenResponse(StrictModel):
    access_token: str
    token_type: str = "bearer"

class DeviceRegisterRequest(StrictModel):
    device_name: NonEmpty

class DeviceRegisterResponse(StrictModel):
    device_id: str
    device_token: str

class OpenApp(StrictModel):
    action: Literal["open_app"]
    application: Literal["chrome", "vscode", "notepad", "explorer"]

class SearchFile(StrictModel):
    action: Literal["search_file"]
    query: NonEmpty

class SystemStatus(StrictModel):
    action: Literal["get_system_status"]

class Screenshot(StrictModel):
    action: Literal["take_screenshot"]

CommandRequest = Annotated[OpenApp | SearchFile | SystemStatus | Screenshot, Field(discriminator="action")]
COMMAND_ADAPTER = TypeAdapter(CommandRequest)

class APICommandRequest(StrictModel):
    device_id: DeviceId
    command: CommandRequest

class WorkflowPlan(StrictModel):
    steps: Annotated[list[CommandRequest], Field(min_length=1, max_length=5)]


class ReviewedPlan(StrictModel):
    device_id: DeviceId
    plan: WorkflowPlan

class NaturalLanguageRequest(StrictModel):
    device_id: DeviceId
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    # The caller explicitly authorizes the plan; sensitive actions still need local consent.
    continue_on_error: bool = False
