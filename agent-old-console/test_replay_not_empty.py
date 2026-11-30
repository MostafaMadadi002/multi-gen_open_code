"""Invariant: finished runs must never have empty replay."""

from __future__ import annotations

import json
from pathlib import Path

from agent.console.store import RUNS_DIR, append_event, list_events, new_run_id, write_meta


def test_finished_run_replay_not_empty(tmp_path, monkeypatch):
    monkeypatch.setattr("agent.console.store.RUNS_DIR", tmp_path / "runs")
    run_id = new_run_id()
    write_meta(run_id, {"id": run_id, "status": "finished", "prompt": "x"})
    # missing events → must be detectable
    events = list_events(run_id)
    assert events == []
    # after appending, not empty
    append_event(run_id, {"kind": "done", "status": "ok"})
    assert len(list_events(run_id)) >= 1


def test_api_rejects_empty_finished_replay(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from agent.console import app as console_app
    from agent.console import store as store_mod

    monkeypatch.setattr(store_mod, "RUNS_DIR", tmp_path / "runs")
    run_id = "emptyfinished"
    (tmp_path / "runs" / run_id).mkdir(parents=True)
    meta = {"id": run_id, "status": "finished", "prompt": "x"}
    (tmp_path / "runs" / run_id / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    # no events.jsonl
    client = TestClient(console_app.app)
    r = client.get(f"/api/runs/{run_id}")
    assert r.status_code == 500
    assert "empty" in r.text.lower()
