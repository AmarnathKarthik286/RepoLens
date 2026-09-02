from __future__ import annotations

from collections import defaultdict

from .models import CodeChunk, ScannedFile, Symbol
from .scanner import RepositoryScanner


class RepositoryChunker:
    def __init__(self, *, max_lines: int = 80, overlap_lines: int = 12, max_chars: int = 3500) -> None:
        if max_lines < 10 or overlap_lines < 0 or overlap_lines >= max_lines or max_chars < 500:
            raise ValueError("invalid chunking limits")
        self.max_lines = max_lines
        self.overlap_lines = overlap_lines
        self.max_chars = max_chars

    def chunk(self, files: list[ScannedFile], symbols: list[Symbol]) -> list[CodeChunk]:
        by_path: dict[str, list[Symbol]] = defaultdict(list)
        for symbol in symbols:
            by_path[symbol.path].append(symbol)

        chunks: list[CodeChunk] = []
        for file in files:
            text = RepositoryScanner.read_text(file.path)
            lines = text.splitlines()
            if not lines:
                continue
            covered: list[tuple[int, int]] = []
            for symbol in sorted(by_path.get(file.relative_path, []), key=lambda s: s.start_line):
                start = max(1, symbol.start_line)
                end = min(len(lines), max(start, symbol.end_line))
                body = "\n".join(lines[start - 1:end])
                if len(body) > self.max_chars:
                    # Large symbols are chunked by lines instead of creating huge prompts.
                    chunks.extend(self._line_chunks(file, lines, start, end, symbol))
                else:
                    chunks.append(CodeChunk(body, file.relative_path, start, end, file.language, file.category, symbol.name, symbol.kind))
                covered.append((start, end))

            # Always include file-level chunks. They capture imports/config and context outside symbols.
            chunks.extend(self._line_chunks(file, lines, 1, len(lines), None))
        return self._dedupe(chunks)

    def _line_chunks(self, file: ScannedFile, lines: list[str], start: int, end: int, symbol: Symbol | None) -> list[CodeChunk]:
        result: list[CodeChunk] = []
        step = self.max_lines - self.overlap_lines
        cursor = start
        while cursor <= end:
            chunk_end = min(end, cursor + self.max_lines - 1)
            selected = lines[cursor - 1:chunk_end]
            # Guard long generated/minified lines.
            text = "\n".join(selected)
            if len(text) > self.max_chars:
                text = text[: self.max_chars] + "\n…[truncated]"
            result.append(CodeChunk(
                text=text,
                path=file.relative_path,
                start_line=cursor,
                end_line=chunk_end,
                language=file.language,
                category=file.category,
                symbol=symbol.name if symbol else None,
                symbol_kind=symbol.kind if symbol else None,
            ))
            if chunk_end >= end:
                break
            cursor += step
        return result

    @staticmethod
    def _dedupe(chunks: list[CodeChunk]) -> list[CodeChunk]:
        seen: set[tuple[str, int, int, str | None]] = set()
        result: list[CodeChunk] = []
        for chunk in chunks:
            key = (chunk.path, chunk.start_line, chunk.end_line, chunk.symbol)
            if key not in seen and chunk.text.strip():
                seen.add(key)
                result.append(chunk)
        return result
