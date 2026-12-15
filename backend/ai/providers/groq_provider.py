"""Groq adapter with bounded network calls and redacted failures."""
import os
from groq import Groq
from .base_provider import BaseLLMProvider
from ..exceptions import ProviderConnectionError

class GroqProvider(BaseLLMProvider):
    def __init__(self, api_key=None):
        key = api_key or os.getenv("GROQ_API_KEY")
        if not key:
            raise ValueError("GROQ_API_KEY is not set")
        self.client = Groq(api_key=key, timeout=12.0, max_retries=0)

    def generate(self, system_prompt, user_prompt, model, temperature=0.2):
        try:
            response = self.client.chat.completions.create(model=model, messages=[
                {"role":"system", "content":system_prompt},
                {"role":"user", "content":user_prompt}], temperature=temperature, max_completion_tokens=1024)
            return response.choices[0].message.content
        except Exception:
            raise ProviderConnectionError("Groq request failed") from None
