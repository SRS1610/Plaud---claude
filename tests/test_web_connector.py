import json

import httpx
import pytest

from plaud_dashboard.connectors.base import AuthError
from plaud_dashboard.connectors.web import PlaudWebConnector, parse_detail


def make(handler, base="https://api.plaud.ai"):
    return PlaudWebConnector("tok123", base, transport=httpx.MockTransport(handler))


def file_item(i, **extra):
    return {"id": f"f{i}", "filename": f"Rec {i}", "start_time": 1_760_000_000_000 + i * 1000,
            "duration": 60_000, "is_trans": 1, "is_summary": 0, **extra}


def test_list_paginates_and_sends_bearer():
    seen = []

    def handler(req: httpx.Request):
        seen.append(req)
        skip = int(req.url.params["skip"])
        n = 100 if skip == 0 else 3
        return httpx.Response(200, json={"status": 0, "data_file_list": [file_item(skip + k) for k in range(n)]})

    recs = make(handler).list_recordings()
    assert len(recs) == 103
    assert seen[0].headers["authorization"] == "bearer tok123"
    assert seen[0].url.path == "/file/simple/web"
    assert recs[0].start_time >= recs[-1].start_time  # newest first
    assert recs[0].has_transcript and not recs[0].has_summary


def test_detail_parses_transcript_summary_and_outline():
    item = file_item(1, trans_result=json.dumps([
        {"speaker": "Speaker 1", "content": "Hello there?", "start_time": 0, "end_time": 1500},
        {"speaker": "Speaker 2", "content": "Hi.", "start_time": 1600, "end_time": 2500},
        {"speaker": "Speaker 2", "content": "", "start_time": 2600, "end_time": 2700},
    ]), ai_content=json.dumps({"markdown": "## Summary\n- point"}),
        outline_result=[{"topic": "Greeting", "start_time": 0}])

    def handler(req):
        assert req.method == "POST" and req.url.path == "/file/list"
        assert json.loads(req.content) == ["f1"]
        return httpx.Response(200, json={"status": 0, "data_file_list": [item]})

    d = make(handler).get_recording("f1")
    assert [s.speaker for s in d.segments] == ["Speaker 1", "Speaker 2"]
    assert d.segments[0].end_ms == 1500
    assert d.summary_markdown.startswith("## Summary")
    assert d.recording.has_summary
    assert d.outline[0].title == "Greeting"


def test_summary_falls_back_to_summary_list():
    d = parse_detail(file_item(2, ai_content="", summary_list=[{"ai_content": "Plain *markdown*"}]))
    assert d.summary_markdown == "Plain *markdown*"


def test_auth_error_on_401():
    with pytest.raises(AuthError):
        make(lambda req: httpx.Response(401, json={})).list_recordings()


def test_region_mismatch_switches_host():
    def handler(req):
        if req.url.host == "api.plaud.ai":
            return httpx.Response(200, json={"status": -302, "msg": "user region mismatch",
                                             "data": {"domains": {"api": "api-euc1.plaud.ai"}}})
        return httpx.Response(200, json={"status": 0, "data_file_list": [file_item(1)]})

    c = make(handler)
    assert len(c.list_recordings()) == 1
    assert c.api_base == "https://api-euc1.plaud.ai"


def test_audio_url():
    c = make(lambda req: httpx.Response(200, json={"status": 0, "temp_url": "https://s3/x.mp3"}))
    assert c.get_audio_url("f1") == "https://s3/x.mp3"
