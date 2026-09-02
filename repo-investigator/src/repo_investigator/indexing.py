from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any

from .errors import DependencyUnavailable, IndexUnavailable
from .repository import RepositorySnapshot


def index_home() -> Path:
    override = os.getenv("REPO_INVESTIGATOR_HOME")
    return (
        Path(override).expanduser()
        if override
        else Path.home() / ".repo-investigator"
    )


def index_dir(snapshot: RepositorySnapshot) -> Path:
    safe_name = "".join(
        c if c.isalnum() or c in "-_" else "-"
        for c in snapshot.scan.root.name
    )[:50] or "repository"

    return (
        index_home()
        / "indexes"
        / f"{safe_name}-{snapshot.repository_id}"
    )


def _dependencies():
    try:
        from fastembed import TextEmbedding
        from langchain_core.documents import Document
        from langchain_core.embeddings import Embeddings
        from langchain_core.vectorstores import InMemoryVectorStore
    except ImportError as exc:
        raise DependencyUnavailable(
            "Indexing requires LangChain and FastEmbed dependencies. "
            "Run: pip install -e ."
        ) from exc

    return (
        TextEmbedding,
        Document,
        Embeddings,
        InMemoryVectorStore,
    )


def make_dense_embeddings(
    model_name: str = "BAAI/bge-small-en-v1.5",
):
    TextEmbedding, _, Embeddings, _ = _dependencies()

    class FastEmbedDense(Embeddings):
        def __init__(self) -> None:
            self._model = TextEmbedding(model_name=model_name)

        def embed_documents(
            self,
            texts: list[str],
        ) -> list[list[float]]:
            return [
                vector.tolist()
                for vector in self._model.embed(texts)
            ]

        def embed_query(self, text: str) -> list[float]:
            return self.embed_documents([text])[0]

    return FastEmbedDense()


class HybridIndex:
    """
    Persistent local semantic index.

    The class name is retained for compatibility with the rest of the
    application, but local persistence now uses LangChain's
    InMemoryVectorStore instead of Qdrant.

    Lexical/code-aware retrieval is handled separately by the repository
    search layer and can be fused with these semantic results.
    """

    def __init__(
        self,
        snapshot: RepositorySnapshot,
        *,
        dense_model: str | None = None,
    ) -> None:
        self.snapshot = snapshot
        self.base = index_dir(snapshot)

        self.vector_path = self.base / "vectors.json"
        self.manifest_path = self.base / "manifest.json"

        self.dense_model = (
            dense_model
            or os.getenv(
                "REPO_INVESTIGATOR_EMBEDDING_MODEL",
                "BAAI/bge-small-en-v1.5",
            )
        )

    def build(self, *, force: bool = False):
        _, Document, _, InMemoryVectorStore = _dependencies()

        if (
            self.vector_path.exists()
            and self.manifest_path.exists()
            and not force
        ):
            try:
                return self.load()
            except IndexUnavailable:
                force = True

        if self.base.exists():
            shutil.rmtree(self.base)

        self.base.mkdir(parents=True, exist_ok=True)

        docs = [
            Document(
                page_content=chunk.text,
                metadata=chunk.metadata(
                    self.snapshot.repository_id
                ),
            )
            for chunk in self.snapshot.chunks
        ]

        if not docs:
            raise IndexUnavailable(
                "No textual repository evidence was available to index"
            )

        dense = make_dense_embeddings(self.dense_model)

        store = InMemoryVectorStore(
            embedding=dense,
        )

        store.add_documents(docs)

        store.dump(str(self.vector_path))

        manifest = {
            "repository": str(self.snapshot.scan.root),
            "repository_id": self.snapshot.repository_id,
            "chunks": len(docs),
            "dense_model": self.dense_model,
            "fingerprint": self.snapshot.fingerprint,
            "backend": "langchain-inmemory",
        }

        self.manifest_path.write_text(
            json.dumps(manifest, indent=2),
            encoding="utf-8",
        )

        return store

    def load(self):
        _, _, _, InMemoryVectorStore = _dependencies()

        if (
            not self.manifest_path.is_file()
            or not self.vector_path.is_file()
        ):
            raise IndexUnavailable(
                "Repository index does not exist yet"
            )

        try:
            manifest = json.loads(
                self.manifest_path.read_text(
                    encoding="utf-8"
                )
            )
        except (
            OSError,
            UnicodeDecodeError,
            json.JSONDecodeError,
        ) as exc:
            raise IndexUnavailable(
                "Repository index manifest is invalid; "
                "rebuild the index"
            ) from exc

        if (
            manifest.get("repository_id")
            != self.snapshot.repository_id
        ):
            raise IndexUnavailable(
                "Repository index does not match this repository"
            )

        if (
            manifest.get("fingerprint")
            != self.snapshot.fingerprint
        ):
            raise IndexUnavailable(
                "Repository changed since indexing; "
                "rebuild required"
            )

        dense_model = manifest.get(
            "dense_model",
            self.dense_model,
        )

        dense = make_dense_embeddings(dense_model)

        try:
            return InMemoryVectorStore.load(
                str(self.vector_path),
                embedding=dense,
            )
        except Exception as exc:
            raise IndexUnavailable(
                "Repository vector index is invalid; "
                "rebuild the index"
            ) from exc

    def ensure(self):
        try:
            return self.load()
        except IndexUnavailable:
            return self.build(force=True)

    def search(
        self,
        query: str,
        *,
        k: int = 8,
    ) -> list[dict[str, Any]]:
        normalized = query.strip()

        if not normalized:
            return []

        store = self.ensure()

        docs = store.similarity_search(
            normalized,
            k=max(1, min(k, 20)),
        )

        return [
            {
                "content": document.page_content,
                **dict(document.metadata),
            }
            for document in docs
        ]