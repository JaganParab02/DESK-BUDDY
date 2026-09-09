"""
ollama_provider.py — Local Ollama LLM Provider

Implements the BaseLLMProvider using the official 'ollama' Python SDK.
Connects to a local or remote Ollama server.
"""

import time
import logging
from typing import Optional
import ollama

from .base_provider import BaseLLMProvider
from ..exceptions import ProviderConnectionError

logger = logging.getLogger(__name__)

class OllamaProvider(BaseLLMProvider):
    def __init__(self, host: str = "http://localhost:11434"):
        self.host = host
        # Configure the ollama client to point to the host
        self.client = ollama.Client(host=self.host)

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        model: str,
        temperature: float = 0.2
    ) -> str:
        start_time = time.time()
        logger.info(f"[OllamaProvider] Generating with model '{model}'...")
        
        try:
            response = self.client.chat(
                model=model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                options={"temperature": temperature}
            )
            
            execution_time = time.time() - start_time
            logger.info(f"[OllamaProvider] Generation complete in {execution_time:.2f}s")
            
            return response["message"]["content"]
            
        except ollama.ResponseError as e:
            execution_time = time.time() - start_time
            logger.error(f"[OllamaProvider] Model error after {execution_time:.2f}s: {e}")
            raise ProviderConnectionError(f"Ollama returned an error: {e}")
        except Exception as e:
            execution_time = time.time() - start_time
            logger.error(f"[OllamaProvider] Connection/Timeout error after {execution_time:.2f}s: {e}")
            raise ProviderConnectionError(f"Failed to connect to Ollama at {self.host}. Exception: {e}")
