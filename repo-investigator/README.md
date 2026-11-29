# RepoLens

RepoLens is a read-only AI repository investigator. The Python project directory and installed package are named `repo-investigator` for compatibility with its existing import name (`repo_investigator`) and command-line command (`repo-investigator`). The GitHub repository and user-facing product are called **RepoLens**.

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
LangChain InMemoryVectorStore
(dense FastEmbed retrieval; lexical search is a separate tool)
   ↓
LangChain create_agent (LangGraph runtime)
   ↓
Repository tools
  • exact summary and scanned-file inventory
  • lexical code search
  • dense semantic retrieval
  • symbol lookup
  • bounded file reads
  • complexity hotspots
  • optional Semgrep security scan
   ↓
Groq now / Ollama later
   ↓
Evidence-backed answer with file + line citations
```

LangChain's `create_agent()` provides the model/tool loop. The dense vector index is persisted locally through LangChain's `InMemoryVectorStore`; no database server or Docker is required. Deterministic lexical search is a separate repository tool rather than a sparse index fused with semantic results. Tree-sitter provides the multi-language syntax layer.

## Why this version is simpler

V2 intentionally removes the custom HTTP LLM client, custom Qdrant REST client, custom agent loop, custom provider protocol, manual tool-calling state machine, SQLite reasoning layer, and separate critic graph from V1.

The project-specific code is now mainly: safe repository ingestion, evidence/provenance, useful analysis tools, and guardrails.

## Quick start (Windows CMD / VS Code)

```cmd
py -3.13 -m venv .venv
.venv\Scripts\activate
python -m pip install -e .
```

### Browser chat

Start a local browser chat for the repository in the current directory:

```cmd
repo-investigator-web .
```

The server prints its local URL (by default `http://127.0.0.1:8000/`). Open that URL in a browser and ask questions about the repository. Use `repo-investigator-web "..\path\to\project"` to inspect a different repository, or add `--open` to open the browser automatically. The same app is available without installing the console script with `python -m repo_investigator.web .`.

The browser UI uses the same read-only repository snapshot and `ask()` agent flow as the CLI; it does not replace or change the existing CLI commands. Gemini is the default provider; set `GEMINI_API_KEY` (or `GOOGLE_API_KEY`) before asking a question. Select another provider with `--provider groq` or `--provider ollama`.

The chat keeps a provider-sized sliding window per browser session: Gemini and Ollama retain up to 8 messages (4 exchanges), trimmed to 3,000 characters each; Groq retains up to 4 messages (2 exchanges), trimmed to 1,200 characters each. It also keeps up to 5 recently mentioned repository file paths as passive background context. New Chat clears that session context. Markdown rendering and code highlighting are loaded from a CDN by the browser.

For tests:

```cmd
python -m pip install -e ".[dev]"
pytest
```

### Gemini model (default)

Create a Gemini API key and keep it in the terminal environment, never in source code:

```cmd
set GEMINI_API_KEY=...
```

Then the default model is `gemini-3.8-flash`. You can select `gemini-3.5-flash-lite` (or another model available to your API key) with `--model`:

```cmd
repo-investigator doctor
repo-investigator scan "..\test-repositories\fastAPI-101"
repo-investigator index "..\test-repositories\fastAPI-101"
repo-investigator ask "..\test-repositories\fastAPI-101" "Where is authentication implemented and how does it work?"
repo-investigator ask "..\test-repositories\fastAPI-101" "Summarize the project" --model gemini-3.5-flash-lite
```

The equivalent key name `GOOGLE_API_KEY` is also accepted. The first `index` can download the local FastEmbed model once. Subsequent runs reuse the local model cache and saved vector index. The browser launcher also attempts to load or build the index when it starts; if embedding setup fails, the browser app still starts and the agent can use its other repository tools.

Groq remains available with `--provider groq` and `GROQ_API_KEY`.

### Local model later

When Ollama is available:

```cmd
repo-investigator ask "..\test-repositories\fastAPI-101" "Explain the architecture" --provider ollama --model qwen3:8b
```

No retrieval or agent code changes are required.

## Commands

The `repo-investigator` CLI supports these commands:

- `doctor` — report available packages and provider settings.
- `scan <repository>` — scan and summarize a repository.
- `index <repository> [--force]` — build or refresh its local vector index.
- `ask <repository> <question>` — ask the repository agent a question.
- `tool <repository> <tool> [value]` — run a direct tool (`summary`, `search`, `symbol`, `complexity`, `security`, or `read`).

The separately named `repo-investigator-web <repository>` command starts the browser chat. It shares the same repository loader and agent as the CLI.

File and symbol totals depend on the selected repository and scanner filters. Use `repo-investigator scan <repository>` or the agent's repository summary for current counts; this README intentionally does not publish fixed inventory numbers.

## Retrieval benchmark

Run the standalone evaluation from this project directory:

```powershell
python scripts/eval_repolens.py
```

The default run uses a curated set of 20 developer questions about this repository, with five queries in each category: exact symbol lookups, architecture concepts, configuration/documentation, and cross-file flows. It makes no LLM/API calls. Dense retrieval uses the configured local FastEmbed model; on its first use, FastEmbed may need to download that model.

The benchmark compares three retrieval modes:

- **Lexical-Only** — deterministic keyword and code-chunk matching.
- **Vector-Only** — semantic search through the local `HybridIndex` vector index.
- **Hybrid** — reciprocal-rank fusion of the lexical and vector result lists, implemented by the evaluation script.

The Markdown table printed to the terminal reports Hit Rate@1, @3, and @5, Mean Reciprocal Rank (MRR), and average/P95 query latency for each mode. It also reports the cold index-build time and warm disk-cache load time. The detailed per-query results are written to `artifacts/benchmark_report.json`; that generated report is ignored by Git.

To also make eight live calls through the browser chat application, pass `--e2e`. This mode uses the selected provider, waits three seconds between calls, and checks whether every cited repository path and line range exists:

```powershell
$env:GEMINI_API_KEY = "your-key"
python scripts/eval_repolens.py --e2e
```

Choose a different provider or model with `--provider groq --model <model>` or `--provider ollama --model <model>`. The selected provider must be configured and available. E2E calls may incur provider charges or use local model resources; the default benchmark does neither.

Optional arguments:

- `--repository <path>` — benchmark another repository; the golden expected paths still describe RepoLens, so retrieval hit rates are meaningful only for this repository.
- `--output <path>` — write the JSON report somewhere else.
- `--provider <gemini|groq|ollama>` and `--model <name>` — select the provider/model for `--e2e`.

## Project and folder names

The GitHub repository/product is **RepoLens**. The checked-out subfolder is named `repo-investigator` because it contains the Python distribution, `repo_investigator` import package, and the established `repo-investigator` CLI command. Renaming that folder alone would not rename the Python package or commands and would change paths in setup instructions and scripts. Keep the folder name as-is unless the project is intentionally undergoing a broader package and command rename.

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

Semantic retrieval uses FastEmbed vectors stored by LangChain's local `InMemoryVectorStore`. Deterministic lexical search is available as a separate agent tool; current code does not combine the two rankings or use Qdrant/BM25. Semantic search can help with conceptual questions, while lexical search is useful for exact identifiers such as `get_current_user`.

For file/symbol counts, language breakdowns, and repository structure questions, the system prompt requires the agent to call the deterministic repository summary first and treat its output as authoritative over README prose. For implementation questions, it prefers source/config/test evidence over documentation claims.

## Supported languages

Tree-sitter-language-pack supplies hundreds of grammars. V2 has symbol-node mappings for common languages including Python, JavaScript, TypeScript/TSX, Java, Go, Rust, C/C++, C#, Ruby, PHP, Kotlin and Swift. Other textual languages are still indexed and searchable even when symbol extraction is unavailable.

If Tree-sitter cannot load a grammar, Python falls back to the standard library AST and other languages still receive safe file-level chunks instead of failing the whole repository.

## Project layout

```text
src/repo_investigator/
  __main__.py      `python -m repo_investigator` entry point
  agent.py         LangChain agent, tools, prompt and citation checks
  analysis.py      deterministic repository tools
  chunking.py      evidence chunks with provenance
  cli.py           CLI entry point and command routing
  doctor.py        environment diagnostics
  errors.py        project error types
  indexing.py      local dense vector index
  models.py        scan, symbol and chunk data models
  parsing.py       Tree-sitter + Python AST fallback
  providers.py     ChatGoogleGenerativeAI / ChatGroq / ChatOllama selection
  repository.py    one-load repository snapshot
  scanner.py       safe repository discovery
  web.py           local HTTP server for browser chat
  web_ui/index.html single-page chat interface
```

This layout is intentionally small enough to understand end-to-end.

## Notes about production readiness

This is an investigator, not a sandboxed code executor. Static scanning is safe by design; executing an untrusted repository's tests/build scripts would require a dedicated sandbox and is intentionally not part of this V2 core.
