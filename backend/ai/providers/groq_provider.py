"""
groq_provider.py — Groq Cloud Provider

Implements the BaseLLMProvider using the official 'groq' Python SDK.
Requires GROQ_API_KEY to be set in the environment or passed during init.
"""

import time
import logging
import os
from groq import Groq

from .base_provider import BaseLLMProvider
from ..exceptions import ProviderConnectionError

logger = logging.getLogger(__name__)

class GroqProvider(BaseLLMProvider):
    def __init__(self, api_key: str = None):
        key = api_key or os.getenv("GROQ_API_KEY")
        if not key:
            raise ValueError("GROQ_API_KEY is not set.")
        self.client = Groq(api_key=key)

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        model: str,
        temperature: float = 0.2
    ) -> str:
        start_time = time.time()
        logger.info(f"[GroqProvider] Generating with model '{model}'...")
        
        try:
            completion = self.client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                temperature=temperature
            )
            
            execution_time = time.time() - start_time
            logger.info(f"[GroqProvider] Generation complete in {execution_time:.2f}s")
            
            return completion.choices[0].message.content
            
        except Exception as e:
            execution_time = time.time() - start_time
            logger.error(f"[GroqProvider] API error after {execution_time:.2f}s: {e}")
            raise ProviderConnectionError(f"Groq API error: {e}")
