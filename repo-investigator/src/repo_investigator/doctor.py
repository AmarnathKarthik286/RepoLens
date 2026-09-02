from __future__ import annotations

import importlib.util
import os
import shutil
import sys


def run_doctor() -> dict[str, object]:
    packages = {
        "langchain": "langchain",
        "langchain-groq": "langchain_groq",
        "langchain-ollama": "langchain_ollama",
        "fastembed": "fastembed",
        "tree-sitter-language-pack": "tree_sitter_language_pack",
        "pathspec": "pathspec",
        "radon": "radon",
    }

    return {
        "python": sys.version.split()[0],
        "packages": {
            name: bool(importlib.util.find_spec(module))
            for name, module in packages.items()
        },
        "groq_key": bool(os.getenv("GROQ_API_KEY")),
        "ollama_cli": bool(shutil.which("ollama")),
        "semgrep": bool(shutil.which("semgrep")),
        "home": (
            os.getenv("REPO_INVESTIGATOR_HOME")
            or "~/.repo-investigator"
        ),
    }