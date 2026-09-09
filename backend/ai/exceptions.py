"""
exceptions.py — Custom Exceptions for the AI Engine

Defines error types for provider connection issues, invalid AI responses,
unsupported providers, and command validation errors.
"""

class AIEngineError(Exception):
    """Base exception for all AI Engine errors."""
    pass

class ProviderConnectionError(AIEngineError):
    """Raised when an LLM provider cannot be reached or times out."""
    pass

class InvalidAIResponseError(AIEngineError):
    """Raised when the AI returns a response that cannot be parsed as JSON."""
    pass

class UnsupportedProviderError(AIEngineError):
    """Raised when an unknown or unconfigured provider is requested."""
    pass

class CommandValidationError(AIEngineError):
    """Raised when the AI generates a command with an invalid schema or forbidden action."""
    pass
