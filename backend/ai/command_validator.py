"""Validate LLM output using the same discriminated schema as the REST API."""
import json
from pydantic import ValidationError
from schemas import WorkflowPlan
from .exceptions import InvalidAIResponseError, CommandValidationError

ALLOWED_ACTIONS = {"open_app": ["application"], "search_file": ["query"],
                   "get_system_status": [], "take_screenshot": []}

def validate_llm_json(raw_text: str) -> dict:
    if not isinstance(raw_text, str) or len(raw_text) > 16000:
        raise InvalidAIResponseError("Invalid or oversized AI response")
    clean = raw_text.strip()
    if clean.startswith("```json"):
        clean = clean[7:]
    elif clean.startswith("```"):
        clean = clean[3:]
    if clean.endswith("```"):
        clean = clean[:-3]
    try:
        payload = json.loads(clean.strip())
    except (json.JSONDecodeError, RecursionError) as exc:
        raise InvalidAIResponseError("The AI did not return valid JSON") from exc
    try:
        return WorkflowPlan.model_validate(payload).model_dump()
    except ValidationError as exc:
        raise CommandValidationError("AI plan did not match the permitted command schema") from exc
