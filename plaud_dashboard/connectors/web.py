"""Connector for your own Plaud account, via the API behind web.plaud.ai.

Plaud does not publish a public REST API for reading your recordings. This
connector uses the same endpoints the Plaud web app uses, authenticated with the
bearer token from your logged-in browser session. Because these endpoints are
private, Plaud can change them without notice; every parser below is written
defensively so that a missing or renamed field degrades gracefully instead of
crashing the dashboard.
"""

from __future__ import annotations

import json
import random
import time
from typing import Any

import httpx

from ..models import OutlineItem, Recording, RecordingDetail, Segment, ms_to_datetime
from .base import AuthError, ConnectorError, PlaudConnector

PAGE_SIZE = 100

BROWSER_HEADERS = {
    "Origin": "https://web.plaud.ai",
    "Referer": "https://web.plaud.ai/",
    "app-platform": "web",
    "edit-from": "web",
    "Accept": "application/json, text/plain, */*",
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
        "(KHTML, like Gecko) Version/17.4 Safari/605.1.15"
    ),
}


class PlaudWebConnector(PlaudConnector):
    name = "web"

    def __init__(self, token: str, api_base: str = "https://api.plaud.ai", timeout: float = 30.0,
                 transport: httpx.BaseTransport | None = None):
        if not token:
            raise AuthError("No Plaud token configured. Add one on the Connect page or set PLAUD_TOKEN.")
        self.api_base = api_base.rstrip("/")
        self._client = httpx.Client(
            timeout=timeout,
            headers={**BROWSER_HEADERS, "Authorization": f"bearer {token}"},
            transport=transport,
        )

    # ------------------------------------------------------------------ http
    def _request(self, method: str, path: str, *, params: dict | None = None,
                 json_body: Any = None, _region_retry: bool = True) -> dict:
        params = {**(params or {}), "r": f"{random.random():.16f}"}
        url = f"{self.api_base}{path}"
        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                resp = self._client.request(method, url, params=params, json=json_body)
            except httpx.HTTPError as exc:  # network problem
                last_exc = exc
                time.sleep(0.5 * (attempt + 1))
                continue
            if resp.status_code in (401, 403):
                raise AuthError(
                    "Plaud rejected the token (HTTP %d). It has probably expired — copy a fresh one "
                    "from web.plaud.ai." % resp.status_code
                )
            if resp.status_code >= 500:
                last_exc = ConnectorError(f"Plaud server error HTTP {resp.status_code}")
                time.sleep(0.5 * (attempt + 1))
                continue
            if resp.status_code >= 400:
                raise ConnectorError(f"Plaud returned HTTP {resp.status_code} for {path}: {resp.text[:200]}")
            try:
                data = resp.json()
            except ValueError as exc:
                raise ConnectorError(f"Plaud returned a non-JSON response for {path}") from exc
            status = data.get("status") if isinstance(data, dict) else None
            if status == -302 or (isinstance(data, dict) and "region" in str(data.get("msg", "")).lower()):
                new_base = _find_region_domain(data)
                if new_base and _region_retry and new_base.rstrip("/") != self.api_base:
                    self.api_base = new_base.rstrip("/")
                    return self._request(method, path, params=params, json_body=json_body, _region_retry=False)
                raise ConnectorError(
                    "Your Plaud account lives in a different region. Set PLAUD_REGION to us, eu or apse1 "
                    "(or PLAUD_API_BASE) to match the API host your browser uses on web.plaud.ai."
                )
            if isinstance(data, dict) and status not in (None, 0, 200):
                msg = data.get("msg") or "unknown error"
                if "token" in str(msg).lower() or "login" in str(msg).lower():
                    raise AuthError(f"Plaud says: {msg}")
                raise ConnectorError(f"Plaud says: {msg} (status {status})")
            return data
        raise ConnectorError(f"Could not reach Plaud at {self.api_base}: {last_exc}")

    # ------------------------------------------------------------------ api
    def list_recordings(self) -> list[Recording]:
        out: list[Recording] = []
        skip = 0
        while True:
            data = self._request("GET", "/file/simple/web", params={
                "skip": skip, "limit": PAGE_SIZE, "is_trash": 0, "sort_by": "start_time", "is_desc": "true",
            })
            items = data.get("data_file_list") or data.get("data") or []
            if isinstance(items, dict):
                items = items.get("data_file_list") or items.get("list") or []
            for item in items:
                if item.get("is_trash") in (1, True):
                    continue
                out.append(parse_recording(item))
            if len(items) < PAGE_SIZE:
                break
            skip += PAGE_SIZE
        out.sort(key=lambda r: r.start_time, reverse=True)
        return out

    def get_recording(self, recording_id: str) -> RecordingDetail:
        data = self._request("POST", "/file/list", json_body=[recording_id])
        items = data.get("data_file_list") or []
        if not items:
            raise ConnectorError(f"Recording {recording_id} was not found.")
        return parse_detail(items[0])

    def get_audio_url(self, recording_id: str) -> str | None:
        data = self._request("GET", f"/file/temp-url/{recording_id}")
        return data.get("temp_url") or (data.get("data") or {}).get("temp_url")

    def check(self) -> str:
        recs = self.list_recordings()
        return f"Connected to {self.api_base} — {len(recs)} recordings found."

    def close(self) -> None:
        self._client.close()


# ---------------------------------------------------------------------- parsing
def _find_region_domain(data: dict) -> str | None:
    payload = data.get("data") if isinstance(data, dict) else None
    if isinstance(payload, dict):
        domains = payload.get("domains") or {}
        api = domains.get("api") if isinstance(domains, dict) else None
        if api:
            return api if api.startswith("http") else f"https://{api}"
    return None


def _maybe_json(value: Any) -> Any:
    if isinstance(value, str):
        s = value.strip()
        if s[:1] in "[{":
            try:
                return json.loads(s)
            except ValueError:
                return value
    return value


def _ms(value: Any) -> int:
    try:
        return int(float(value or 0))
    except (TypeError, ValueError):
        return 0


def parse_recording(item: dict) -> Recording:
    has_t = item.get("is_trans")
    has_s = item.get("is_summary")
    return Recording(
        id=str(item.get("id") or item.get("file_id")),
        title=(item.get("filename") or item.get("name") or "Untitled recording").strip(),
        start_time=ms_to_datetime(item.get("start_time") or item.get("create_time")),
        duration_ms=_ms(item.get("duration")),
        has_transcript=bool(has_t) if has_t is not None else bool(item.get("trans_result")),
        has_summary=bool(has_s) if has_s is not None else bool(item.get("ai_content")),
        filesize=item.get("filesize"),
        tags=[str(t) for t in (item.get("filetag_id_list") or [])],
        version=str(item.get("version_ms") or item.get("edit_time") or item.get("version") or "") or None,
    )


def parse_segments(raw: Any) -> list[Segment]:
    raw = _maybe_json(raw)
    if isinstance(raw, dict):
        raw = raw.get("segments") or raw.get("list") or raw.get("trans_result") or []
    segments: list[Segment] = []
    for s in raw or []:
        if not isinstance(s, dict):
            continue
        text = (s.get("content") or s.get("text") or "").strip()
        if not text:
            continue
        speaker = (s.get("speaker") or s.get("original_speaker") or "Speaker").strip() or "Speaker"
        start, end = _ms(s.get("start_time")), _ms(s.get("end_time"))
        segments.append(Segment(speaker=speaker, text=text, start_ms=start, end_ms=max(end, start)))
    segments.sort(key=lambda s: s.start_ms)
    return segments


def parse_summary(item: dict) -> str:
    candidates = [item.get("ai_content")]
    for entry in item.get("summary_list") or []:
        candidates.append(entry.get("ai_content") or entry.get("content") if isinstance(entry, dict) else entry)
    for c in candidates:
        c = _maybe_json(c)
        if isinstance(c, dict):
            content = c.get("content")
            if isinstance(content, dict):
                content = content.get("markdown")
            c = c.get("markdown") or content or c.get("summary")
        if isinstance(c, str) and c.strip():
            return c.strip()
    return ""


def parse_outline(raw: Any) -> list[OutlineItem]:
    raw = _maybe_json(raw)
    if isinstance(raw, dict):
        raw = raw.get("outline") or raw.get("list") or raw.get("topics") or []
    out: list[OutlineItem] = []
    for o in raw or []:
        if isinstance(o, str):
            out.append(OutlineItem(title=o))
        elif isinstance(o, dict):
            title = o.get("topic") or o.get("title") or o.get("content") or o.get("text")
            if title:
                start = o.get("start_time", o.get("time"))
                out.append(OutlineItem(title=str(title).strip(), start_ms=_ms(start) if start is not None else None))
    return out


def parse_detail(item: dict) -> RecordingDetail:
    rec = parse_recording(item)
    segments = parse_segments(item.get("trans_result"))
    if segments:
        rec.has_transcript = True
        if not rec.duration_ms:
            rec.duration_ms = max(s.end_ms for s in segments)
    summary = parse_summary(item)
    if summary:
        rec.has_summary = True
    lang = None
    extra = item.get("extra_data") or {}
    if isinstance(extra, dict):
        cfg = extra.get("tranConfig") or {}
        lang = cfg.get("language") if isinstance(cfg, dict) else None
    return RecordingDetail(
        recording=rec,
        segments=segments,
        summary_markdown=summary,
        outline=parse_outline(item.get("outline_result")),
        language=lang,
    )
