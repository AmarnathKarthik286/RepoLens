from __future__ import annotations

from pathlib import Path

import pytest

from repo_investigator.analysis import RepositoryTools
from repo_investigator.errors import RepositoryError
from repo_investigator.repository import RepositoryLoader


def make_repo(tmp_path: Path):
    (tmp_path / "auth.py").write_text("def get_current_user(token):\n    return token\n")
    (tmp_path / "README.md").write_text("Authentication authentication authentication documentation only.\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_auth.py").write_text("from auth import get_current_user\n")
    return RepositoryLoader().load(tmp_path)


def test_summary(tmp_path: Path):
    tools = RepositoryTools(make_repo(tmp_path))
    summary = tools.summary()
    assert summary["files"] == 3
    assert summary["languages"]["python"] == 2


def test_symbol_lookup(tmp_path: Path):
    tools = RepositoryTools(make_repo(tmp_path))
    matches = tools.find_symbol("get_current_user")
    assert matches[0]["path"] == "auth.py"
    assert matches[0]["citation"].startswith("auth.py:L")


def test_lexical_search_prioritizes_implementation(tmp_path: Path):
    tools = RepositoryTools(make_repo(tmp_path))
    results = tools.search_code("Where is authentication implemented?")
    assert results
    assert results[0]["path"] == "auth.py"


def test_safe_read_file(tmp_path: Path):
    tools = RepositoryTools(make_repo(tmp_path))
    result = tools.read_file("auth.py", start_line=1, end_line=1)
    assert result["citation"] == "auth.py:L1-L1"


def test_path_traversal_rejected(tmp_path: Path):
    tools = RepositoryTools(make_repo(tmp_path))
    with pytest.raises(RepositoryError):
        tools.read_file("../outside.txt")


def test_unknown_file_rejected(tmp_path: Path):
    tools = RepositoryTools(make_repo(tmp_path))
    with pytest.raises(RepositoryError):
        tools.read_file("missing.py")


def test_complexity_fallback(tmp_path: Path, monkeypatch):
    snapshot = make_repo(tmp_path)
    tools = RepositoryTools(snapshot)
    # Radon may or may not be installed; either path must be stable.
    results = tools.complexity()
    assert isinstance(results, list)


def test_security_without_semgrep_is_clear(tmp_path: Path, monkeypatch):
    snapshot = make_repo(tmp_path)
    monkeypatch.setattr("repo_investigator.analysis.shutil.which", lambda _: None)
    result = RepositoryTools(snapshot).security_scan()
    assert result["engine"] == "not-installed"
    assert result["errors"]


def test_invalid_read_line_range_rejected(tmp_path: Path):
    tools = RepositoryTools(make_repo(tmp_path))
    with pytest.raises(ValueError):
        tools.read_file("auth.py", start_line=3, end_line=2)
    with pytest.raises(ValueError):
        tools.read_file("auth.py", start_line=999)


def test_semgrep_results_are_normalized(tmp_path: Path, monkeypatch):
    import json, types
    snap = make_repo(tmp_path)
    monkeypatch.setattr("repo_investigator.analysis.shutil.which", lambda _: "/usr/bin/semgrep")
    payload = {
        "results": [{
            "check_id": "python.lang.security.audit.eval-detected",
            "path": str(tmp_path / "auth.py"),
            "start": {"line": 1},
            "extra": {"message": "test finding", "severity": "WARNING"},
        }],
        "errors": [],
    }
    monkeypatch.setattr(
        "repo_investigator.analysis.subprocess.run",
        lambda *a, **k: types.SimpleNamespace(stdout=json.dumps(payload)),
    )
    result = RepositoryTools(snap).security_scan()
    assert result["engine"] == "semgrep"
    assert result["findings"][0]["citation"] == "auth.py:L1"
