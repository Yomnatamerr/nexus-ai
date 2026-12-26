class AIProviderError(Exception):
    """Safe application-level error; provider response bodies are intentionally omitted."""


class ProviderUnavailable(AIProviderError):
    pass


class ProviderAuthenticationError(AIProviderError):
    pass


class ProviderRateLimited(AIProviderError):
    pass


class ProviderTimeout(AIProviderError):
    pass


class InvalidModelResponse(AIProviderError):
    pass


class PromptError(AIProviderError):
    pass
