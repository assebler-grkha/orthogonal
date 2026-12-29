"""Domain errors for Orthogonal."""


class OrthogonalError(Exception):
    """Base error for the sidecar."""


class SttError(OrthogonalError):
    """Speech-to-text provider failed."""


class TtsError(OrthogonalError):
    """Text-to-speech provider failed."""


class ProviderError(OrthogonalError):
    """External LLM provider failed."""


class ToolError(OrthogonalError):
    """Tool call failed."""


class ToolDenied(ToolError):
    """Tool call was denied by the confirmation policy."""
