"""
gemini_provider.py — Google Gemini Cloud Provider

Implements the BaseLLMProvider using the official 'google-generativeai' Python SDK.
"""

import time
import logging
import os
import google.generativeai as genai

from .base_provider import BaseLLMProvider
from ..exceptions import ProviderConnectionError

logger = logging.getLogger(__name__)

class GeminiProvider(BaseLLMProvider):
    def __init__(self, api_key: str = None):
        key = api_key or os.getenv("GEMINI_API_KEY")
        if not key:
            raise ValueError("GEMINI_API_KEY is not set.")
        genai.configure(api_key=key)

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        model: str,
        temperature: float = 0.2
    ) -> str:
        start_time = time.time()
        logger.info(f"[GeminiProvider] Generating with model '{model}'...")
        
        try:
            # Construct the model with system instructions
            gen_model = genai.GenerativeModel(
                model_name=model,
                system_instruction=system_prompt,
                generation_config={"temperature": temperature}
            )
            
            response = gen_model.generate_content(user_prompt)
            
            execution_time = time.time() - start_time
            logger.info(f"[GeminiProvider] Generation complete in {execution_time:.2f}s")
            
            return response.text
            
        except Exception as e:
            execution_time = time.time() - start_time
            logger.error(f"[GeminiProvider] API error after {execution_time:.2f}s: {e}")
            raise ProviderConnectionError(f"Gemini API error: {e}")
