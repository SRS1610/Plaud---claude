from datetime import datetime, timezone

from plaud_dashboard.analytics import analyze_library, analyze_recording
from plaud_dashboard.connectors.demo import DemoConnector
from plaud_dashboard.models import Recording, RecordingDetail, Segment
from plaud_dashboard.reports import render_report_html, render_report_markdown


def detail(summary=""):
    rec = Recording(id="r1", title="Test", start_time=datetime(2026, 1, 5, 10, tzinfo=timezone.utc),
                    duration_ms=120_000)
    segs = [
        Segment("Ann", "Can we ship this week? I think so.", 0, 30_000),
        Segment("Bob", "I will send the plan by Friday.", 30_000, 40_000),
        Segment("Ann", "Great, that is good progress.", 60_000, 90_000),
    ]
    return RecordingDetail(recording=rec, segments=segs, summary_markdown=summary)


def test_talk_time_questions_and_actions_from_transcript():
    a = analyze_recording(detail())
    ann, bob = a.speakers
    assert (ann.name, ann.talk_ms, ann.slot) == ("Ann", 60_000, 1)
    assert round(ann.share, 2) == 0.86
    assert ann.questions == 1
    assert a.speech_ms == 70_000
    assert a.action_source == "transcript" and any("Friday" in x for x in a.action_items)


def test_actions_prefer_summary_section():
    a = analyze_recording(detail("## Overview\ntext\n## Action items\n- [ ] Bob: send plan\n- Ann: review"))
    assert a.action_source == "summary"
    assert a.action_items == ["Bob: send plan", "Ann: review"]


def test_reports_render():
    d = detail("## Decisions\n- Ship it")
    md = render_report_markdown(d)
    for section in ("# Test", "## Speakers", "## Decisions", "## Transcript", "## Plaud AI summary"):
        assert section in md
    html = render_report_html(d)
    assert "<style>" in html and "/static/" not in html  # standalone, works offline
    assert "Who spoke when" in html


def test_report_without_transcript():
    d = RecordingDetail(recording=detail().recording)
    assert "no transcript" in render_report_html(d).lower()


def test_library_analysis_on_demo():
    c = DemoConnector()
    details = [c.get_recording(r.id) for r in c.list_recordings()]
    lib = analyze_library(details)
    assert lib.count == 28
    assert lib.transcribed < lib.count  # demo includes an untranscribed recording
    assert sum(c for _, c in lib.length_buckets) == lib.count
