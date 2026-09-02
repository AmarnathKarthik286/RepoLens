from __future__ import annotations

import os

from .errors import DependencyUnavailable


def create_chat_model(provider: str = "groq", model: str | None = None):
    provider = provider.strip().lower()
    if provider == "groq":
        if not os.getenv("GROQ_API_KEY"):
            raise DependencyUnavailable("GROQ_API_KEY is not set")
        try:
            from langchain_groq import ChatGroq
        except ImportError as exc:
            raise DependencyUnavailable("Groq provider requires langchain-groq") from exc
        selected = model or os.getenv("REPO_INVESTIGATOR_GROQ_MODEL", "qwen/qwen3.6-27b")
        kwargs = dict(model=selected, temperature=0.2, max_tokens=4000, timeout=120, max_retries=2)
        if selected.startswith("qwen/"):
            kwargs["reasoning_format"] = "hidden"
        return ChatGroq(**kwargs)
    if provider == "ollama":
        try:
            from langchain_ollama import ChatOllama
        except ImportError as exc:
            raise DependencyUnavailable("Ollama provider requires langchain-ollama") from exc
        return ChatOllama(model=model or os.getenv("REPO_INVESTIGATOR_OLLAMA_MODEL", "qwen3:8b"), temperature=0.2)
    raise ValueError("provider must be 'groq' or 'ollama'")
