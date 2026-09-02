# RepoLens

> An evidence-first, AI-powered repository investigator that scans source code, builds a local hybrid index, and answers repository questions with line-level citations.

---

## Overview

RepoLens is a local AI code investigation tool designed to understand software repositories through **static analysis**, **hybrid retrieval**, and **LLM reasoning**.

Instead of simply embedding an entire repository into a vector database, RepoLens combines:

- Structural code analysis
- Symbol extraction
- Lexical search
- Semantic retrieval
- Repository fingerprinting
- Evidence-based reasoning

Every repository-specific answer is expected to be grounded with source citations such as:

```text
[src/auth.py:L24-L51]
```

allowing developers to verify every claim directly in the source code.

---

# Features

### Repository Scanner

- Recursively scans repositories
- Detects programming languages
- Ignores binaries
- Categorizes files
- Records scan statistics

---

### Code Parser

Extracts repository structure including:

- Classes
- Functions
- Methods
- Interfaces
- Types
- Symbols

---

### Smart Chunking

Splits repositories into semantic chunks instead of arbitrary token windows.

Uses symbol-aware chunking whenever possible.

---

### Hybrid Search

Supports both:

- Lexical (keyword/BM25-like) retrieval
- Semantic vector retrieval

allowing better answers than pure embeddings.

---

### Local Vector Index

Builds a persistent local vector index.

Features:

- Fast reloads
- Automatic fingerprint validation
- Detects repository modifications
- Prevents stale indexes

---

### Repository Fingerprinting

Every repository receives a deterministic fingerprint based on:

- chunk paths
- chunk line numbers
- chunk contents

If anything changes, RepoLens refuses to use an outdated index.

---

### AI Repository Investigator

Uses LangChain agents together with repository tools to answer questions such as:

- What does this project do?
- Where is authentication implemented?
- Which middleware are used?
- Does this project contain a database layer?
- How are JWTs validated?
- Which routes are protected?
- Explain this architecture.

---

### Evidence-First Answers

Repository claims should always contain citations.

Example:

```text
Authentication is implemented using JWT tokens [app/security.py:L14-L38].
```

---

### Repository Tools

Available deterministic tools include:

- repository summary
- lexical search
- semantic retrieval
- symbol lookup
- file reader
- complexity analysis
- security scan

---

### Multiple LLM Providers

Currently supported:

- Groq
- Ollama

Future providers can be added with minimal changes.

---

# CLI

## Scan repository

```bash
repolens scan <repository>
```

Example

```bash
repolens scan ../my-project
```

---

## Build index

```bash
repolens index <repository>
```

---

## Ask repository questions

```bash
repolens ask <repository> "Where is authentication implemented?"
```

---

## Run individual tools

Repository summary

```bash
repolens tool <repository> summary
```

Search

```bash
repolens tool <repository> search authentication
```

Find symbol

```bash
repolens tool <repository> symbol UserService
```

Read file

```bash
repolens tool <repository> read app/auth.py
```

Complexity

```bash
repolens tool <repository> complexity
```

Security

```bash
repolens tool <repository> security
```

---

# Project Architecture

```
User
 │
 ▼
CLI
 │
 ▼
Repository Loader
 │
 ├── Scanner
 ├── Parser
 └── Chunker
 │
 ▼
Repository Snapshot
 │
 ├── Symbols
 ├── Chunks
 ├── Metadata
 └── Fingerprint
 │
 ▼
Hybrid Index
 │
 ├── Embeddings
 ├── Vector Database
 └── Fingerprint Validation
 │
 ▼
Repository Tools
 │
 ▼
LangChain Agent
 │
 ▼
LLM
 │
 ▼
Grounded Answer
```

---

# Repository Workflow

```
Scan Repository

        │

        ▼

Parse Files

        │

        ▼

Extract Symbols

        │

        ▼

Chunk Code

        │

        ▼

Build Hybrid Index

        │

        ▼

User asks question

        │

        ▼

Agent chooses tools

        │

        ▼

Retrieve evidence

        │

        ▼

LLM reasons

        │

        ▼

Answer with citations
```

---

# Current Tech Stack

- Python
- LangChain
- LangGraph
- Qdrant
- FastEmbed
- Tree-sitter
- Radon
- Semgrep
- Groq
- Ollama

---

# Repository Structure

```
src/
    repolens/
        agent.py
        analysis.py
        chunking.py
        cli.py
        doctor.py
        embedding.py
        errors.py
        indexing.py
        models.py
        parsing.py
        providers.py
        repository.py
        scanner.py
```

---

# Current Capabilities

- Repository scanning
- Static code analysis
- Symbol extraction
- Semantic retrieval
- Lexical search
- Repository fingerprint validation
- Local vector database
- AI-powered repository QA
- Line-level citations
- Complexity analysis
- Security scanning

---

# Current Limitations

- Entire repository is loaded into memory
- Single-repository sessions only
- Large repositories increase indexing time
- Limited language support compared to full IDE parsers
- LLM quality depends on selected provider/model
- Context window limitations for very large repositories
- Citations rely on successful tool usage by the agent

---

# Planned Improvements

## Retrieval

- Better hybrid ranking
- Reciprocal Rank Fusion (RRF)
- Cross-encoder reranking
- Multi-query retrieval
- Query decomposition
- Parent-child retrieval
- Metadata-aware search

---

## Chunking

- AST-based chunking
- Dependency-aware chunking
- Dynamic chunk sizing
- Cross-file relationship chunks
- Better handling of large functions

---

## Indexing

- Incremental indexing
- Changed-file indexing only
- Parallel indexing
- Background index refresh
- Faster fingerprint computation
- Persistent embedding cache

---

## Agent

- Better planning
- Multi-step reasoning
- Automatic tool retries
- Streaming responses
- Better citation verification
- Hallucination detection
- Confidence scoring

---

## Repository Understanding

- Call graph generation
- Dependency graph
- Import graph
- Class hierarchy visualization
- API endpoint discovery
- Configuration analysis
- Architecture summaries
- Design pattern detection

---

## Security

- Secret detection
- Dependency vulnerability scanning
- OWASP rule integration
- License analysis
- Supply-chain analysis

---

## Developer Experience

- Interactive terminal UI
- Web dashboard
- VS Code extension
- GitHub integration
- Pull request review mode
- Markdown report generation
- HTML/PDF export

---

## Performance

- Parallel parsing
- Parallel embedding generation
- Lazy loading
- Memory optimization
- Faster vector search
- Better caching

---

## AI

- Support additional providers

Including:

- OpenAI
- Anthropic
- Google Gemini
- Mistral
- Azure OpenAI
- Local GGUF models

---

## Future Vision

RepoLens aims to become an AI-powered repository understanding platform capable of:

- explaining unfamiliar codebases,
- answering architecture questions,
- tracing execution paths,
- detecting code smells,
- reviewing pull requests,
- generating documentation,
- assisting onboarding,
- helping with debugging,
- identifying security issues,
- and acting as an intelligent code investigation assistant.

---

# Installation

```bash
git clone https://github.com/<your-username>/RepoLens.git

cd RepoLens

pip install -e .
```

---

# Example Questions

```text
What does this project do?

Explain the authentication flow.

Where are API routes defined?

Which middleware are registered?

How is dependency injection implemented?

Does this project use a database?

Explain the project architecture.

Where are environment variables loaded?

Which files handle authentication?

Show the login flow.

Which files contain SQL queries?

What security mechanisms are implemented?

Summarize the repository.
```

---

## 🚀 Roadmap

RepoLens is functional today, but there are several areas planned for improvement.

### Prompt Engineering
- Improve the system prompt for more consistent tool usage.
- Reduce unnecessary reasoning steps.
- Improve handling of ambiguous repository questions.
- Better differentiate between implementation facts and documentation.

### Model Selection
- Evaluate larger-context models to avoid Groq token limitations.
- Support additional providers (OpenAI, Anthropic, Gemini, etc.).
- Automatic model fallback when context exceeds limits.
- Cost-aware provider selection.

### Retrieval Pipeline
- Multi-step retrieval instead of a single search.
- Query decomposition for complex questions.
- Adaptive retrieval based on repository size.
- Better use of both lexical and semantic search.

### Search & Reranking
- Improve hybrid search scoring.
- Add reranking using cross-encoder models.
- Better chunk selection.
- Reduce duplicate retrieved chunks.
- Smarter symbol-aware retrieval.

### Citation System
- Improve citation formatting.
- Link citations directly to repository files.
- Better line-range precision.
- Group citations for related evidence.

### Repository Analysis
- Better language support.
- More accurate symbol extraction.
- Dependency graph generation.
- Call graph visualization.
- Architecture summaries.
- Repository statistics dashboard.

### Code Quality Analysis
- Stronger complexity analysis.
- Security scanning improvements.
- Dead code detection.
- Dependency risk analysis.
- Duplicate code detection.

### Performance
- Faster indexing.
- Incremental index updates.
- Parallel repository scanning.
- Better caching.
- Lower memory usage for large repositories.

### Testing
- Higher unit test coverage.
- Integration tests.
- End-to-end agent tests.
- Regression tests for retrieval quality.
- Benchmark repositories.

### Documentation
- API documentation.
- Architecture diagrams.
- Developer guide.
- Contribution guide.
- Example repositories.

### Packaging & Release
- PyPI publishing.
- Docker image.
- GitHub Actions CI/CD.
- Automated releases.
- Versioned changelog.

### Future Ideas
- VS Code extension.
- Web interface.
- Multi-repository search.
- Repository comparison.
- Git history awareness.
- Pull request analysis.
- Codebase visualization.
- Conversation memory across questions.
- Streaming responses.

# Contributing

Contributions are welcome.

Ideas, bug reports, performance improvements, retrieval techniques, new providers, and feature requests are all appreciated.

---

# License

MIT License

---

Built as a learning project to explore AI-powered code understanding, retrieval-augmented generation (RAG), and repository intelligence.
