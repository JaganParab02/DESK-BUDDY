"""Lazy provider loading; a local-to-cloud fallback requires explicit opt-in."""
import os
import importlib
import logging
from config import cloud_fallback_allowed
from .exceptions import ProviderConnectionError, UnsupportedProviderError

logger = logging.getLogger(__name__)
PROVIDERS = {"ollama": ("ollama_provider", "OllamaProvider", "llama3"),
             "groq": ("groq_provider", "GroqProvider", "llama-3.3-70b-versatile"),
             "openai": ("openai_provider", "OpenAIProvider", "gpt-4o"),
             "gemini": ("gemini_provider", "GeminiProvider", "gemini-2.5-pro")}

class LLMManager:
    def __init__(self):
        self.primary_name = os.getenv("DEFAULT_PROVIDER", "ollama").strip().lower()
        self.fallback_name = os.getenv("FALLBACK_PROVIDER", "").strip().lower()
        self._instances = {}

    def _get_provider_instance(self, provider_name):
        if provider_name not in PROVIDERS:
            raise UnsupportedProviderError("Unknown provider")
        if provider_name not in self._instances:
            module, class_name, _ = PROVIDERS[provider_name]
            try:
                cls = getattr(importlib.import_module(f".providers.{module}", package=__package__), class_name)
                self._instances[provider_name] = cls(host=os.getenv("OLLAMA_HOST", "http://localhost:11434")) if provider_name == "ollama" else cls()
            except Exception as exc:
                logger.warning("Provider initialization failed: %s (%s)", provider_name, type(exc).__name__)
                raise ProviderConnectionError("Provider initialization failed") from exc
        return self._instances[provider_name]

    def _get_model_for_provider(self, provider_name):
        return os.getenv(f"{provider_name.upper()}_MODEL", PROVIDERS[provider_name][2])

    def generate_response(self, system_prompt, user_prompt, temperature=0.2):
        def generate(name):
            provider = self._get_provider_instance(name)
            return provider.generate(system_prompt, user_prompt, self._get_model_for_provider(name), temperature)
        try:
            return generate(self.primary_name)
        except ProviderConnectionError:
            if not self.fallback_name or self.fallback_name == self.primary_name:
                raise
            if self.primary_name == "ollama" and self.fallback_name != "ollama" and not cloud_fallback_allowed():
                raise ProviderConnectionError("Cloud fallback is disabled") from None
            logger.warning("Attempting configured fallback: %s", self.fallback_name)
            return generate(self.fallback_name)
