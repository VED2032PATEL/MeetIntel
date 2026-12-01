class TranscriptionError(RuntimeError):
    """Only pass user-safe messages from application code."""


class Cancelled(TranscriptionError):
    pass


class CloudUnavailable(TranscriptionError):
    """Transient transport, quota, or service failure eligible for local fallback."""


class IncompleteTranscript(TranscriptionError):
    pass
