from __future__ import annotations

from abc import ABC, abstractmethod

from ..models import Recording, RecordingDetail


class ConnectorError(RuntimeError):
    """Raised when a connector cannot reach or read its source."""


class AuthError(ConnectorError):
    """The credentials were rejected (expired or wrong token)."""


class PlaudConnector(ABC):
    """Interface every Plaud data source implements."""

    name: str = "base"

    @abstractmethod
    def list_recordings(self) -> list[Recording]:
        """All recordings (not in trash), newest first."""

    @abstractmethod
    def get_recording(self, recording_id: str) -> RecordingDetail:
        """One recording with transcript, summary and outline."""

    def get_audio_url(self, recording_id: str) -> str | None:
        """A short-lived URL to the original audio, if the source provides one."""
        return None

    def check(self) -> str:
        """Verify the connection; return a short human-readable status."""
        n = len(self.list_recordings())
        return f"Connected — {n} recordings found."

    def close(self) -> None:  # pragma: no cover - optional
        pass
