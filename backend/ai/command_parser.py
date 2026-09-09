"""
command_parser.py — Natural Language Command Parser

The primary entry point for the AI Engine.
Takes a natural language request, retrieves the correct prompt,
invokes the LLMManager to generate the raw response, and finally
validates it into a structured Python dictionary.
"""

import logging
from typing import Dict, Any

from .llm_manager import LLMManager
from .prompt_manager import get_prompt
from .command_validator import validate_llm_json

logger = logging.getLogger(__name__)

class CommandParser:
    def __init__(self):
        # Initialize the orchestrator
        self.llm_manager = LLMManager()

    def parse_command(self, user_text: str) -> Dict[str, Any]:
        """
        Translates a natural language string into a validated, structured command dictionary.
        """
        logger.info(f"Parsing natural language command: '{user_text}'")
        
        # 1. Fetch the exact system instructions for this specific persona
        system_prompt = get_prompt("command_interpreter")
        
        # 2. Generate the raw LLM response using the Manager (which handles fallbacks)
        raw_llm_output = self.llm_manager.generate_response(
            system_prompt=system_prompt,
            user_prompt=user_text,
            temperature=0.1  # Low temperature for highly deterministic JSON generation
        )
        
        logger.debug(f"Raw LLM Output:\n{raw_llm_output}")
        
        # 3. Validate and parse the output
        validated_payload = validate_llm_json(raw_llm_output)
        
        return validated_payload
