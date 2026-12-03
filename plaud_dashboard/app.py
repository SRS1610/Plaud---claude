"""The web dashboard (FastAPI)."""

from __future__ import annotations

import io
import threading
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from . import config
from .analytics import analyze_library, filter_range
from .charts import library_figures
from .connectors import AuthError, ConnectorError, DemoConnector, PlaudWebConnector, get_connector
from .models import RecordingDetail
from .reports import build_report, make_env, render_report_html, render_report_markdown, slugify
from .store import Library

PKG = Path(__file__).parent
RANGES = {"7": 7, "30": 30, "90": 90, "all": None}


@dataclass
class SyncState:
    running: bool = False
    done: int = 0
    total: int = 0
    current: str = ""
    message: str = ""
    error: str = ""
    finished_at: datetime | None = None


@dataclass
class State:
    settings: config.Settings
    library: Library | None = None
    connector_error: str = ""
    sync: SyncState = field(default_factory=SyncState)


def create_app(settings: config.Settings | None = None) -> FastAPI:
    app = FastAPI(title="Plaud Dashboard", docs_url="/api/docs", redoc_url=None)
    app.mount("/static", StaticFiles(directory=PKG / "static"), name="static")
    env = make_env()
    state = State(settings=settings or config.load_settings())

    # ------------------------------------------------------------ plumbing
    def connect() -> None:
        state.connector_error = ""
        try:
            state.library = Library(get_connector(state.settings), state.settings.data_dir)
        except ConnectorError as exc:
            state.library = None
            state.connector_error = str(exc)
            return
        if state.settings.is_demo and not state.library.recordings():
            state.library.sync()

    def require_library() -> Library:
        if state.library is None:
            raise HTTPException(503, state.connector_error or "Not connected")
        return state.library

    def run_sync(full: bool = False) -> None:
        lib = require_library()
        s = state.sync
        if s.running:
            return
        s.running, s.done, s.total, s.current, s.error, s.message = True, 0, 0, "", "", ""

        def progress(i: int, n: int, title: str) -> None:
            s.done, s.total, s.current = i, n, title

        def work() -> None:
            try:
                res = lib.sync(full=full, progress=progress)
                s.message = (f"Synced {res.total} recordings — {res.fetched} downloaded, "
                             f"{res.skipped} unchanged.")
                if res.errors:
                    s.error = f"{len(res.errors)} failed: " + "; ".join(res.errors[:3])
            except AuthError as exc:
                s.error = str(exc)
            except ConnectorError as exc:
                s.error = str(exc)
            except Exception as exc:  # keep the server alive whatever happens
                s.error = f"Sync failed: {exc}"
            finally:
                s.running = False
                s.finished_at = datetime.now(timezone.utc)

        threading.Thread(target=work, daemon=True).start()

    def render(name: str, request: Request, **ctx) -> HTMLResponse:
        ctx.setdefault("standalone", False)
        ctx.update(request=request, settings=state.settings, sync=state.sync,
                   connector_error=state.connector_error,
                   last_synced=state.library.last_synced() if state.library else None)
        return HTMLResponse(env.get_template(name).render(**ctx))

    @app.middleware("http")
    async def same_origin_posts(request: Request, call_next):
        # The token form lives on localhost; refuse cross-site form posts.
        if request.method == "POST":
            origin = request.headers.get("origin")
            if origin and urlparse(origin).netloc != request.url.netloc:
                return PlainTextResponse("Cross-origin request refused", status_code=403)
        return await call_next(request)

    connect()

    # --------------------------------------------------------------- pages
    @app.get("/", response_class=HTMLResponse)
    def dashboard(request: Request, range: str = "90", q: str = ""):
        if state.library is None:
            return RedirectResponse("/connect", status_code=303)
        days = RANGES.get(range, 90)
        lib = state.library
        recs = filter_range(lib.recordings(), days)
        details = [lib.cached_detail(r.id) or RecordingDetail(recording=r) for r in recs]
        stats = analyze_library(details)
        rows = []
        needle = q.strip().lower()
        for d in details:
            a = stats.by_id[d.recording.id]
            hay = d.recording.title.lower() + " " + " ".join(s.name.lower() for s in a.speakers)
            if needle and needle not in hay:
                continue
            rows.append(a)
        return render("dashboard.html", request, stats=stats, figs=library_figures(stats), rows=rows,
                      range=range if range in RANGES else "90", q=q, synced=bool(lib.last_synced()))

    @app.get("/recordings/{rid}", response_class=HTMLResponse)
    def recording_page(request: Request, rid: str):
        lib = require_library()
        try:
            detail = lib.detail(rid)
        except ConnectorError as exc:
            raise HTTPException(404, str(exc)) from exc
        ctx = build_report(detail)
        ids = [r.id for r in lib.recordings()]
        i = ids.index(rid) if rid in ids else -1
        nav = {
            "newer": ids[i - 1] if i > 0 else None,
            "older": ids[i + 1] if 0 <= i < len(ids) - 1 else None,
        }
        return render("recording.html", request, **ctx, nav=nav,
                      can_audio=isinstance(lib.connector, PlaudWebConnector))

    @app.get("/recordings/{rid}/report.html")
    def report_html(rid: str):
        detail = require_library().detail(rid)
        name = f"{slugify(detail.recording.title, rid)}.html"
        return HTMLResponse(render_report_html(detail, env=env),
                            headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @app.get("/recordings/{rid}/report.md")
    def report_md(rid: str):
        detail = require_library().detail(rid)
        name = f"{slugify(detail.recording.title, rid)}.md"
        return PlainTextResponse(render_report_markdown(detail), media_type="text/markdown",
                                 headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @app.post("/recordings/{rid}/refresh")
    def refresh(rid: str):
        try:
            require_library().detail(rid, refresh=True)
        except ConnectorError as exc:
            raise HTTPException(502, str(exc)) from exc
        return RedirectResponse(f"/recordings/{rid}", status_code=303)

    @app.get("/recordings/{rid}/audio")
    def audio(rid: str):
        lib = require_library()
        try:
            url = lib.connector.get_audio_url(rid)
        except ConnectorError as exc:
            raise HTTPException(502, str(exc)) from exc
        if not url:
            raise HTTPException(404, "Audio is not available for this recording.")
        return RedirectResponse(url, status_code=307)

    @app.get("/reports.zip")
    def reports_zip(range: str = "all"):
        lib = require_library()
        recs = filter_range(lib.recordings(), RANGES.get(range))
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for r in recs:
                d = lib.cached_detail(r.id) or RecordingDetail(recording=r)
                stem = f"{r.start_time.strftime('%Y-%m-%d')}_{slugify(r.title, r.id)}"
                z.writestr(f"{stem}.html", render_report_html(d, env=env))
                z.writestr(f"{stem}.md", render_report_markdown(d))
        return Response(buf.getvalue(), media_type="application/zip",
                        headers={"Content-Disposition": 'attachment; filename="plaud-reports.zip"'})

    # ---------------------------------------------------------------- sync
    @app.post("/sync")
    def sync(full: str = Form("")):
        run_sync(full=bool(full))
        return RedirectResponse("/", status_code=303)

    @app.get("/sync/status")
    def sync_status():
        s = state.sync
        return {"running": s.running, "done": s.done, "total": s.total, "current": s.current,
                "message": s.message, "error": s.error}

    # ------------------------------------------------------------- connect
    @app.get("/connect", response_class=HTMLResponse)
    def connect_page(request: Request, status: str = "", error: str = ""):
        return render("connect.html", request, regions=config.REGIONS, status=status, error=error,
                      has_token=bool(state.settings.token))

    @app.post("/connect")
    def connect_submit(token: str = Form(""), region: str = Form("us")):
        region = region if region in config.REGIONS else "us"
        token = token.strip() or (state.settings.token or "")
        if not token:
            return RedirectResponse("/connect?error=Paste+your+Plaud+token+first.", status_code=303)
        api_base = config.REGIONS[region]
        try:
            msg = PlaudWebConnector(token, api_base).check()
        except ConnectorError as exc:
            from urllib.parse import quote
            return RedirectResponse(f"/connect?error={quote(str(exc))}", status_code=303)
        config.save_token(token, region)
        state.settings = config.Settings(connector="web", token=token.removeprefix("bearer ").strip(),
                                         region=region, api_base=api_base, data_dir=state.settings.data_dir)
        connect()
        run_sync()
        from urllib.parse import quote
        return RedirectResponse(f"/?msg={quote(msg)}", status_code=303)

    @app.post("/connect/demo")
    def use_demo():
        state.settings = config.Settings(connector="demo", token=state.settings.token, region=state.settings.region,
                                         api_base=state.settings.api_base, data_dir=state.settings.data_dir)
        connect()
        return RedirectResponse("/", status_code=303)

    @app.post("/disconnect")
    def disconnect():
        config.clear_token()
        state.settings = config.Settings(connector="demo", token=None, region=state.settings.region,
                                         api_base=state.settings.api_base, data_dir=state.settings.data_dir)
        connect()
        return RedirectResponse("/connect?status=Token+removed.", status_code=303)

    # ----------------------------------------------------------------- api
    @app.get("/api/recordings")
    def api_recordings():
        lib = require_library()
        return [r.to_dict() for r in lib.recordings()]

    @app.get("/api/recordings/{rid}")
    def api_recording(rid: str):
        detail = require_library().detail(rid)
        ctx = build_report(detail)
        a = ctx["a"]
        return JSONResponse({
            "recording": detail.recording.to_dict(),
            "duration_ms": a.duration_ms,
            "speech_ms": a.speech_ms,
            "word_count": a.word_count,
            "words_per_minute": round(a.wpm, 1),
            "balance": round(a.balance, 3),
            "speakers": [{"name": s.name, "talk_ms": s.talk_ms, "share": round(s.share, 4), "words": s.words,
                          "turns": s.turns, "questions": s.questions} for s in a.speakers],
            "keywords": a.keywords,
            "action_items": a.action_items,
            "decisions": a.decisions,
            "questions": [{"ms": q.ms, "speaker": q.speaker, "text": q.text} for q in a.questions],
            "insights": ctx["insights"],
            "summary_markdown": detail.summary_markdown,
        })

    app.state.plaud = state
    return app


def demo_app() -> FastAPI:  # convenience for `uvicorn plaud_dashboard.app:demo_app --factory`
    s = config.load_settings()
    s.connector = "demo"
    return create_app(s)


__all__ = ["create_app", "DemoConnector"]
