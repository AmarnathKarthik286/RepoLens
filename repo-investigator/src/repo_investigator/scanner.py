from __future__ import annotations

import fnmatch
import os
from pathlib import Path

from .errors import RepositoryError
from .models import ScanResult, ScannedFile

DEFAULT_IGNORES = {
    ".git", ".hg", ".svn", ".venv", "venv", "env", "node_modules",
    "dist", "build", "target", ".next", ".nuxt", ".idea", ".mypy_cache",
    ".pytest_cache", ".ruff_cache", "__pycache__", "coverage", ".coverage",
}

LANGUAGE_BY_SUFFIX = {
    ".py": "python", ".pyi": "python", ".js": "javascript", ".jsx": "javascript",
    ".ts": "typescript", ".tsx": "tsx", ".java": "java", ".go": "go",
    ".rs": "rust", ".c": "c", ".h": "c", ".cc": "cpp", ".cpp": "cpp",
    ".hpp": "cpp", ".cs": "c_sharp", ".rb": "ruby", ".php": "php",
    ".swift": "swift", ".kt": "kotlin", ".kts": "kotlin", ".scala": "scala",
    ".sh": "bash", ".sql": "sql", ".html": "html", ".css": "css",
    ".vue": "vue", ".svelte": "svelte", ".ex": "elixir", ".exs": "elixir",
}

TEXT_SUFFIXES = set(LANGUAGE_BY_SUFFIX) | {
    ".md", ".mdx", ".rst", ".txt", ".toml", ".yaml", ".yml", ".json",
    ".jsonc", ".ini", ".cfg", ".conf", ".properties", ".xml", ".env",
    ".gitignore", ".dockerignore", ".lock", ".csv",
}

SPECIAL_TEXT_NAMES = {
    "dockerfile", "makefile", "readme", "license", "pyproject.toml", "package.json",
    "requirements.txt", "poetry.lock", "pipfile", "gemfile", "cargo.toml", "go.mod",
    "compose.yaml", "compose.yml", "docker-compose.yml", "docker-compose.yaml",
}


def classify(path: Path) -> str:
    name = path.name.lower()
    parts = {p.lower() for p in path.parts}
    if "test" in parts or "tests" in parts or name.startswith("test_") or name.endswith(".test.ts") or name.endswith(".spec.ts"):
        return "test"
    if name in {"readme", "license"} or path.suffix.lower() in {".md", ".mdx", ".rst"}:
        return "documentation"
    if name in SPECIAL_TEXT_NAMES or name.startswith(".env") or path.suffix.lower() in {".toml", ".yaml", ".yml", ".json", ".ini", ".cfg", ".env"}:
        return "configuration"
    if path.suffix.lower() in LANGUAGE_BY_SUFFIX:
        return "source"
    return "other"


def detect_language(path: Path) -> str | None:
    name = path.name.lower()
    if name == "dockerfile":
        return "dockerfile"
    return LANGUAGE_BY_SUFFIX.get(path.suffix.lower())


def _looks_text(path: Path) -> bool:
    name = path.name.lower()
    return path.suffix.lower() in TEXT_SUFFIXES or name in SPECIAL_TEXT_NAMES or name.startswith(".env") or not path.suffix


class RepositoryScanner:
    def __init__(
        self, *, max_file_bytes: int = 2_000_000, max_files: int = 15_000,
        max_total_bytes: int = 100_000_000, extra_ignores: set[str] | None = None,
    ) -> None:
        if max_file_bytes <= 0 or max_files <= 0 or max_total_bytes <= 0:
            raise ValueError("scanner limits must be positive")
        self.max_file_bytes = max_file_bytes
        self.max_files = max_files
        self.max_total_bytes = max_total_bytes
        self.ignore_names = DEFAULT_IGNORES | set(extra_ignores or ())

    def validate_root(self, root: str | Path) -> Path:
        candidate = Path(root).expanduser()
        try:
            resolved = candidate.resolve(strict=True)
        except (OSError, RuntimeError) as exc:
            raise RepositoryError(f"Repository path does not exist or cannot be resolved: {candidate}") from exc
        if not resolved.is_dir():
            raise RepositoryError(f"Repository path is not a directory: {resolved}")
        return resolved

    def scan(self, root: str | Path) -> ScanResult:
        resolved = self.validate_root(root)
        result = ScanResult(root=resolved)
        gitignore = self._load_gitignore(resolved)

        def onerror(exc: OSError) -> None:
            result.errors.append(str(exc))

        seen_files = 0
        accepted_bytes = 0
        limit_reached = False
        for dirpath, dirnames, filenames in os.walk(resolved, topdown=True, followlinks=False, onerror=onerror):
            if limit_reached:
                dirnames[:] = []
                break
            current = Path(dirpath)
            kept_dirs: list[str] = []
            for dirname in dirnames:
                child = current / dirname
                rel = child.relative_to(resolved).as_posix() + "/"
                if dirname in self.ignore_names or child.is_symlink() or self._ignored(rel, gitignore):
                    result.skipped["directory"] = result.skipped.get("directory", 0) + 1
                    continue
                kept_dirs.append(dirname)
            dirnames[:] = kept_dirs

            for filename in filenames:
                seen_files += 1
                if seen_files > self.max_files:
                    result.skipped["file_limit"] = result.skipped.get("file_limit", 0) + 1
                    dirnames[:] = []
                    limit_reached = True
                    break
                path = current / filename
                rel = path.relative_to(resolved).as_posix()
                try:
                    if path.is_symlink() or not path.is_file():
                        result.skipped["special"] = result.skipped.get("special", 0) + 1
                        continue
                    if self._ignored(rel, gitignore):
                        result.skipped["ignored"] = result.skipped.get("ignored", 0) + 1
                        continue
                    size = path.stat().st_size
                    if size > self.max_file_bytes:
                        result.skipped["too_large"] = result.skipped.get("too_large", 0) + 1
                        continue
                    if accepted_bytes + size > self.max_total_bytes:
                        result.skipped["total_bytes_limit"] = result.skipped.get("total_bytes_limit", 0) + 1
                        continue
                    if not _looks_text(path) or self._is_binary(path):
                        result.skipped["binary"] = result.skipped.get("binary", 0) + 1
                        continue
                    result.files.append(
                        ScannedFile(
                            path=path,
                            relative_path=rel,
                            size=size,
                            language=detect_language(path),
                            category=classify(path),
                        )
                    )
                    accepted_bytes += size
                except (OSError, PermissionError) as exc:
                    result.errors.append(f"{rel}: {exc}")
        result.files.sort(key=lambda f: f.relative_path)
        return result

    @staticmethod
    def _is_binary(path: Path) -> bool:
        try:
            sample = path.read_bytes()[:8192]
        except OSError:
            return True
        if not sample:
            return False
        if sample.startswith((b"\xff\xfe", b"\xfe\xff")):
            return False
        if b"\x00" in sample:
            return True
        try:
            sample.decode("utf-8")
            return False
        except UnicodeDecodeError:
            # Many source files are valid legacy/UTF-16 text. Reject only when the sample
            # contains a high proportion of control bytes.
            controls = sum(1 for b in sample if b < 9 or 13 < b < 32)
            return controls / max(1, len(sample)) > 0.15

    @staticmethod
    def read_text(path: Path) -> str:
        data = path.read_bytes()
        for encoding in ("utf-8", "utf-8-sig", "utf-16", "cp1252", "latin-1"):
            try:
                return data.decode(encoding)
            except UnicodeDecodeError:
                continue
        return data.decode("utf-8", errors="replace")

    @staticmethod
    def _load_gitignore(root: Path):
        ignore_file = root / ".gitignore"
        if not ignore_file.is_file():
            return None
        try:
            import pathspec
            lines = ignore_file.read_text(encoding="utf-8", errors="replace").splitlines()
            gitignore_cls = getattr(pathspec, "GitIgnoreSpec", None)
            if gitignore_cls is not None:
                return gitignore_cls.from_lines(lines)
            return pathspec.PathSpec.from_lines("gitwildmatch", lines)
        except Exception:
            patterns = [line.strip() for line in ignore_file.read_text(encoding="utf-8", errors="replace").splitlines() if line.strip() and not line.lstrip().startswith("#")]
            return patterns

    @staticmethod
    def _ignored(relative: str, spec) -> bool:
        if spec is None:
            return False
        if hasattr(spec, "match_file"):
            return bool(spec.match_file(relative))
        return any(fnmatch.fnmatch(relative, p.rstrip("/")) or fnmatch.fnmatch(relative, p) for p in spec)
