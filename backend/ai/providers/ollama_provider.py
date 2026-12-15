"""Ollama adapter with bounded network calls and redacted failures."""
import ollama
from .base_provider import BaseLLMProvider
from ..exceptions import ProviderConnectionError

class OllamaProvider(BaseLLMProvider):
    def __init__(self, host="http://localhost:11434"):
        self.client = ollama.Client(host=host, timeout=12.0)

    def generate(self, system_prompt, user_prompt, model, temperature=0.2):
        try:
            response = self.client.chat(model=model, messages=[
                {"role":"system", "content":system_prompt},
                {"role":"user", "content":user_prompt}], options={"temperature":temperature, "num_predict":1024})
            return response["message"]["content"]
        except Exception:
            raise ProviderConnectionError("Ollama request failed") from None
