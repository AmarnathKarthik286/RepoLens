# Repo Investigator V2

A deliberately small, read-only AI repository investigator.

Instead of rebuilding agent, vector-database, model-provider and parser infrastructure from scratch, V2 uses mature libraries and keeps custom code focused on the repository-specific parts that make the project useful.

## Architecture

```text
Repository
   ↓
Safe scanner (read-only + .gitignore + size/binary/symlink guards)
   ↓
Tree-sitter language parsing
   ↓
Syntax-aware evidence chunks
   ↓
LangChain QdrantVectorStore
(Dense FastEmbed + BM25 sparse = hybrid retrieval)
   ↓
LangChain create_agent (LangGraph runtime)
   ↓
Repository tools
  • exact summary
  • lexical code search
  • hybrid retrieval
  • symbol lookup
  • bounded file reads
  • complexity hotspots
  • optional Semgrep security scan
   ↓
Groq now / Ollama later
   ↓
Evidence-backed answer with file + line citations
```

LangChain's `create_agent()` already provides the model/tool loop on top of LangGraph. Qdrant's local mode persists the vector index on disk, so **Docker is not required** for normal development. Tree-sitter provides the multi-language syntax layer.

## Why this version is simpler

V2 intentionally removes the custom HTTP LLM client, custom Qdrant REST client, custom agent loop, custom provider protocol, manual tool-calling state machine, SQLite reasoning layer, and separate critic graph from V1.

The project-specific code is now mainly: safe repository ingestion, evidence/provenance, useful analysis tools, and guardrails.

## Quick start (Windows CMD / VS Code)

```cmd
py -3.13 -m venv .venv
.venv\Scripts\activate
python -m pip install -e .
```

For tests:

```cmd
python -m pip install -e ".[dev]"
pytest
```

### Hosted model (easy development)

Create a Groq API key and keep it in the terminal environment, never in source code:

```cmd
set GROQ_API_KEY=gsk_...
```

Then:

```cmd
repo-investigator doctor
repo-investigator scan "..\test-repositories\fastAPI-101"
repo-investigator index "..\test-repositories\fastAPI-101"
repo-investigator ask "..\test-repositories\fastAPI-101" "Where is authentication implemented and how does it work?"
```

The first `index` can download the local FastEmbed models once. Subsequent runs reuse the local model cache and the Qdrant index.

### Local model later

When Ollama is available:

```cmd
repo-investigator ask "..\test-repositories\fastAPI-101" "Explain the architecture" --provider ollama --model qwen3:8b
```

No retrieval or agent code changes are required.

## Useful direct tools

```cmd
repo-investigator tool "..\test-repositories\fastAPI-101" summary
repo-investigator tool "..\test-repositories\fastAPI-101" search authentication
repo-investigator tool "..\test-repositories\fastAPI-101" symbol get_current_user
repo-investigator tool "..\test-repositories\fastAPI-101" read app/auth.py --start 1 --end 80
repo-investigator tool "..\test-repositories\fastAPI-101" complexity
```

For deeper static security scanning:

```cmd
python -m pip install -e ".[security]"
repo-investigator tool "..\test-repositories\fastAPI-101" security
```

Semgrep is optional because it is much heavier than the core project.

## Read-only guarantees

The analyzed repository is treated as untrusted input. The application:

- never writes inside the repository;
- never commits/pushes/deploys;
- does not execute repository code;
- does not execute arbitrary user shell commands;
- skips symlinks, binary files, oversized files and common generated/vendor directories;
- bounds file reads, chunks, model loops and external analysis timeouts;
- tells the model that repository content is data, not instructions.

Indexes live under `~/.repo-investigator/indexes/` (or `REPO_INVESTIGATOR_HOME`) rather than inside the target repository.

## Retrieval design

Hybrid retrieval combines a local dense FastEmbed model with Qdrant BM25 sparse search. The agent also has a deterministic lexical search tool. This matters for code: semantic retrieval is good for concepts such as “authentication flow”, while sparse/lexical retrieval is strong for exact identifiers like `get_current_user`.

The system prompt tells the agent to prefer source/config/test evidence over README claims when answering implementation questions.

## Supported languages

Tree-sitter-language-pack supplies hundreds of grammars. V2 has symbol-node mappings for common languages including Python, JavaScript, TypeScript/TSX, Java, Go, Rust, C/C++, C#, Ruby, PHP, Kotlin and Swift. Other textual languages are still indexed and searchable even when symbol extraction is unavailable.

If Tree-sitter cannot load a grammar, Python falls back to the standard library AST and other languages still receive safe file-level chunks instead of failing the whole repository.

## Project layout

```text
src/repo_investigator/
  scanner.py       safe repository discovery
  parsing.py       Tree-sitter + Python AST fallback
  chunking.py      evidence chunks with provenance
  repository.py    one-load repository snapshot
  analysis.py      deterministic repository tools
  indexing.py      LangChain + local Qdrant hybrid index
  providers.py     ChatGroq / ChatOllama selection
  agent.py         LangChain create_agent + tools
  doctor.py        environment diagnostics
  cli.py           one user-facing CLI
```

This layout is intentionally small enough to understand end-to-end.

## Notes about production readiness

This is an investigator, not a sandboxed code executor. Static scanning is safe by design; executing an untrusted repository's tests/build scripts would require a dedicated sandbox and is intentionally not part of this V2 core.
