from fastapi.testclient import TestClient

from plaud_dashboard.app import create_app
from plaud_dashboard.config import Settings


def client(tmp_path):
    s = Settings(connector="demo", token=None, region="us", api_base="https://api.plaud.ai", data_dir=tmp_path)
    return TestClient(create_app(s))


def test_pages(tmp_path):
    c = client(tmp_path)
    r = c.get("/")
    assert r.status_code == 200 and "Hours recorded per week" in r.text
    rid = c.get("/api/recordings").json()[0]["id"]
    assert "Who spoke when" in c.get(f"/recordings/{rid}").text
    md = c.get(f"/recordings/{rid}/report.md")
    assert md.status_code == 200 and md.headers["content-disposition"].startswith("attachment")
    assert c.get(f"/recordings/{rid}/report.html").status_code == 200
    assert c.get("/reports.zip").headers["content-type"] == "application/zip"
    assert c.get("/connect").status_code == 200
    assert c.get("/?range=7&q=lecture").status_code == 200
    assert "insights" in c.get(f"/api/recordings/{rid}").json()


def test_cross_origin_post_refused(tmp_path):
    c = client(tmp_path)
    r = c.post("/connect", data={"token": "x"}, headers={"origin": "https://evil.example"})
    assert r.status_code == 403
