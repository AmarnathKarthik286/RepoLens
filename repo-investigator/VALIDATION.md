# Validation record

This V2 was validated as a clean rebuild rather than as another layer on top of V1.

## Automated tests

- 67 tests pass.
- Branch-aware test coverage of the custom `repo_investigator` package: 85% in the build environment.
- Tests cover safe traversal, `.gitignore`, symlinks, binary/UTF-16 files, file/byte limits, Tree-sitter adapter behavior, Python AST fallback, chunk provenance, source-vs-documentation retrieval ranking, path traversal, line bounds, complexity, Semgrep normalization, provider selection, LangChain agent construction, bounded recursion, grounding checks, Qdrant hybrid adapter calls, stale-index detection, CLI behavior, and the four real fixture repositories.

## Real fixture repositories

All four fixtures were scanned and analyzed without modifying their contents:

| Fixture | Safe text files | Symbols in build environment* | Scan errors |
|---|---:|---:|---:|
| flaskr-tdd | 19 | 20 | 0 |
| fastAPI-101 | 53 | 176 | 0 |
| TestVault | 77 | 168 | 0 |
| express-api-starter-ts | 18 | 0* | 0 |

`*` The build environment intentionally had no network/install access for Tree-sitter-language-pack, so Python used the stdlib AST fallback and TypeScript still received file-level searchable chunks. With the declared dependency installed, TypeScript symbol extraction uses Tree-sitter.

The copied fixture trees were compared with the original V1 fixture content (excluding `.git`/cache metadata): all files and SHA-256 hashes matched.

## Regression from V1 live testing

The V1 failure where a query such as **“Where is authentication implemented and how does it work?”** ranked README text above source code has a dedicated V2 regression test.

On `fastAPI-101`, deterministic search now ranks evidence in this order at the top:

1. `app/auth.py`
2. `app/routers/auth.py`
3. the `login` symbol
4. `get_current_user`
5. related auth route symbols

The database and JWT smoke queries also surface implementation files (`app/database.py`, `app/security.py`) rather than documentation-first results.

## Packaging

- Python compilation passes.
- A wheel was built successfully from `pyproject.toml`.
- The wheel installed successfully into a clean Python 3.13 virtual environment with dependency installation disabled.
- From that installed wheel, `repo-investigator doctor` and `repo-investigator scan` ran successfully.
- Full third-party installation and live Groq/Qdrant model downloads could not be performed inside the artifact build container because it has no package-network access. Those integration boundaries are covered by dependency-contract fakes and were checked against current official LangChain/Qdrant/Groq APIs during implementation.

## Safety decisions

The V2 intentionally does not execute target-repository tests/build scripts. Static analysis is read-only; executing untrusted repository code belongs in a separate sandbox if it is added later.
