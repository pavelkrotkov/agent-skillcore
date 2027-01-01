"""A failed provider execution retains its authentic event stream for diagnosis."""


class WorkerFailure(RuntimeError):
    def __init__(self, reason, log):
        super().__init__(reason)
        self.log = log

    @classmethod
    def from_exit(cls, reason, log):
        from .codex_profile import MODEL, UNSUPPORTED
        import json
        try:
            event = json.loads(log.rstrip().rsplit(b'\n', 1)[-1])
        except (ValueError, RecursionError):
            return cls(reason, log)
        message = f"The '{MODEL}' model is not supported when using Codex with a ChatGPT account."
        match event:
            case {'type': 'turn.failed', 'error': {'message': str(text)}} if text == message:
                reason = UNSUPPORTED
        return cls(reason, log)


class ModelCompletionError(ValueError):
    """The executor supplied no structurally valid completed JSON answer."""

    def __init__(self, reason, log=b""):
        super().__init__(reason)
        self.log = log
