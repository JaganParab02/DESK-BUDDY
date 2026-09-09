"""
base_provider.py — Abstract Base Class for LLM Providers

Defines the strict interface that all LLM providers must implement.
This guarantees the LLM Manager can easily hot-swap providers.
"""

from abc import ABC, abstractmethod

class BaseLLMProvider(ABC):
    
    @abstractmethod
    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        model: str,
        temperature: float = 0.2
    ) -> str:
        """
        Generates a response from the LLM.
        
        Args:
            system_prompt (str): The instructions for the AI persona.
            user_prompt (str): The specific user query/command.
            model (str): The model name to use for inference.
            temperature (float): The sampling temperature (default 0.2 for deterministic commands).
            
        Returns:
            str: The raw generated text response.
            
        Raises:
            ProviderConnectionError: If the provider API is unreachable or times out.
            Exception: For other provider-specific SDK errors.
        """
        pass
