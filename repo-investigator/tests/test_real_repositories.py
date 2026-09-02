from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from conftest import FIXTURES
from repo_investigator.analysis import RepositoryTools
from repo_investigator.repository import RepositoryLoader

REPOS = ["flaskr-tdd", "fastAPI-101", "TestVault", "express-api-starter-ts"]


def digest_tree(root: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(x for x in root.rglob("*") if x.is_file() and not x.is_symlink()):
        h.update(p.relative_to(root).as_posix().encode())
        h.update(p.read_bytes())
    return h.hexdigest()


@pytest.mark.parametrize("name", REPOS)
def test_real_repository_load_is_stable_and_read_only(name: str):
    root = FIXTURES / name
    before = digest_tree(root)
    snapshot = RepositoryLoader().load(root)
    after = digest_tree(root)
    assert snapshot.scan.files
    assert snapshot.chunks
    assert before == after
    assert not snapshot.scan.errors


@pytest.mark.parametrize("name", REPOS)
def test_real_repository_tools_do_not_crash(name: str):
    snapshot = RepositoryLoader().load(FIXTURES / name)
    tools = RepositoryTools(snapshot)
    assert tools.summary()["files"] > 0
    assert isinstance(tools.search_code("authentication database API"), list)
    assert isinstance(tools.find_symbol("login"), list)
    assert isinstance(tools.complexity(), list)


def test_fastapi_auth_query_surfaces_source_code():
    snapshot = RepositoryLoader().load(FIXTURES / "fastAPI-101")
    results = RepositoryTools(snapshot).search_code("Where is authentication implemented and how does it work?", limit=8)
    paths = [r["path"] for r in results]
    assert any(p in {"app/auth.py", "app/routers/auth.py", "app/security.py"} for p in paths[:5]), paths


def test_typescript_repo_is_understood_as_typescript():
    snapshot = RepositoryLoader().load(FIXTURES / "express-api-starter-ts")
    assert snapshot.scan.language_counts.get("typescript", 0) > 0
    assert snapshot.chunks
