from __future__ import annotations

import json
from pathlib import Path

from repo_investigator.cli import main
from repo_investigator.doctor import run_doctor


def test_doctor_shape():
    result = run_doctor()
    assert "python" in result and "packages" in result and "groq_key" in result


def test_cli_scan(tmp_path: Path, capsys):
    (tmp_path / "a.py").write_text("def x(): pass\n")
    assert main(["scan", str(tmp_path), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["files"] == 1
    assert data["symbols"] >= 1


def test_cli_bad_path_is_clean(tmp_path: Path, capsys):
    assert main(["scan", str(tmp_path / "missing")]) == 2
    err = capsys.readouterr().err
    assert "error:" in err.lower()
    assert "Traceback" not in err


def test_cli_tool_search(tmp_path: Path, capsys):
    (tmp_path / "auth.py").write_text("def login(): pass\n")
    assert main(["tool", str(tmp_path), "search", "login"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data[0]["path"] == "auth.py"


def test_cli_index_delegates_to_hybrid_index(tmp_path: Path, capsys, monkeypatch):
    (tmp_path / "a.py").write_text("x=1\n")
    class FakeIndex:
        def __init__(self, snap):
            self.base = tmp_path / "external-index"
        def build(self, force=False):
            assert force is True
    monkeypatch.setattr("repo_investigator.cli.HybridIndex", FakeIndex)
    assert main(["index", str(tmp_path), "--force"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["status"] == "ready"


def test_cli_ask_delegates_to_agent(tmp_path: Path, capsys, monkeypatch):
    (tmp_path / "a.py").write_text("x=1\n")
    monkeypatch.setattr("repo_investigator.cli.ask", lambda snap, q, provider, model: "Answer [a.py:L1-L1]")
    assert main(["ask", str(tmp_path), "what?", "--provider", "groq"]) == 0
    assert "[a.py:L1-L1]" in capsys.readouterr().out
