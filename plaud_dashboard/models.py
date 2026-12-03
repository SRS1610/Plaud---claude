"""Normalised data model shared by every connector.

Connectors translate whatever their source returns into these classes, so the
analytics, dashboard and reports never depend on a particular API's field names.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass
class Segment:
    """One transcript utterance. Times are milliseconds from the recording start."""

    speaker: str
    text: str
    start_ms: int
    end_ms: int

    @property
    def duration_ms(self) -> int:
        return max(0, self.end_ms - self.start_ms)


@dataclass
class Recording:
    """A recording's metadata (what the list endpoint returns)."""

    id: str
    title: str
    start_time: datetime  # timezone-aware, UTC
    duration_ms: int
    has_transcript: bool = False
    has_summary: bool = False
    filesize: int | None = None
    tags: list[str] = field(default_factory=list)
    version: str | None = None  # changes when the recording is edited; used for cache invalidation

    @property
    def duration_s(self) -> float:
        return self.duration_ms / 1000

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["start_time"] = self.start_time.isoformat()
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Recording":
        d = dict(d)
        d["start_time"] = datetime.fromisoformat(d["start_time"])
        return cls(**d)


@dataclass
class OutlineItem:
    title: str
    start_ms: int | None = None


@dataclass
class RecordingDetail:
    """A recording with its content: transcript, AI summary and outline."""

    recording: Recording
    segments: list[Segment] = field(default_factory=list)
    summary_markdown: str = ""
    outline: list[OutlineItem] = field(default_factory=list)
    language: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "recording": self.recording.to_dict(),
            "segments": [asdict(s) for s in self.segments],
            "summary_markdown": self.summary_markdown,
            "outline": [asdict(o) for o in self.outline],
            "language": self.language,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "RecordingDetail":
        return cls(
            recording=Recording.from_dict(d["recording"]),
            segments=[Segment(**s) for s in d.get("segments", [])],
            summary_markdown=d.get("summary_markdown", ""),
            outline=[OutlineItem(**o) for o in d.get("outline", [])],
            language=d.get("language"),
        )


def ms_to_datetime(ms: int | float | None) -> datetime:
    if not ms:
        return datetime.fromtimestamp(0, tz=timezone.utc)
    # Accept seconds as well as milliseconds.
    if ms < 10_000_000_000:
        ms *= 1000
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc)
