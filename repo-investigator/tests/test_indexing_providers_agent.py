from __future__ import annotations

import json
import os
import sys
import types
from pathlib import Path

import pytest

from repo_investigator.agent import SYSTEM_PROMPT, ask, build_agent
from repo_investigator.errors import DependencyUnavailable
from repo_investigator.indexing import HybridIndex, index_dir
from repo_investigator.providers import create_chat_model
from repo_investigator.repository import RepositoryLoader


def snapshot(tmp_path: Path):
    (tmp_path / "a.py").write_text(
        "def hello():\n    return 'hi'\n"
    )
    return RepositoryLoader().load(tmp_path)


def test_index_location_is_outside_repository(
    tmp_path: Path,
    monkeypatch,
):
    home = tmp_path / "home"
    repo = tmp_path / "repo"
    repo.mkdir()

    snap = snapshot(repo)

    monkeypatch.setenv(
        "REPO_INVESTIGATOR_HOME",
        str(home),
    )

    location = index_dir(snap)

    assert location.is_relative_to(home)
    assert not location.is_relative_to(repo)


def test_groq_requires_key(monkeypatch):
    monkeypatch.delenv(
        "GROQ_API_KEY",
        raising=False,
    )

    with pytest.raises(DependencyUnavailable):
        create_chat_model("groq")


def test_invalid_provider():
    with pytest.raises(ValueError):
        create_chat_model("wat")


def test_groq_uses_langchain_provider_and_hidden_reasoning(
    monkeypatch,
):
    seen = {}

    class FakeChatGroq:
        def __init__(self, **kwargs):
            seen.update(kwargs)

    module = types.ModuleType("langchain_groq")
    module.ChatGroq = FakeChatGroq

    monkeypatch.setitem(
        sys.modules,
        "langchain_groq",
        module,
    )

    monkeypatch.setenv(
        "GROQ_API_KEY",
        "test",
    )

    model = create_chat_model(
        "groq",
        "qwen/qwen3.6-27b",
    )

    assert isinstance(model, FakeChatGroq)
    assert seen["reasoning_format"] == "hidden"
    assert seen["max_retries"] == 2


def test_ollama_uses_langchain_provider(
    monkeypatch,
):
    seen = {}

    class FakeChatOllama:
        def __init__(self, **kwargs):
            seen.update(kwargs)

    module = types.ModuleType("langchain_ollama")
    module.ChatOllama = FakeChatOllama

    monkeypatch.setitem(
        sys.modules,
        "langchain_ollama",
        module,
    )

    model = create_chat_model(
        "ollama",
        "qwen3:14b",
    )

    assert isinstance(model, FakeChatOllama)
    assert seen["model"] == "qwen3:14b"


def install_fake_langchain(monkeypatch):
    captured = {}

    class FakeAgent:
        def invoke(
            self,
            payload,
            config=None,
        ):
            captured["invoke"] = (
                payload,
                config,
            )

            return {
                "messages": [
                    types.SimpleNamespace(
                        content="answer [a.py:L1-L2]"
                    )
                ]
            }

    def create_agent(**kwargs):
        captured.update(kwargs)
        return FakeAgent()

    def tool(fn):
        return fn

    langchain = types.ModuleType("langchain")
    agents = types.ModuleType(
        "langchain.agents"
    )
    tools = types.ModuleType(
        "langchain.tools"
    )

    agents.create_agent = create_agent
    tools.tool = tool

    monkeypatch.setitem(
        sys.modules,
        "langchain",
        langchain,
    )

    monkeypatch.setitem(
        sys.modules,
        "langchain.agents",
        agents,
    )

    monkeypatch.setitem(
        sys.modules,
        "langchain.tools",
        tools,
    )

    return captured


def test_agent_delegates_loop_to_langchain(
    monkeypatch,
    tmp_path: Path,
):
    captured = install_fake_langchain(
        monkeypatch
    )

    fake_model = object()

    fake_index = types.SimpleNamespace(
        search=lambda q, k=8: []
    )

    agent = build_agent(
        snapshot(tmp_path),
        model_instance=fake_model,
        index=fake_index,
    )

    assert agent is not None
    assert captured["model"] is fake_model
    assert len(captured["tools"]) == 7
    assert "UNTRUSTED DATA" in captured["system_prompt"]


def test_system_prompt_requires_claim_grounding():
    assert (
        "Every repository-specific factual claim"
        in SYSTEM_PROMPT
    )

    assert (
        "Never turn an inference into a confirmed fact"
        in SYSTEM_PROMPT
    )

    assert (
        "production-ready"
        in SYSTEM_PROMPT
    )


def test_ask_uses_bounded_recursion(
    monkeypatch,
    tmp_path: Path,
):
    captured = install_fake_langchain(
        monkeypatch
    )

    monkeypatch.setattr(
        "repo_investigator.agent.create_chat_model",
        lambda provider, model: object(),
    )

    monkeypatch.setattr(
        "repo_investigator.agent.HybridIndex",
        lambda snap: types.SimpleNamespace(
            search=lambda q, k=8: []
        ),
    )

    out = ask(
        snapshot(tmp_path),
        "what does this do?",
    )

    assert out.startswith("answer")

    assert (
        captured["invoke"][1]["recursion_limit"]
        == 12
    )


def test_empty_question_rejected(
    tmp_path: Path,
):
    with pytest.raises(ValueError):
        ask(
            snapshot(tmp_path),
            "   ",
        )


def test_snapshot_fingerprint_changes_with_content(
    tmp_path: Path,
):
    repo = tmp_path / "repo2"
    repo.mkdir()

    path = repo / "a.py"

    path.write_text("x=1\n")

    first = (
        RepositoryLoader()
        .load(repo)
        .fingerprint
    )

    path.write_text("x=2\n")

    second = (
        RepositoryLoader()
        .load(repo)
        .fingerprint
    )

    assert first != second


def test_uncited_answer_is_rejected(
    monkeypatch,
    tmp_path: Path,
):
    class FakeAgent:
        def invoke(
            self,
            payload,
            config=None,
        ):
            return {
                "messages": [
                    types.SimpleNamespace(
                        content=(
                            "Authentication is "
                            "in auth.py."
                        )
                    )
                ]
            }

    monkeypatch.setattr(
        "repo_investigator.agent.build_agent",
        lambda *a, **k: FakeAgent(),
    )

    with pytest.raises(
        DependencyUnavailable
    ):
        ask(
            snapshot(tmp_path),
            "where is auth?",
        )


def test_insufficient_answer_can_be_uncited(
    monkeypatch,
    tmp_path: Path,
):
    class FakeAgent:
        def invoke(
            self,
            payload,
            config=None,
        ):
            return {
                "messages": [
                    types.SimpleNamespace(
                        content=(
                            "I cannot determine this "
                            "from the available evidence."
                        )
                    )
                ]
            }

    monkeypatch.setattr(
        "repo_investigator.agent.build_agent",
        lambda *a, **k: FakeAgent(),
    )

    result = ask(
        snapshot(tmp_path),
        "unknown?",
    )

    assert "cannot determine" in result


def install_fake_index_deps(
    monkeypatch,
):
    calls = {
        "add": [],
        "dump": [],
        "load": [],
        "stored": {},
    }

    class Vec:
        def __init__(
            self,
            values,
        ):
            self.values = values

        def tolist(self):
            return list(
                self.values
            )

    class TextEmbedding:
        def __init__(
            self,
            model_name,
        ):
            self.model_name = model_name

        def embed(
            self,
            texts,
        ):
            for text in texts:
                yield Vec(
                    [
                        float(
                            len(text) % 7
                        ),
                        1.0,
                    ]
                )

    class Embeddings:
        pass

    class Document:
        def __init__(
            self,
            page_content,
            metadata=None,
        ):
            self.page_content = page_content
            self.metadata = (
                metadata or {}
            )

    class FakeStore:
        def __init__(
            self,
            embedding=None,
            docs=None,
        ):
            self.embedding = embedding
            self.docs = list(
                docs or []
            )

        def add_documents(
            self,
            docs,
        ):
            docs = list(docs)

            self.docs.extend(
                docs
            )

            calls["add"].append(
                docs
            )

        def dump(
            self,
            path,
        ):
            path_obj = Path(path)

            path_obj.parent.mkdir(
                parents=True,
                exist_ok=True,
            )

            path_obj.write_text(
                "fake-vector-store",
                encoding="utf-8",
            )

            calls["dump"].append(
                path
            )

            calls["stored"][path] = list(
                self.docs
            )

        @classmethod
        def load(
            cls,
            path,
            embedding,
            **kwargs,
        ):
            calls["load"].append(
                path
            )

            docs = calls[
                "stored"
            ].get(path)

            if docs is None:
                raise FileNotFoundError(
                    path
                )

            return cls(
                embedding=embedding,
                docs=docs,
            )

        def similarity_search(
            self,
            query,
            k=4,
        ):
            return self.docs[:k]

    fastembed = types.ModuleType(
        "fastembed"
    )

    fastembed.TextEmbedding = (
        TextEmbedding
    )

    langchain_core = (
        types.ModuleType(
            "langchain_core"
        )
    )

    langchain_core.__path__ = []

    documents_module = (
        types.ModuleType(
            "langchain_core.documents"
        )
    )

    embeddings_module = (
        types.ModuleType(
            "langchain_core.embeddings"
        )
    )

    vectorstores_module = (
        types.ModuleType(
            "langchain_core.vectorstores"
        )
    )

    documents_module.Document = (
        Document
    )

    embeddings_module.Embeddings = (
        Embeddings
    )

    vectorstores_module.InMemoryVectorStore = (
        FakeStore
    )

    monkeypatch.setitem(
        sys.modules,
        "fastembed",
        fastembed,
    )

    monkeypatch.setitem(
        sys.modules,
        "langchain_core",
        langchain_core,
    )

    monkeypatch.setitem(
        sys.modules,
        "langchain_core.documents",
        documents_module,
    )

    monkeypatch.setitem(
        sys.modules,
        "langchain_core.embeddings",
        embeddings_module,
    )

    monkeypatch.setitem(
        sys.modules,
        "langchain_core.vectorstores",
        vectorstores_module,
    )

    return calls


def test_local_index_uses_langchain_inmemory(
    monkeypatch,
    tmp_path: Path,
):
    calls = install_fake_index_deps(
        monkeypatch
    )

    home = (
        tmp_path
        / "home-index"
    )

    repo = (
        tmp_path
        / "repo-index"
    )

    repo.mkdir()

    (
        repo
        / "a.py"
    ).write_text(
        "def hello(): return 1\n"
    )

    snap = (
        RepositoryLoader()
        .load(repo)
    )

    monkeypatch.setenv(
        "REPO_INVESTIGATOR_HOME",
        str(home),
    )

    index = HybridIndex(
        snap
    )

    index.build(
        force=True
    )

    assert calls["add"]
    assert calls["dump"]

    assert (
        index.vector_path.is_file()
    )

    manifest = json.loads(
        index.manifest_path.read_text(
            encoding="utf-8"
        )
    )

    assert (
        manifest["fingerprint"]
        == snap.fingerprint
    )

    assert (
        manifest["chunks"]
        == len(snap.chunks)
    )

    assert (
        manifest["backend"]
        == "langchain-inmemory"
    )


def test_hybrid_index_detects_stale_repository(
    monkeypatch,
    tmp_path: Path,
):
    from repo_investigator.errors import (
        IndexUnavailable,
    )

    install_fake_index_deps(
        monkeypatch
    )

    home = (
        tmp_path
        / "home-stale"
    )

    repo = (
        tmp_path
        / "repo-stale"
    )

    repo.mkdir()

    path = repo / "a.py"

    path.write_text(
        "x=1\n"
    )

    monkeypatch.setenv(
        "REPO_INVESTIGATOR_HOME",
        str(home),
    )

    first = (
        RepositoryLoader()
        .load(repo)
    )

    HybridIndex(
        first
    ).build(
        force=True
    )

    path.write_text(
        "x=2\n"
    )

    second = (
        RepositoryLoader()
        .load(repo)
    )

    with pytest.raises(
        IndexUnavailable
    ):
        HybridIndex(
            second
        ).load()


def test_hybrid_index_search_returns_provenance(
    monkeypatch,
    tmp_path: Path,
):
    install_fake_index_deps(
        monkeypatch
    )

    home = (
        tmp_path
        / "home-search"
    )

    repo = (
        tmp_path
        / "repo-search"
    )

    repo.mkdir()

    (
        repo
        / "a.py"
    ).write_text(
        "def hello(): return 1\n"
    )

    monkeypatch.setenv(
        "REPO_INVESTIGATOR_HOME",
        str(home),
    )

    snap = (
        RepositoryLoader()
        .load(repo)
    )

    index = HybridIndex(
        snap
    )

    index.build(
        force=True
    )

    results = index.search(
        "hello",
        k=2,
    )

    assert results

    assert (
        results[0]["path"]
        == "a.py"
    )

    assert (
        results[0]["citation"]
        .startswith("a.py:L")
    )


def test_groq_model_can_be_configured_by_environment(
    monkeypatch,
):
    seen = {}

    class FakeChatGroq:
        def __init__(
            self,
            **kwargs,
        ):
            seen.update(kwargs)

    module = types.ModuleType(
        "langchain_groq"
    )

    module.ChatGroq = FakeChatGroq

    monkeypatch.setitem(
        sys.modules,
        "langchain_groq",
        module,
    )

    monkeypatch.setenv(
        "GROQ_API_KEY",
        "test",
    )

    monkeypatch.setenv(
        "REPO_INVESTIGATOR_GROQ_MODEL",
        "llama-3.3-70b-versatile",
    )

    create_chat_model(
        "groq"
    )

    assert (
        seen["model"]
        == "llama-3.3-70b-versatile"
    )

    assert (
        "reasoning_format"
        not in seen
    )


def test_agent_retrieval_tool_fails_softly(
    monkeypatch,
    tmp_path: Path,
):
    captured = install_fake_langchain(
        monkeypatch
    )

    class BrokenIndex:
        def search(
            self,
            query,
            k=5,
        ):
            raise RuntimeError(
                "embedding unavailable"
            )

    build_agent(
        snapshot(tmp_path),
        model_instance=object(),
        index=BrokenIndex(),
    )

    retrieve = next(
        fn
        for fn in captured["tools"]
        if fn.__name__
        == "retrieve_code"
    )

    data = json.loads(
        retrieve("hello")
    )

    assert (
        "embedding unavailable"
        in data["error"]
    )

    assert (
        "search_code"
        in data["fallback"]
    )