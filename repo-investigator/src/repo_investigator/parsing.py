from __future__ import annotations

import ast
from pathlib import Path
from typing import Iterable

from .models import ScannedFile, Symbol
from .scanner import RepositoryScanner

# Common Tree-sitter node names. Unknown grammars simply fall back to file chunks.
SYMBOL_NODE_TYPES: dict[str, dict[str, str]] = {
    "python": {"function_definition": "function", "class_definition": "class"},
    "javascript": {"function_declaration": "function", "class_declaration": "class", "method_definition": "method"},
    "typescript": {"function_declaration": "function", "class_declaration": "class", "method_definition": "method", "interface_declaration": "interface", "type_alias_declaration": "type"},
    "tsx": {"function_declaration": "function", "class_declaration": "class", "method_definition": "method", "interface_declaration": "interface", "type_alias_declaration": "type"},
    "java": {"method_declaration": "method", "class_declaration": "class", "interface_declaration": "interface"},
    "go": {"function_declaration": "function", "method_declaration": "method", "type_declaration": "type"},
    "rust": {"function_item": "function", "struct_item": "struct", "enum_item": "enum", "trait_item": "trait", "impl_item": "impl"},
    "c": {"function_definition": "function", "struct_specifier": "struct"},
    "cpp": {"function_definition": "function", "class_specifier": "class", "struct_specifier": "struct"},
    "c_sharp": {"method_declaration": "method", "class_declaration": "class", "interface_declaration": "interface"},
    "ruby": {"method": "method", "class": "class", "module": "module"},
    "php": {"function_definition": "function", "method_declaration": "method", "class_declaration": "class"},
    "kotlin": {"function_declaration": "function", "class_declaration": "class", "object_declaration": "object"},
    "swift": {"function_declaration": "function", "class_declaration": "class", "protocol_declaration": "protocol"},
}


class CodeParser:
    """Tree-sitter first, with a stdlib Python AST fallback.

    Tree-sitter is loaded lazily so scanning/diagnostics still work if optional parser
    installation or a first-use grammar download fails.
    """

    def parse_files(self, files: Iterable[ScannedFile]) -> list[Symbol]:
        symbols: list[Symbol] = []
        for file in files:
            if not file.language or file.category not in {"source", "test"}:
                continue
            symbols.extend(self.parse_file(file))
        return symbols

    def parse_file(self, file: ScannedFile) -> list[Symbol]:
        source = RepositoryScanner.read_text(file.path)
        parsed = self._tree_sitter(file, source)
        if parsed is not None:
            return parsed
        if file.language == "python":
            return self._python_ast(file, source)
        return []

    def _tree_sitter(self, file: ScannedFile, source: str) -> list[Symbol] | None:
        mapping = SYMBOL_NODE_TYPES.get(file.language or "")
        if not mapping:
            return None
        try:
            from tree_sitter_language_pack import get_parser
            parser = get_parser(file.language)
            tree = parser.parse(source.encode("utf-8"))
        except Exception:
            return None

        result: list[Symbol] = []
        stack = [tree.root_node]
        source_bytes = source.encode("utf-8")
        while stack:
            node = stack.pop()
            kind = mapping.get(node.type)
            if kind:
                name = self._node_name(node, source_bytes)
                if name:
                    result.append(Symbol(
                        name=name,
                        kind=kind,
                        path=file.relative_path,
                        start_line=node.start_point[0] + 1,
                        end_line=node.end_point[0] + 1,
                        language=file.language or "unknown",
                    ))
            stack.extend(reversed(list(node.children)))
        return result

    @staticmethod
    def _node_name(node, source: bytes) -> str | None:
        for field in ("name", "declarator"):
            try:
                child = node.child_by_field_name(field)
            except Exception:
                child = None
            if child is not None:
                text = source[child.start_byte:child.end_byte].decode("utf-8", errors="replace").strip()
                if text and len(text) <= 200:
                    return text
        return None

    @staticmethod
    def _python_ast(file: ScannedFile, source: str) -> list[Symbol]:
        try:
            tree = ast.parse(source, filename=file.relative_path)
        except (SyntaxError, ValueError):
            return []
        result: list[Symbol] = []
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                result.append(Symbol(
                    name=node.name,
                    kind="class" if isinstance(node, ast.ClassDef) else "function",
                    path=file.relative_path,
                    start_line=node.lineno,
                    end_line=getattr(node, "end_lineno", node.lineno),
                    language="python",
                ))
        return sorted(result, key=lambda s: (s.start_line, s.name))
