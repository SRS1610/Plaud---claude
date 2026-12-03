# Plaud Dashboard

Connect to your Plaud recordings, see them on a dashboard, and get a report for each recording.

- **Connector.** Pulls your recordings, transcripts (with speakers and timestamps), AI summaries and outlines from your Plaud account and caches them on your computer.
- **Dashboard.** Shows recorded hours per week, when you record (weekday × hour heatmap), recording lengths, top words, who talks most, and a searchable list of recordings filtered by date range.
- **Per-recording report.** Includes key insights, a *who spoke when* timeline, share of talk time, speaking pace, tone over time, most-used words, action items, decisions, outline, the Plaud AI summary, questions asked, and a searchable transcript. You can download each report as a **standalone HTML file** (works offline, prints to PDF) or as **Markdown**.

Every chart has hover tooltips and a data table view, and supports light and dark mode. The charts are plain SVG rendered on the server, so they need no JavaScript library and no CDN.

## Quick start

```bash
pip install -e .            # Python 3.10+
plaud-dash serve --demo     # try it with 28 sample recordings
```

Open http://127.0.0.1:8000.

To use your own recordings, open **Connection** in the app, choose your region and paste your token (see below). You can also use the command line:

```bash
plaud-dash login --region us   # prompts for the token without echoing it, tests it, saves it
plaud-dash sync                # downloads recordings + transcripts + summaries
plaud-dash serve
```

## Getting your token

Plaud doesn't offer a public API for personal recordings yet. This connector uses the same private API as the Plaud web app (`api.plaud.ai`) and authenticates with your browser session's token:

1. Sign in at https://web.plaud.ai.
2. Open the developer tools (F12) and go to the **Network** tab. Reload the page.
3. Click any request to `api.plaud.ai`, `api-euc1.plaud.ai` (EU) or `api-apse1.plaud.ai` (Asia Pacific). The host tells you your region.
4. Copy the `Authorization` request header. The `bearer ` prefix is optional.

Or run `localStorage.getItem("tokenstr")` in the **Console** tab.

The token is saved to `~/.config/plaud-dashboard/token` with owner-only permissions and is sent only to Plaud. Tokens expire. If a sync reports an authentication error, copy a fresh token.

> Because the API is private, Plaud can change it without notice. All parsing is defensive, so a renamed field leaves part of a report empty instead of crashing the app. If syncing breaks, check `plaud_dashboard/connectors/web.py`.

## Configuration

Set these as environment variables or in a `.env` file (see `.env.example`):

| Variable | Default | Meaning |
|---|---|---|
| `PLAUD_CONNECTOR` | `web` if a token is set, otherwise `demo` | Which data source to use |
| `PLAUD_TOKEN` | — | Bearer token (overrides the saved token) |
| `PLAUD_REGION` | `us` | `us`, `eu` or `apse1` |
| `PLAUD_API_BASE` | per region | Full API URL, if you need a custom one |
| `PLAUD_DATA_DIR` | `./data` | Local cache of synced recordings |

## Command line

```bash
plaud-dash serve [--port 8000] [--demo]      # web dashboard (binds to 127.0.0.1)
plaud-dash sync [--full]                     # incremental sync; --full re-downloads everything
plaud-dash list                              # cached recordings with IDs
plaud-dash report <id> [<id> ...] --out reports
plaud-dash report --all --format html,md --out reports
```

You can also download every report as a ZIP from the dashboard (**Download all reports**).

## JSON API

The server also exposes:

- `GET /api/recordings` returns the cached recording list.
- `GET /api/recordings/{id}` returns the analysis for one recording: speakers, talk share, pace, keywords, questions, action items, insights and the summary.
- `GET /api/docs` serves the OpenAPI docs.

## What the report metrics mean

| Metric | How it's calculated |
|---|---|
| Speech % | Time covered by at least one transcript segment, divided by the recording length |
| Pace | Words per minute while speaking. The chart uses fixed windows (30 s to a few minutes, depending on length) |
| Share of talk time | Each speaker's total segment duration, divided by everyone's |
| Balance | Normalised entropy of the talk shares: 1 = perfectly even, 0 = one voice |
| Tone | Positive minus negative words per window, scaled −1…+1. A rough lexicon estimate |
| Action items | Taken from *Action items / Next steps / To-do* sections of the Plaud summary. If there are none, detected in the transcript from phrases like “I will…”, “we need to…”, “follow up” |
| Questions | Sentences ending in “?” with three or more words |

Speaker colours follow the order speakers first appear. Each recording has at most seven colours; any further speakers are grouped under **Other**.

## Project layout

```
plaud_dashboard/
  connectors/     base interface, Plaud web connector, demo connector
  store.py        local cache + incremental sync
  analytics.py    per-recording and library metrics
  charts.py       server-rendered SVG charts
  reports.py      insights, Markdown + standalone HTML reports
  app.py          FastAPI dashboard
  cli.py          plaud-dash command
  templates/ static/
tests/
```

To add another source (for example an official Plaud API once one exists, or a folder of exports), implement `PlaudConnector` (`list_recordings`, `get_recording`, and optionally `get_audio_url`) and register it in `connectors/__init__.py`.

## Development

```bash
pip install -e '.[dev]'
pytest
```
