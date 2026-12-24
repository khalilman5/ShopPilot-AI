"""Use the team's Ollama transport, distinguishing invalid model output from service failures."""
from pydantic import ValidationError

from copilot.services.ollama import OllamaChat as BaseChat, OllamaError, OllamaSettings


class OllamaOutputError(OllamaError):
    pass


class OllamaChat(BaseChat):
    def generate(self, messages, schema, *, grounded=False):
        try:
            return super().generate(messages, schema, grounded=grounded)
        except OllamaError as exc:
            if isinstance(exc.__cause__, ValidationError) or str(exc).startswith(
                    ("Ollama returned an incomplete answer", "Ollama returned no usable answer")):
                raise OllamaOutputError(exc.status, str(exc)) from exc
            raise
