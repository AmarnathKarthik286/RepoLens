from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True, slots=True)
class ScannedFile:
    path: Path
    relative_path: str
    size: int
    language: str | None
    category: str


@dataclass(frozen=True, slots=True)
class Symbol:
    name: str
    kind: str
    path: str
    start_line: int
    end_line: int
    language: str


@dataclass(frozen=True, slots=True)
class CodeChunk:
    text: str
    path: str
    start_line: int
    end_line: int
    language: str | None
    category: str
    symbol: str | None = None
    symbol_kind: str | None = None

    @property
    def citation(self) -> str:
        return f"{self.path}:L{self.start_line}-L{self.end_line}"

    def metadata(self, repository_id: str) -> dict[str, object]:
        return {
            "repository_id": repository_id,
            "path": self.path,
            "start_line": self.start_line,
            "end_line": self.end_line,
            "language": self.language or "unknown",
            "category": self.category,
            "symbol": self.symbol or "",
            "symbol_kind": self.symbol_kind or "",
            "citation": self.citation,
        }


@dataclass(slots=True)
class ScanResult:
    root: Path
    files: list[ScannedFile] = field(default_factory=list)
    skipped: dict[str, int] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)

    @property
    def language_counts(self) -> dict[str, int]:
        result: dict[str, int] = {}
        for file in self.files:
            key = file.language or "Other"
            result[key] = result.get(key, 0) + 1
        return dict(sorted(result.items()))

    @property
    def category_counts(self) -> dict[str, int]:
        result: dict[str, int] = {}
        for file in self.files:
            result[file.category] = result.get(file.category, 0) + 1
        return dict(sorted(result.items()))
