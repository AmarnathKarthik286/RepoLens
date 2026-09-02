# Architecture decisions

## Keep custom

- safe repository traversal;
- evidence/provenance model;
- repository-aware chunking;
- deterministic repository tools;
- read-only safety rules;
- evaluation and fixture tests.

## Delegate to libraries

- agent loop/tool calling/state runtime → LangChain `create_agent` / LangGraph;
- Groq/Ollama integrations → provider-specific LangChain packages;
- vector persistence/retrieval → `langchain-qdrant` + Qdrant local mode;
- dense/sparse embeddings → FastEmbed;
- multi-language parsing → tree-sitter-language-pack;
- Python complexity → Radon;
- optional broad static security scan → Semgrep;
- ignore-rule semantics → pathspec.

## Non-goals

- custom multi-agent graph;
- custom model HTTP clients;
- custom Qdrant wire protocol;
- autonomous source-code modification;
- arbitrary shell execution;
- running untrusted tests without a sandbox.
