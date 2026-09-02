from __future__ import annotations

from pathlib import Path

from repo_investigator.chunking import RepositoryChunker
from repo_investigator.models import ScannedFile
from repo_investigator.parsing import CodeParser


def scanned(path: Path, language="python") -> ScannedFile:
    return ScannedFile(path=path, relative_path=path.name, size=path.stat().st_size, language=language, category="source")


def test_python_ast_fallback_extracts_symbols(monkeypatch, tmp_path: Path):
    p = tmp_path / "mod.py"
    p.write_text("class A:\n    def m(self):\n        return 1\n\ndef f(x):\n    return x\n")
    parser = CodeParser()
    monkeypatch.setattr(parser, "_tree_sitter", lambda file, source: None)
    symbols = parser.parse_file(scanned(p))
    assert {(s.name, s.kind) for s in symbols} >= {("A", "class"), ("m", "function"), ("f", "function")}


def test_python_syntax_error_degrades_gracefully(monkeypatch, tmp_path: Path):
    p = tmp_path / "bad.py"
    p.write_text("def broken(:\n")
    parser = CodeParser()
    monkeypatch.setattr(parser, "_tree_sitter", lambda file, source: None)
    assert parser.parse_file(scanned(p)) == []


def test_unsupported_language_can_have_no_symbols(tmp_path: Path):
    p = tmp_path / "notes.xyz"
    p.write_text("hello")
    f = ScannedFile(p, p.name, p.stat().st_size, "unknown", "source")
    assert CodeParser().parse_file(f) == []


def test_chunk_provenance_and_symbol(tmp_path: Path, monkeypatch):
    p = tmp_path / "a.py"
    p.write_text("def hello(name):\n    return f'hi {name}'\n\nx=1\n")
    parser = CodeParser()
    monkeypatch.setattr(parser, "_tree_sitter", lambda file, source: None)
    f = scanned(p)
    symbols = parser.parse_file(f)
    chunks = RepositoryChunker(max_lines=10, overlap_lines=2).chunk([f], symbols)
    symbol_chunk = next(c for c in chunks if c.symbol == "hello")
    assert symbol_chunk.citation == "a.py:L1-L2"
    assert "return" in symbol_chunk.text


def test_chunker_bounds_long_lines(tmp_path: Path):
    p = tmp_path / "a.js"
    p.write_text("x=" + "a" * 9000)
    f = scanned(p, "javascript")
    chunks = RepositoryChunker(max_lines=10, overlap_lines=2, max_chars=1000).chunk([f], [])
    assert max(len(c.text) for c in chunks) < 1100


def test_invalid_chunk_limits():
    import pytest
    with pytest.raises(ValueError):
        RepositoryChunker(max_lines=10, overlap_lines=10)


def test_tree_sitter_path_extracts_symbol(monkeypatch, tmp_path: Path):
    import sys, types
    source = "def hello():\n    pass\n"
    p = tmp_path / "a.py"
    p.write_text(source)
    name_start = source.index("hello")

    class NameNode:
        start_byte = name_start
        end_byte = name_start + 5

    class FnNode:
        type = "function_definition"
        start_point = (0, 0)
        end_point = (1, 8)
        children = []
        def child_by_field_name(self, field):
            return NameNode() if field == "name" else None

    class Root:
        type = "module"
        start_point = (0, 0)
        end_point = (1, 8)
        children = [FnNode()]
        def child_by_field_name(self, field): return None

    class Parser:
        def parse(self, data): return types.SimpleNamespace(root_node=Root())

    mod = types.ModuleType("tree_sitter_language_pack")
    mod.get_parser = lambda language: Parser()
    monkeypatch.setitem(sys.modules, "tree_sitter_language_pack", mod)
    symbols = CodeParser().parse_file(scanned(p))
    assert [(s.name, s.kind, s.start_line) for s in symbols] == [("hello", "function", 1)]
