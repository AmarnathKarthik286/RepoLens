from __future__ import annotations

import os
from pathlib import Path

import pytest

from repo_investigator.errors import RepositoryError
from repo_investigator.scanner import RepositoryScanner, classify, detect_language


def test_missing_repo_rejected(tmp_path: Path):
    with pytest.raises(RepositoryError):
        RepositoryScanner().scan(tmp_path / "missing")


def test_file_path_rejected(tmp_path: Path):
    p = tmp_path / "a.py"
    p.write_text("x=1")
    with pytest.raises(RepositoryError):
        RepositoryScanner().scan(p)


def test_scans_text_and_skips_binary(tmp_path: Path):
    (tmp_path / "a.py").write_text("def x():\n    return 1\n")
    (tmp_path / "image.bin").write_bytes(b"abc\x00def")
    result = RepositoryScanner().scan(tmp_path)
    assert [f.relative_path for f in result.files] == ["a.py"]
    assert result.skipped["binary"] == 1


def test_skips_ignored_generated_directory(tmp_path: Path):
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "evil.js").write_text("x=1")
    (tmp_path / "main.js").write_text("x=1")
    result = RepositoryScanner().scan(tmp_path)
    assert [f.relative_path for f in result.files] == ["main.js"]


def test_respects_gitignore(tmp_path: Path):
    (tmp_path / ".gitignore").write_text("secret.txt\ncache/\n")
    (tmp_path / "secret.txt").write_text("secret")
    (tmp_path / "ok.txt").write_text("ok")
    (tmp_path / "cache").mkdir()
    (tmp_path / "cache" / "x.txt").write_text("x")
    result = RepositoryScanner().scan(tmp_path)
    paths = {f.relative_path for f in result.files}
    assert "ok.txt" in paths
    assert "secret.txt" not in paths
    assert "cache/x.txt" not in paths


def test_skips_symlink_file(tmp_path: Path):
    target = tmp_path / "target.py"
    target.write_text("x=1")
    link = tmp_path / "link.py"
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("symlinks unavailable")
    result = RepositoryScanner().scan(tmp_path)
    assert "link.py" not in {f.relative_path for f in result.files}


def test_skips_symlink_directory(tmp_path: Path):
    outside = tmp_path.parent / f"outside-{tmp_path.name}"
    outside.mkdir(exist_ok=True)
    (outside / "secret.py").write_text("secret=1")
    link = tmp_path / "linked"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("symlinks unavailable")
    result = RepositoryScanner().scan(tmp_path)
    assert all(not f.relative_path.startswith("linked/") for f in result.files)


def test_large_file_is_skipped(tmp_path: Path):
    (tmp_path / "large.py").write_text("x" * 200)
    result = RepositoryScanner(max_file_bytes=100).scan(tmp_path)
    assert result.files == []
    assert result.skipped["too_large"] == 1


def test_utf16_file_is_text(tmp_path: Path):
    (tmp_path / "utf16.py").write_text("x = 1\n", encoding="utf-16")
    result = RepositoryScanner().scan(tmp_path)
    assert [f.relative_path for f in result.files] == ["utf16.py"]


def test_env_example_is_configuration(tmp_path: Path):
    p = tmp_path / ".env.example"
    p.write_text("A=B")
    result = RepositoryScanner().scan(tmp_path)
    f = next(f for f in result.files if f.relative_path == ".env.example")
    assert f.category == "configuration"


@pytest.mark.parametrize("name,lang", [("x.py","python"),("x.ts","typescript"),("x.tsx","tsx"),("x.go","go"),("Dockerfile","dockerfile")])
def test_language_detection(name: str, lang: str):
    assert detect_language(Path(name)) == lang


def test_test_classification():
    assert classify(Path("tests/test_auth.py")) == "test"


def test_file_count_limit_bounds_scan(tmp_path: Path):
    for i in range(10):
        (tmp_path / f"f{i}.py").write_text("x=1")
    result = RepositoryScanner(max_files=3).scan(tmp_path)
    assert len(result.files) <= 3
    assert result.skipped.get("file_limit", 0) >= 1


def test_total_bytes_limit_bounds_scan(tmp_path: Path):
    for i in range(3):
        (tmp_path / f"f{i}.py").write_text("x" * 40)
    result = RepositoryScanner(max_total_bytes=60).scan(tmp_path)
    assert sum(f.size for f in result.files) <= 60
    assert result.skipped.get("total_bytes_limit", 0) >= 1
