"""
schemas.py — Pydantic Models for Data Validation

Defines the structure and validation rules for incoming API requests
and outgoing API responses.
"""

from pydantic import BaseModel, EmailStr, Field, model_validator
from typing import Optional

# ──────────────────────────────────────────────
# User Authentication Schemas
# ──────────────────────────────────────────────
class UserCreate(BaseModel):
    username: str = Field(..., example="john_doe")
    email: EmailStr = Field(..., example="john@example.com")
    password: str = Field(..., min_length=6, example="secret123")

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"

# ──────────────────────────────────────────────
# Device Management Schemas
# ──────────────────────────────────────────────
class DeviceRegisterRequest(BaseModel):
    device_name: str = Field(..., example="My Work Laptop")

class DeviceRegisterResponse(BaseModel):
    device_id: str
    device_token: str

# ──────────────────────────────────────────────
# Command Execution Schemas
# ──────────────────────────────────────────────
class CommandRequest(BaseModel):
    """
    Represents the internal command sent to the Desktop Agent.
    """
    action: str = Field(..., description="The action to perform")
    application: Optional[str] = Field(default=None, description="App to open")
    query: Optional[str] = Field(default=None, description="Search query")

    @model_validator(mode='after')
    def check_required_fields(self) -> 'CommandRequest':
        if self.action == 'open_app' and not self.application:
            raise ValueError("The 'application' field is required when action is 'open_app'")
        if self.action == 'search_file' and not self.query:
            raise ValueError("The 'query' field is required when action is 'search_file'")
            
        allowed_actions = ["open_app", "get_system_status", "take_screenshot", "search_file"]
        if self.action not in allowed_actions:
            raise ValueError(f"Invalid action: {self.action}. Allowed actions: {allowed_actions}")
        return self

class APICommandRequest(BaseModel):
    """
    Represents a payload sent to the POST /command API.
    """
    device_id: str = Field(..., description="The ID of the target Desktop Agent")
    command: CommandRequest = Field(..., description="The command to execute")
