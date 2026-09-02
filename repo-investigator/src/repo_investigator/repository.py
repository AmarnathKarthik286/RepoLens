from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from .chunking import RepositoryChunker
from .models import CodeChunk, ScanResult, Symbol
from .parsing import CodeParser
from .scanner import RepositoryScanner


@dataclass(slots=True)
class RepositorySnapshot:
    scan: ScanResult
    symbols: list[Symbol]
    chunks: list[CodeChunk]

    @property
    def repository_id(self) -> str:
        return hashlib.sha256(str(self.scan.root).encode("utf-8")).hexdigest()[:16]

    @property
    def fingerprint(self) -> str:
        h = hashlib.sha256()
        for chunk in self.chunks:
            h.update(chunk.path.encode("utf-8"))
            h.update(str(chunk.start_line).encode("ascii"))
            h.update(str(chunk.end_line).encode("ascii"))
            h.update(chunk.text.encode("utf-8", errors="replace"))
        return h.hexdigest()


class RepositoryLoader:
    def __init__(self, scanner: RepositoryScanner | None = None, parser: CodeParser | None = None, chunker: RepositoryChunker | None = None) -> None:
        self.scanner = scanner or RepositoryScanner()
        self.parser = parser or CodeParser()
        self.chunker = chunker or RepositoryChunker()

    def load(self, root: str | Path) -> RepositorySnapshot:
        scan = self.scanner.scan(root)
        symbols = self.parser.parse_files(scan.files)
        chunks = self.chunker.chunk(scan.files, symbols)
        return RepositorySnapshot(scan=scan, symbols=symbols, chunks=chunks)
