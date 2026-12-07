"""Natural-language to validated plan, without logging private prompts or output."""
from typing import Any
from .llm_manager import LLMManager
from .prompt_manager import get_prompt
from .command_validator import validate_llm_json

class CommandParser:
    def __init__(self):
        self.llm_manager = LLMManager()

    def parse_command(self, user_text: str) -> dict[str, Any]:
        raw = self.llm_manager.generate_response(
            system_prompt=get_prompt("command_interpreter") + "\nUse at most five steps. Applications must be chrome, vscode, notepad or explorer. Do not add extra fields.",
            user_prompt=user_text, temperature=0.1)
        return validate_llm_json(raw)
