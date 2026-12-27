import pytest
from fastapi.testclient import TestClient

from volstudio import catalog, db, runner
from volstudio.app import app
from volstudio.security import API_TOKEN, TOKEN_HEADER


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATA", tmp_path)
    monkeypatch.setattr(catalog, "refresh", lambda *_: None)
    monkeypatch.setattr(runner, "start", lambda: None)
    monkeypatch.setattr(runner, "shutdown", lambda: None)
    with TestClient(app, headers={TOKEN_HEADER: API_TOKEN}) as client:
        for case in ("a", "b"):
            db.execute("INSERT INTO cases(id,name,path,os,kind,size,created) VALUES(?,?,'img','windows','demo',0,?)",
                       (case, "Test <script>", db.now()))
        for run in ("a1", "a2", "b1"):
            db.execute("""INSERT INTO runs(id,case_id,plugin,params,status,created,started,row_count)
                       VALUES(?,?,'windows.pslist.PsList','{}','completed',?,?,2)""",
                       (run, run[0], db.now(), "2026-10-10T12:00:00+00:00"))
            for idx in (0, 1):
                db.execute("INSERT INTO result_rows VALUES(?,?,0,?)",
                           (run, idx, '{"Name":"~~~~~ <img src=x>","Pid":9007199254740993}'))
        yield client


path = "/api/cases/a/bookmarks"
draft = "/api/cases/a/runs/a1/rows/0/draft"
row = {"run_id": "a1", "row_idx": 0}


def test_draft_isolated_from_exports_and_quick_bookmark(client):
    data = {"note": "draft only", "tags": "#new,", "pinned": True, "color": "amber"}
    assert client.put(draft, json=data).is_success
    assert client.get(path).json() == []
    assert client.get(draft.replace("a1", "a2")).json()["draft"] is None
    assert client.get(draft.replace("/0/", "/1/")).json()["draft"] is None
    other = draft.replace("cases/a", "cases/b")
    assert client.get(other).status_code == client.put(other, json=data).status_code == 404
    assert client.put(draft, json={"note": "x"*20001}).status_code == 422
    assert client.post(path, json=row).is_success
    assert client.get(draft).json()["draft"] == data
    for suffix in ("report", "report.md"):
        assert "draft only" not in client.get("/api/cases/a/" + suffix).text
    assert client.post(path, json={**row, "note": "final"}).is_success
    saved = client.get(draft).json()
    assert saved["draft"] is None and saved["saved"]["note"] == "final"
    assert client.put(draft, json={"note": ""}).is_success
    assert client.get(draft).json()["draft"]["note"] == ""
    assert client.put(draft, json=saved["saved"]).is_success
    assert client.get(draft).json()["draft"] is None


def test_metadata_partial_updates_pin_sort_and_cascades(client):
    fields = {"tags": ["One", "one", "тест/два", "测试"], "pinned": True, "color": "blue", "note": "final"}
    assert client.post(path, json={**row, **fields}).is_success
    assert client.post(path, json={**row, "row_idx": 1}).is_success
    assert client.post(path, json=row).is_success
    item = client.get(path).json()[0]
    assert item["row_idx"] == 0 and item["tags"] == ["One", "тест/два", "测试"]
    assert item["color"] == "blue" and item["pinned"] is True
    for invalid in ({"color": "url()"}, {"tags": ["![image]"]}, {"tags": ["a"*49]}, {"tags": ["a"]*33}):
        assert client.post(path, json={**row, **invalid}).status_code == 422
    assert client.post(path, json={**row, "pinned": False}).is_success
    assert client.get(path).json()[1] == {**item, "pinned": False}
    assert client.delete("/api/bookmarks/" + item["id"]).is_success
    assert not db.all_rows("SELECT * FROM bookmark_labels")
    assert client.put(draft, json={"note": "unsaved"}).is_success
    assert client.delete("/api/runs/a1").is_success
    assert not db.all_rows("SELECT * FROM observation_drafts")


def test_exports_cross_links_provenance_and_escaping(client):
    assert client.post(path, json={**row, "tags": ["α"], "pinned": True, "color": "red"}).is_success
    key = client.get(path).json()[0]["id"]
    link = f"[[#^obs-{key}|PsList · 1]]"
    note = link + "\n<script> ![img](https://example.invalid) [[#^obs-foreign|Other]]"
    assert client.put("/api/cases/a/notebook", json={"text": note}).is_success
    assert client.post(path, json={**row, "row_idx": 1, "note": note}).is_success
    report = client.get("/api/cases/a/report").text
    assert report.count(f'href="#obs-{key}"') == 2 and f'id="obs-{key}"' in report
    assert report.count('href="#run-a1"') == 2 and 'id="run-a1"' in report
    assert "2026-10-10T12:00:00+00:00" in report and '#α' in report
    assert "<img" not in report and "<script>" not in report and 'href="#obs-foreign"' not in report
    md = client.get("/api/cases/a/report.md")
    assert md.headers["content-disposition"].endswith('"case-a.md"')
    assert md.headers["content-type"].startswith("text/markdown")
    assert md.text.count(link) == 2 and f" ^obs-{key}" in md.text
    assert "![img]" not in md.text and "[[#^obs-foreign" not in md.text and "<script>" not in md.text
    assert "~~~~~~json" in md.text and "9007199254740993" in md.text
    assert "SYNTHETIC DEMONSTRATION" in md.text and "#α" in md.text
    assert link not in client.get("/api/cases/b/report.md").text
