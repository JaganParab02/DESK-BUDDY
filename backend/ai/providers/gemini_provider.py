"""Gemini adapter using the project's existing SDK."""
import os
import google.generativeai as genai
from .base_provider import BaseLLMProvider
from ..exceptions import ProviderConnectionError

class GeminiProvider(BaseLLMProvider):
    def __init__(self, api_key=None):
        key = api_key or os.getenv("GEMINI_API_KEY")
        if not key:
            raise ValueError("GEMINI_API_KEY is not set")
        genai.configure(api_key=key)

    def generate(self, system_prompt, user_prompt, model, temperature=0.2):
        try:
            generator = genai.GenerativeModel(model_name=model, system_instruction=system_prompt,
                generation_config={"temperature":temperature, "max_output_tokens":1024})
            response = generator.generate_content(user_prompt, request_options={"timeout":12.0})
            return response.text
        except Exception:
            raise ProviderConnectionError("Gemini request failed") from None
