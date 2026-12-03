"""Command line: `plaud-dash serve | sync | list | report | login`."""

from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

from . import config
from .analytics import fmt_duration
from .connectors import ConnectorError, PlaudWebConnector, get_connector
from .models import RecordingDetail
from .reports import write_reports
from .store import Library


def _library(args) -> Library:
    s = config.load_settings()
    if getattr(args, "demo", False):
        s.connector = "demo"
    return Library(get_connector(s), s.data_dir)


def cmd_serve(args) -> None:
    import uvicorn

    from .app import create_app

    s = config.load_settings()
    if args.demo:
        s.connector = "demo"
    print(f"Plaud Dashboard → http://{args.host}:{args.port}  ({'demo data' if s.is_demo else 'Plaud ' + s.region})")
    uvicorn.run(create_app(s), host=args.host, port=args.port, log_level="warning")


def cmd_login(args) -> None:
    token = args.token or getpass.getpass("Paste your Plaud token (input hidden): ")
    region = args.region
    try:
        msg = PlaudWebConnector(token.strip().removeprefix("bearer ").strip(), config.REGIONS[region]).check()
    except ConnectorError as exc:
        sys.exit(f"Could not connect: {exc}")
    config.save_token(token, region)
    print(msg)
    print(f"Token saved to {config.TOKEN_FILE}")


def cmd_sync(args) -> None:
    lib = _library(args)

    def progress(i, n, title):
        print(f"\r[{i}/{n}] {title[:60]:<60}", end="", flush=True)

    try:
        res = lib.sync(full=args.full, progress=progress)
    except ConnectorError as exc:
        sys.exit(f"\nSync failed: {exc}")
    print(f"\nSynced {res.total} recordings: {res.fetched} downloaded, {res.skipped} unchanged.")
    for e in res.errors:
        print(f"  ! {e}")


def cmd_list(args) -> None:
    lib = _library(args)
    recs = lib.recordings()
    if not recs:
        print("No recordings cached. Run `plaud-dash sync` first.")
        return
    for r in recs:
        flags = ("T" if r.has_transcript else "-") + ("S" if r.has_summary else "-")
        print(f"{r.start_time:%Y-%m-%d %H:%M}  {fmt_duration(r.duration_ms):>8}  {flags}  {r.id}  {r.title}")


def cmd_report(args) -> None:
    lib = _library(args)
    if not lib.recordings():
        lib.sync()
    if args.all:
        details = [lib.cached_detail(r.id) or RecordingDetail(recording=r) for r in lib.recordings()]
    elif args.ids:
        try:
            details = [lib.detail(i) for i in args.ids]
        except ConnectorError as exc:
            sys.exit(str(exc))
    else:
        sys.exit("Give one or more recording IDs, or --all. See `plaud-dash list` for IDs.")
    formats = tuple(args.format.split(","))
    paths = write_reports(details, Path(args.out), formats)
    print(f"Wrote {len(paths)} files to {Path(args.out).resolve()}")


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="plaud-dash", description="Plaud recordings dashboard and reports")
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("serve", help="Run the web dashboard")
    sp.add_argument("--host", default="127.0.0.1")
    sp.add_argument("--port", type=int, default=8000)
    sp.add_argument("--demo", action="store_true", help="Use sample data")
    sp.set_defaults(func=cmd_serve)

    sp = sub.add_parser("login", help="Save and test your Plaud token")
    sp.add_argument("--region", choices=list(config.REGIONS), default="us")
    sp.add_argument("--token", help="Token (omit to be prompted without echo)")
    sp.set_defaults(func=cmd_login)

    sp = sub.add_parser("sync", help="Download recordings, transcripts and summaries")
    sp.add_argument("--full", action="store_true", help="Re-download everything")
    sp.add_argument("--demo", action="store_true")
    sp.set_defaults(func=cmd_sync)

    sp = sub.add_parser("list", help="List cached recordings")
    sp.add_argument("--demo", action="store_true")
    sp.set_defaults(func=cmd_list)

    sp = sub.add_parser("report", help="Write per-recording reports (HTML and/or Markdown)")
    sp.add_argument("ids", nargs="*")
    sp.add_argument("--all", action="store_true")
    sp.add_argument("--out", default="reports")
    sp.add_argument("--format", default="html,md", help="Comma-separated: html,md")
    sp.add_argument("--demo", action="store_true")
    sp.set_defaults(func=cmd_report)

    args = p.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
