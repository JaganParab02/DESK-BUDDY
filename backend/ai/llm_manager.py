"""
llm_manager.py — LLM Orchestrator

Responsible for instantiating the correct provider based on configuration.
Implements the Fallback System: if the primary provider fails, it attempts
to use the configured fallback provider automatically.
"""

import os
import logging
from typing import Dict, Type

from .exceptions import ProviderConnectionError, UnsupportedProviderError
from .providers.base_provider import BaseLLMProvider
from .providers.ollama_provider import OllamaProvider
from .providers.groq_provider import GroqProvider
from .providers.openai_provider import OpenAIProvider
from .providers.gemini_provider import GeminiProvider

logger = logging.getLogger(__name__)

class LLMManager:
    def __init__(self):
        # Read config from environment variables
        self.primary_name = os.getenv("DEFAULT_PROVIDER", "ollama").lower()
        self.fallback_name = os.getenv("FALLBACK_PROVIDER", "").lower()
        
        # Lazy loading of providers to avoid instantiating unused ones
        self._instances: Dict[str, BaseLLMProvider] = {}
        
    def _get_provider_instance(self, provider_name: str) -> BaseLLMProvider:
        """Instantiates and caches the requested provider."""
        if provider_name in self._instances:
            return self._instances[provider_name]
            
        logger.info(f"Initializing LLM Provider: {provider_name}")
        
        try:
            if provider_name == "ollama":
                host = os.getenv("OLLAMA_HOST", "http://localhost:11434")
                self._instances[provider_name] = OllamaProvider(host=host)
            elif provider_name == "groq":
                self._instances[provider_name] = GroqProvider()
            elif provider_name == "openai":
                self._instances[provider_name] = OpenAIProvider()
            elif provider_name == "gemini":
                self._instances[provider_name] = GeminiProvider()
            else:
                raise UnsupportedProviderError(f"Provider '{provider_name}' is not supported.")
                
            return self._instances[provider_name]
        except Exception as e:
            logger.error(f"Failed to initialize provider {provider_name}: {e}")
            raise ProviderConnectionError(f"Initialization failed for {provider_name}: {e}")

    def _get_model_for_provider(self, provider_name: str) -> str:
        """Fetches the default configured model name for a specific provider."""
        models = {
            "ollama": os.getenv("OLLAMA_MODEL", "llama3"),
            "groq": os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"),
            "openai": os.getenv("OPENAI_MODEL", "gpt-4o"),
            "gemini": os.getenv("GEMINI_MODEL", "gemini-2.5-pro")
        }
        return models.get(provider_name, "")

    def generate_response(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.2
    ) -> str:
        """
        Attempts to generate a response using the primary provider.
        If it fails (e.g., local Ollama is offline), it automatically routes to the fallback.
        """
        primary_model = self._get_model_for_provider(self.primary_name)
        
        try:
            provider = self._get_provider_instance(self.primary_name)
            return provider.generate(system_prompt, user_prompt, primary_model, temperature)
            
        except ProviderConnectionError as e:
            logger.warning(f"Primary provider '{self.primary_name}' failed: {e}")
            
            # If no fallback configured, bubble the error up
            if not self.fallback_name or self.fallback_name == self.primary_name:
                logger.error("No fallback configured. Aborting.")
                raise e
                
            logger.info(f"Attempting to use fallback provider: '{self.fallback_name}'")
            fallback_model = self._get_model_for_provider(self.fallback_name)
            
            try:
                fallback_provider = self._get_provider_instance(self.fallback_name)
                return fallback_provider.generate(system_prompt, user_prompt, fallback_model, temperature)
            except Exception as fallback_e:
                logger.error(f"Fallback provider '{self.fallback_name}' also failed: {fallback_e}")
                raise ProviderConnectionError(f"Both primary ({self.primary_name}) and fallback ({self.fallback_name}) providers failed.")
