"""Per-recording reports: plain-language insights, Markdown export, standalone HTML."""

from __future__ import annotations

import re
from pathlib import Path

import markdown as md_lib
from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup

from .analytics import RecordingAnalysis, analyze_recording, fmt_clock, fmt_compact, fmt_duration
from .charts import recording_figures
from .models import RecordingDetail

PKG = Path(__file__).parent


def make_env() -> Environment:
    env = Environment(loader=FileSystemLoader(PKG / "templates"), autoescape=select_autoescape(["html"]))
    env.filters["duration"] = fmt_duration
    env.filters["clock"] = fmt_clock
    env.filters["compact"] = fmt_compact
    env.filters["markdown"] = render_markdown
    env.filters["date"] = lambda d, f="%a %d %b %Y, %H:%M": d.strftime(f)
    return env


def render_markdown(text: str) -> Markup:
    # Plaud summaries are Markdown. Escape raw HTML before rendering.
    safe = text.replace("<", "&lt;").replace(">", "&gt;")
    safe = re.sub(r"^(\s*[-*+]\s+)\[ \]", r"\1☐", safe, flags=re.M)
    safe = re.sub(r"^(\s*[-*+]\s+)\[[xX]\]", r"\1☑", safe, flags=re.M)
    return Markup(md_lib.markdown(safe, extensions=["sane_lists", "tables"]))


def insights(a: RecordingAnalysis) -> list[str]:
    """Plain-language observations shown at the top of each report."""
    out: list[str] = []
    if not a.has_transcript:
        return ["This recording has no transcript yet. Transcribe it in the Plaud app, then sync again."]
    dom = a.dominant_speaker
    if len(a.speakers) >= 2 and dom:
        out.append(f"{dom.name} did most of the talking: {dom.share * 100:.0f}% of talk time "
                   f"across {dom.turns} turns.")
        bal = a.balance
        if bal >= 0.85:
            out.append("The conversation was well balanced between speakers.")
        elif bal < 0.6:
            out.append("The conversation was one-sided; other voices had little airtime.")
    elif dom:
        out.append(f"A single speaker ({dom.name}) — likely a monologue, lecture or voice note.")
    longest = max(a.turns, key=lambda t: t.end_ms - t.start_ms, default=None)
    if longest and longest.end_ms - longest.start_ms >= 45_000:
        out.append(f"Longest uninterrupted stretch: {longest.speaker}, "
                   f"{fmt_duration(longest.end_ms - longest.start_ms)} starting at {fmt_clock(longest.start_ms)}.")
    if a.pace:
        peak = max(a.pace, key=lambda b: b.value)
        out.append(f"Average pace {a.wpm:.0f} words/min while speaking; busiest window at "
                   f"{fmt_clock(peak.start_ms)} ({peak.value:.0f} words/min).")
    if a.silence_pct >= 0.25:
        out.append(f"{a.silence_pct * 100:.0f}% of the recording is silence or background.")
    if a.questions:
        asker = max(a.speakers, key=lambda s: s.questions)
        out.append(f"{len(a.questions)} questions were asked, most by {asker.name} ({asker.questions}).")
    if a.overlaps >= 3:
        out.append(f"Speakers talked over each other {a.overlaps} times.")
    if a.tone:
        weighted = [b for b in a.tone if b.words]
        if weighted:
            avg = sum(b.value * b.words for b in weighted) / sum(b.words for b in weighted)
            mood = "positive" if avg > 0.15 else "negative" if avg < -0.15 else "neutral"
            out.append(f"Overall tone reads as {mood} ({avg:+.2f}).")
    if a.action_items:
        src = "the Plaud summary" if a.action_source == "summary" else "the transcript"
        out.append(f"{len(a.action_items)} action items found in {src}.")
    return out


def build_report(detail: RecordingDetail) -> dict:
    a = analyze_recording(detail)
    return {
        "detail": detail,
        "rec": detail.recording,
        "a": a,
        "figs": recording_figures(a),
        "insights": insights(a),
    }


def render_report_html(detail: RecordingDetail, *, standalone: bool = True, env: Environment | None = None,
                       audio_url: str | None = None) -> str:
    env = env or make_env()
    ctx = build_report(detail)
    ctx.update(
        standalone=standalone,
        inline_css=Markup((PKG / "static" / "style.css").read_text()) if standalone else "",
        inline_js=Markup((PKG / "static" / "app.js").read_text()) if standalone else "",
        audio_url=audio_url,
        nav=None,
    )
    return env.get_template("recording.html").render(**ctx)


def render_report_markdown(detail: RecordingDetail) -> str:
    ctx = build_report(detail)
    a: RecordingAnalysis = ctx["a"]
    rec = detail.recording
    L: list[str] = [f"# {rec.title}", ""]
    L.append(f"*Recorded {rec.start_time.strftime('%A %d %B %Y, %H:%M UTC')} · {fmt_duration(a.duration_ms)}"
             f"{' · ' + str(len(a.speakers)) + ' speakers' if a.speakers else ''}*")
    L += ["", "## At a glance", ""]
    L.append("| Metric | Value |\n|---|---|")
    L.append(f"| Duration | {fmt_duration(a.duration_ms)} |")
    L.append(f"| Speech | {fmt_duration(a.speech_ms)} ({(1 - a.silence_pct) * 100:.0f}%) |")
    L.append(f"| Words | {a.word_count:,} |")
    L.append(f"| Pace | {a.wpm:.0f} words/min |")
    L.append(f"| Questions | {len(a.questions)} |")
    L.append(f"| Action items | {len(a.action_items)} |")
    L += ["", "## Insights", ""] + [f"- {i}" for i in ctx["insights"]]
    if a.speakers:
        L += ["", "## Speakers", "", "| Speaker | Talk time | Share | Words | Turns | Words/min | Questions |",
              "|---|---|---|---|---|---|---|"]
        for s in a.speakers:
            L.append(f"| {s.name} | {fmt_duration(s.talk_ms)} | {s.share * 100:.0f}% | {s.words:,} | {s.turns} | "
                     f"{s.wpm:.0f} | {s.questions} |")
    if a.action_items:
        L += ["", "## Action items", ""] + [f"- [ ] {x}" for x in a.action_items]
    if a.decisions:
        L += ["", "## Decisions", ""] + [f"- {x}" for x in a.decisions]
    if a.outline:
        L += ["", "## Outline", ""]
        L += [f"- {('`' + fmt_clock(o.start_ms) + '` ') if o.start_ms is not None else ''}{o.title}" for o in a.outline]
    if a.keywords:
        L += ["", "## Key terms", "", ", ".join(f"{w} ({n})" for w, n in a.keywords)]
    if a.questions:
        L += ["", "## Questions asked", ""]
        L += [f"- `{fmt_clock(q.ms)}` **{q.speaker}:** {q.text}" for q in a.questions[:40]]
    if detail.summary_markdown:
        body = re.sub(r"^(#{1,5})\s", r"#\1 ", detail.summary_markdown, flags=re.M)  # demote headings
        L += ["", "## Plaud AI summary", "", body]
    if detail.segments:
        L += ["", "## Transcript", ""]
        for t in a.turns:
            L.append(f"**{t.speaker}** `{fmt_clock(t.start_ms)}`  \n{t.text}\n")
    return "\n".join(L).rstrip() + "\n"


def slugify(text: str, fallback: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()[:60]
    return s or fallback


def write_reports(details: list[RecordingDetail], out_dir: Path, formats: tuple[str, ...] = ("html", "md")) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    env = make_env()
    written: list[Path] = []
    for d in details:
        stem = f"{d.recording.start_time.strftime('%Y-%m-%d')}_{slugify(d.recording.title, d.recording.id)}"
        if "html" in formats:
            p = out_dir / f"{stem}.html"
            p.write_text(render_report_html(d, env=env))
            written.append(p)
        if "md" in formats:
            p = out_dir / f"{stem}.md"
            p.write_text(render_report_markdown(d))
            written.append(p)
    return written
