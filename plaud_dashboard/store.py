"""Local cache of recordings so the dashboard is fast and works offline.

`sync()` pulls the recording list from the connector and downloads details for
anything new or changed. Everything else reads from disk.
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from .connectors import ConnectorError, PlaudConnector
from .models import Recording, RecordingDetail


@dataclass
class SyncResult:
    total: int = 0
    fetched: int = 0
    skipped: int = 0
    errors: list[str] = field(default_factory=list)


class Library:
    def __init__(self, connector: PlaudConnector, data_dir: Path):
        self.connector = connector
        self.root = Path(data_dir) / connector.name
        self.detail_dir = self.root / "recordings"
        self.detail_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    # ----------------------------------------------------------- recordings
    @property
    def _index_path(self) -> Path:
        return self.root / "index.json"

    def recordings(self) -> list[Recording]:
        if not self._index_path.exists():
            return []
        data = json.loads(self._index_path.read_text())
        return [Recording.from_dict(r) for r in data.get("recordings", [])]

    def last_synced(self) -> datetime | None:
        if not self._index_path.exists():
            return None
        ts = json.loads(self._index_path.read_text()).get("synced_at")
        return datetime.fromisoformat(ts) if ts else None

    def _detail_path(self, rid: str) -> Path:
        safe = "".join(c for c in rid if c.isalnum() or c in "-_")
        return self.detail_dir / f"{safe}.json"

    def cached_detail(self, rid: str) -> RecordingDetail | None:
        p = self._detail_path(rid)
        if not p.exists():
            return None
        return RecordingDetail.from_dict(json.loads(p.read_text()))

    def detail(self, rid: str, refresh: bool = False) -> RecordingDetail:
        if not refresh:
            cached = self.cached_detail(rid)
            if cached is not None:
                return cached
        d = self.connector.get_recording(rid)
        self._save_detail(d)
        return d

    def details(self) -> list[RecordingDetail]:
        out = []
        for r in self.recordings():
            d = self.cached_detail(r.id)
            out.append(d if d is not None else RecordingDetail(recording=r))
        return out

    def _save_detail(self, d: RecordingDetail) -> None:
        self._detail_path(d.recording.id).write_text(json.dumps(d.to_dict()))

    # ----------------------------------------------------------------- sync
    def sync(self, full: bool = False, progress: Callable[[int, int, str], None] | None = None) -> SyncResult:
        with self._lock:
            result = SyncResult()
            recs = self.connector.list_recordings()
            result.total = len(recs)
            previous = {r.id: r for r in self.recordings()}
            self._index_path.write_text(json.dumps({
                "synced_at": datetime.now(timezone.utc).isoformat(),
                "recordings": [r.to_dict() for r in recs],
            }))
            for i, r in enumerate(recs):
                if progress:
                    progress(i + 1, len(recs), r.title)
                old = previous.get(r.id)
                cached = self._detail_path(r.id).exists()
                unchanged = (
                    old is not None and cached and old.version == r.version
                    and old.has_transcript == r.has_transcript and old.has_summary == r.has_summary
                )
                if unchanged and not full:
                    result.skipped += 1
                    continue
                try:
                    self._save_detail(self.connector.get_recording(r.id))
                    result.fetched += 1
                except ConnectorError as exc:
                    result.errors.append(f"{r.title}: {exc}")
            # Drop cache files for recordings that no longer exist.
            live = {self._detail_path(r.id).name for r in recs}
            for p in self.detail_dir.glob("*.json"):
                if p.name not in live:
                    p.unlink()
            return result
