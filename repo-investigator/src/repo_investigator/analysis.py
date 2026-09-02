from __future__ import annotations

import ast
import json
import re
import shutil
import subprocess
from pathlib import Path

from .errors import RepositoryError
from .repository import RepositorySnapshot
from .scanner import RepositoryScanner

_TOKEN = re.compile(r"[A-Za-z_][A-Za-z0-9_./-]*")


class RepositoryTools:
    def __init__(self, snapshot: RepositorySnapshot) -> None:
        self.snapshot = snapshot
        self.root = snapshot.scan.root
        self._files = {f.relative_path: f for f in snapshot.scan.files}

    def summary(self) -> dict[str, object]:
        return {
            "root": str(self.root),
            "files": len(self.snapshot.scan.files),
            "languages": self.snapshot.scan.language_counts,
            "categories": self.snapshot.scan.category_counts,
            "symbols": len(self.snapshot.symbols),
            "scan_errors": len(self.snapshot.scan.errors),
            "skipped": self.snapshot.scan.skipped,
            "citation": "repository-summary",
        }

    def read_file(self, relative_path: str, *, start_line: int = 1, end_line: int | None = None, max_chars: int = 6000) -> dict[str, object]:
        normalized = relative_path.replace("\\", "/").lstrip("/")
        file = self._files.get(normalized)
        if file is None:
            raise RepositoryError(f"File is not part of the safe repository scan: {relative_path}")
        resolved = file.path.resolve()
        if not resolved.is_relative_to(self.root) or resolved.is_symlink():
            raise RepositoryError("Unsafe file path rejected")
        lines = RepositoryScanner.read_text(resolved).splitlines()
        if start_line < 1 or (end_line is not None and end_line < start_line):
            raise ValueError("line range must be positive and end_line must be >= start_line")
        if lines and start_line > len(lines):
            raise ValueError(f"start_line {start_line} is beyond the end of {normalized} ({len(lines)} lines)")
        start = start_line
        end = min(len(lines), end_line or min(len(lines), start + 199))
        text = "\n".join(lines[start - 1:end])
        if len(text) > max_chars:
            text = text[:max_chars] + "\n…[truncated]"
        return {"path": normalized, "start_line": start, "end_line": end, "content": text, "citation": f"{normalized}:L{start}-L{end}"}

    def find_symbol(self, name: str, *, limit: int = 20) -> list[dict[str, object]]:
        needle = name.casefold().strip()
        if not needle:
            return []
        matches = [s for s in self.snapshot.symbols if needle in s.name.casefold()]
        matches.sort(key=lambda s: (0 if s.name.casefold() == needle else 1, s.path, s.start_line))
        return [
            {"name": s.name, "kind": s.kind, "path": s.path, "start_line": s.start_line, "end_line": s.end_line, "citation": f"{s.path}:L{s.start_line}-L{s.end_line}"}
            for s in matches[:limit]
        ]

    def search_code(self, query: str, *, limit: int = 8) -> list[dict[str, object]]:
        q = query.casefold()
        stopwords = {"where", "what", "which", "when", "why", "how", "does", "this", "that", "the", "and", "are", "was", "were", "with", "from", "into", "work", "works", "is", "it", "of", "to", "for", "in", "on", "by", "as", "an", "or", "be", "do"}
        terms = [t.casefold() for t in _TOKEN.findall(query) if len(t) > 1 and t.casefold() not in stopwords]
        implementation_intent = any(marker in q for marker in ("implement", "where is", "where are", "how does", "defined", "handled", "responsible for"))
        expanded = list(terms)
        for term in terms:
            if term.startswith("authenticat"):
                expanded.append("auth")
            if term in {"database", "databases"}:
                expanded.append("db")
            if term.startswith("configur"):
                expanded.append("config")
        terms = list(dict.fromkeys(expanded))
        if not terms:
            return []
        results: list[tuple[float, dict[str, object]]] = []
        for chunk in self.snapshot.chunks:
            hay = chunk.text.casefold()
            path = chunk.path.casefold()
            score = 0.0
            for term in terms:
                occurrences = hay.count(term)
                score += min(occurrences, 4) * 1.0
                if term in path:
                    score += 8.0
                if chunk.symbol and term in chunk.symbol.casefold():
                    score += 7.0
            if chunk.category == "source":
                score += 5.0 if implementation_intent else 1.5
            elif chunk.category == "test":
                score += 1.0 if implementation_intent else 0.75
            elif chunk.category == "documentation":
                score -= 5.0 if implementation_intent else 1.5
            if score > 0:
                preview = chunk.text[:700]
                results.append((score, {
                    "path": chunk.path, "start_line": chunk.start_line, "end_line": chunk.end_line,
                    "symbol": chunk.symbol, "score": round(score, 3), "content": preview,
                    "citation": chunk.citation,
                }))
        results.sort(key=lambda item: (-item[0], item[1]["path"], item[1]["start_line"]))
        return [item for _, item in results[:limit]]

    def complexity(self, *, limit: int = 20) -> list[dict[str, object]]:
        try:
            from radon.complexity import cc_visit
        except Exception:
            return self._complexity_fallback(limit=limit)
        results: list[dict[str, object]] = []
        for file in self.snapshot.scan.files:
            if file.language != "python":
                continue
            try:
                blocks = cc_visit(RepositoryScanner.read_text(file.path))
            except Exception:
                continue
            for block in blocks:
                results.append({"path": file.relative_path, "name": block.name, "complexity": block.complexity, "line": block.lineno, "citation": f"{file.relative_path}:L{block.lineno}"})
        return sorted(results, key=lambda x: (-int(x["complexity"]), str(x["path"])))[:limit]

    def _complexity_fallback(self, *, limit: int) -> list[dict[str, object]]:
        results: list[dict[str, object]] = []
        decision_nodes = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.Try, ast.With, ast.AsyncWith, ast.BoolOp, ast.IfExp, ast.Match)
        for file in self.snapshot.scan.files:
            if file.language != "python":
                continue
            try:
                tree = ast.parse(RepositoryScanner.read_text(file.path))
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    complexity = 1 + sum(1 for child in ast.walk(node) if child is not node and isinstance(child, decision_nodes))
                    results.append({"path": file.relative_path, "name": node.name, "complexity": complexity, "line": node.lineno, "citation": f"{file.relative_path}:L{node.lineno}"})
        return sorted(results, key=lambda x: (-int(x["complexity"]), str(x["path"])))[:limit]

    def security_scan(self, *, limit: int = 40) -> dict[str, object]:
        semgrep = shutil.which("semgrep")
        if semgrep:
            # Semgrep is optional. Timeout and no arbitrary user command keep the tool bounded.
            try:
                proc = subprocess.run(
                    [semgrep, "scan", "--json", "--config", "auto", "--quiet", str(self.root)],
                    capture_output=True, text=True, timeout=120, check=False,
                )
                data = json.loads(proc.stdout or "{}")
                findings = []
                for hit in data.get("results", [])[:limit]:
                    path = Path(hit.get("path", ""))
                    try:
                        rel = path.resolve().relative_to(self.root).as_posix()
                    except Exception:
                        rel = str(path)
                    start = int(hit.get("start", {}).get("line", 1))
                    findings.append({
                        "rule": hit.get("check_id", "semgrep"), "path": rel, "line": start,
                        "message": hit.get("extra", {}).get("message", ""), "severity": hit.get("extra", {}).get("severity", "WARNING"),
                        "citation": f"{rel}:L{start}",
                    })
                return {"engine": "semgrep", "findings": findings, "errors": data.get("errors", []), "citation": "security-scan"}
            except Exception as exc:
                return {"engine": "semgrep", "findings": [], "errors": [str(exc)], "citation": "security-scan"}
        return {"engine": "not-installed", "findings": [], "errors": ["Install the optional 'security' extra to enable Semgrep scanning."], "citation": "security-scan"}
