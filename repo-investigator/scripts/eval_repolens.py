"""Zero-API retrieval benchmark and optional RepoLens end-to-end check.

Run from any directory with:
    python scripts/eval_repolens.py

The default repository is this script's parent project (repo-investigator).
Dense indexing uses the project's configured local FastEmbed model and a
temporary index home, leaving any existing RepoLens cache untouched.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import statistics
import sys
import tempfile
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from repo_investigator.agent import ask
from repo_investigator.analysis import RepositoryTools
from repo_investigator.indexing import HybridIndex
from repo_investigator.repository import RepositoryLoader, RepositorySnapshot
from repo_investigator.scanner import RepositoryScanner
from repo_investigator.web import ChatApplication

TOP_K = 5
RRF_CONSTANT = 60
E2E_PAUSE_SECONDS = 3


@dataclass(frozen=True)
class ExpectedEvidence:
    path: str
    symbol: str | None = None


@dataclass(frozen=True)
class GoldenQuery:
    query_id: str
    category: str
    question: str
    expected: tuple[ExpectedEvidence, ...]


def _golden_queries() -> list[GoldenQuery]:
    """Curated targets are paths/symbols in the repo-investigator project."""
    return [
        # Exact symbol lookups (5)
        GoldenQuery("symbol-01", "Exact Symbol Lookups", "Where is ThreadingHTTPServer used to start the browser server?", (ExpectedEvidence("src/repo_investigator/web.py"),)),
        GoldenQuery("symbol-02", "Exact Symbol Lookups", "Find the HybridIndex class and its search method.", (ExpectedEvidence("src/repo_investigator/indexing.py", "HybridIndex"),)),
        GoldenQuery("symbol-03", "Exact Symbol Lookups", "Where is RepositoryChunker defined?", (ExpectedEvidence("src/repo_investigator/chunking.py", "RepositoryChunker"),)),
        GoldenQuery("symbol-04", "Exact Symbol Lookups", "Locate ChatApplication and its reply method.", (ExpectedEvidence("src/repo_investigator/web.py", "ChatApplication"),)),
        GoldenQuery("symbol-05", "Exact Symbol Lookups", "Find the RepositoryTools implementation.", (ExpectedEvidence("src/repo_investigator/analysis.py", "RepositoryTools"),)),
        # Conceptual architecture (5)
        GoldenQuery("concept-01", "Conceptual Architecture", "How does the web chat limit session history to keep context bounded?", (ExpectedEvidence("src/repo_investigator/web.py", "ChatApplication"),)),
        GoldenQuery("concept-02", "Conceptual Architecture", "How does the browser UI prevent raw HTML in an assistant answer from becoming executable markup?", (ExpectedEvidence("src/repo_investigator/web_ui/index.html"),)),
        GoldenQuery("concept-03", "Conceptual Architecture", "How does RepoLens detect that a saved index is stale after repository files change?", (ExpectedEvidence("src/repo_investigator/indexing.py", "HybridIndex"), ExpectedEvidence("src/repo_investigator/repository.py", "fingerprint"))),
        GoldenQuery("concept-04", "Conceptual Architecture", "How do keyword search and semantic retrieval find repository code differently?", (ExpectedEvidence("src/repo_investigator/analysis.py", "search_code"), ExpectedEvidence("src/repo_investigator/indexing.py", "HybridIndex"))),
        GoldenQuery("concept-05", "Conceptual Architecture", "How are complex Python functions identified when Radon is unavailable?", (ExpectedEvidence("src/repo_investigator/analysis.py", "_complexity_fallback"),)),
        # Config and non-code files (5)
        GoldenQuery("config-01", "Config & Non-Code Files", "Which runtime dependencies are declared for this project?", (ExpectedEvidence("pyproject.toml"),)),
        GoldenQuery("config-02", "Config & Non-Code Files", "What command does the README give for installing or starting the web chat?", (ExpectedEvidence("README.md"),)),
        GoldenQuery("config-03", "Config & Non-Code Files", "Where are the repo-investigator and repo-investigator-web console entry points configured?", (ExpectedEvidence("pyproject.toml"),)),
        GoldenQuery("config-04", "Config & Non-Code Files", "What validation and test coverage does the project record?", (ExpectedEvidence("VALIDATION.md"),)),
        GoldenQuery("config-05", "Config & Non-Code Files", "Where can I read the short architectural overview of the package?", (ExpectedEvidence("ARCHITECTURE.md"),)),
        # Cross-file flows (5)
        GoldenQuery("flow-01", "Cross-File / Multi-Module Flows", "How does an HTTP chat request travel from web.py into the agent and semantic index?", (ExpectedEvidence("src/repo_investigator/web.py"), ExpectedEvidence("src/repo_investigator/agent.py"), ExpectedEvidence("src/repo_investigator/indexing.py"))),
        GoldenQuery("flow-02", "Cross-File / Multi-Module Flows", "Trace how a scanned file becomes line-aware chunks and then vector-index documents.", (ExpectedEvidence("src/repo_investigator/scanner.py"), ExpectedEvidence("src/repo_investigator/chunking.py"), ExpectedEvidence("src/repo_investigator/indexing.py"))),
        GoldenQuery("flow-03", "Cross-File / Multi-Module Flows", "How does the CLI ask command load a repository and pass a question to a provider-backed agent?", (ExpectedEvidence("src/repo_investigator/cli.py"), ExpectedEvidence("src/repo_investigator/agent.py"), ExpectedEvidence("src/repo_investigator/providers.py"))),
        GoldenQuery("flow-04", "Cross-File / Multi-Module Flows", "How does the repository fingerprint get recorded in the index and checked when loading it?", (ExpectedEvidence("src/repo_investigator/repository.py"), ExpectedEvidence("src/repo_investigator/indexing.py"))),
        GoldenQuery("flow-05", "Cross-File / Multi-Module Flows", "How does the web page submit a message, preserve a session id, and display the returned answer?", (ExpectedEvidence("src/repo_investigator/web_ui/index.html"), ExpectedEvidence("src/repo_investigator/web.py"))),
    ]


def _result_key(result: dict[str, Any]) -> tuple[str, int, int, str]:
    return (
        str(result.get("path", "")).replace("\\", "/"),
        int(result.get("start_line", 0) or 0),
        int(result.get("end_line", 0) or 0),
        str(result.get("symbol", "") or ""),
    )


def _matches(result: dict[str, Any], expected: tuple[ExpectedEvidence, ...]) -> bool:
    path, _, _, symbol = _result_key(result)
    for target in expected:
        if path != target.path:
            continue
        if target.symbol is None or symbol.casefold() == target.symbol.casefold():
            return True
    return False


def _hybrid_fusion(
    lexical: list[dict[str, Any]], vector: list[dict[str, Any]], *, limit: int = TOP_K
) -> list[dict[str, Any]]:
    """Fuse lexical and HybridIndex rankings using reciprocal-rank fusion."""
    fused: dict[tuple[str, int, int, str], dict[str, Any]] = {}
    for ranking in (lexical, vector):
        for rank, result in enumerate(ranking, start=1):
            key = _result_key(result)
            item = fused.setdefault(key, dict(result))
            item["rrf_score"] = item.get("rrf_score", 0.0) + 1.0 / (RRF_CONSTANT + rank)
            item["best_rank"] = min(item.get("best_rank", rank), rank)
    return sorted(
        fused.values(),
        key=lambda item: (-float(item["rrf_score"]), int(item["best_rank"]), _result_key(item)),
    )[:limit]


def _percentile95(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)]


def _evaluate_mode(
    mode_name: str,
    retrieve: Callable[[str], list[dict[str, Any]]],
    queries: list[GoldenQuery],
) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    latencies: list[float] = []
    errors: list[str] = []
    reciprocal_ranks: list[float] = []
    hits = {k: 0 for k in (1, 3, 5)}

    for item in queries:
        started = time.perf_counter()
        try:
            results = retrieve(item.question)[:TOP_K]
        except Exception as exc:  # preserve per-mode failures in the report
            results = []
            errors.append(f"{item.query_id}: {exc}")
        latency_ms = (time.perf_counter() - started) * 1000
        latencies.append(latency_ms)
        rank = next(
            (i for i, result in enumerate(results, start=1) if _matches(result, item.expected)),
            None,
        )
        for cutoff in hits:
            if rank is not None and rank <= cutoff:
                hits[cutoff] += 1
        reciprocal_ranks.append(1.0 / rank if rank else 0.0)
        rows.append(
            {
                "query_id": item.query_id,
                "question": item.question,
                "expected": [asdict(target) for target in item.expected],
                "first_relevant_rank": rank,
                "latency_ms": round(latency_ms, 3),
                "top_results": [
                    {
                        "path": result.get("path"),
                        "symbol": result.get("symbol"),
                        "start_line": result.get("start_line"),
                        "end_line": result.get("end_line"),
                        "score": result.get("score", result.get("rrf_score")),
                    }
                    for result in results
                ],
            }
        )

    count = len(queries) or 1
    return {
        "mode": mode_name,
        "query_count": len(queries),
        "hit_rate_at_1": hits[1] / count,
        "hit_rate_at_3": hits[3] / count,
        "hit_rate_at_5": hits[5] / count,
        "mrr": statistics.mean(reciprocal_ranks) if reciprocal_ranks else 0.0,
        "average_query_latency_ms": statistics.mean(latencies) if latencies else None,
        "p95_query_latency_ms": _percentile95(latencies),
        "errors": errors,
        "queries": rows,
    }


def _citation_spans(answer: str) -> list[tuple[str, int, int]]:
    citation_re = re.compile(
        r"\[?(?P<path>(?:[\w.-]+[\\/])*[\w.-]+\.[A-Za-z0-9]+):L(?P<start>\d+)(?:-L?(?P<end>\d+))?\]?"
    )
    spans = []
    for match in citation_re.finditer(answer):
        spans.append(
            (
                match.group("path").replace("\\", "/"),
                int(match.group("start")),
                int(match.group("end") or match.group("start")),
            )
        )
    return spans


def _valid_citation(snapshot: RepositorySnapshot, citation: tuple[str, int, int]) -> bool:
    path, start, end = citation
    if start < 1 or end < start:
        return False
    accepted = {item.relative_path: item for item in snapshot.scan.files}
    scanned = accepted.get(path)
    if scanned is None:
        return False
    resolved = scanned.path.resolve()
    if not resolved.is_relative_to(snapshot.scan.root) or resolved.is_symlink():
        return False
    try:
        line_count = len(RepositoryScanner.read_text(resolved).splitlines())
    except (OSError, UnicodeError):
        return False
    return end <= line_count


def _run_e2e(
    snapshot: RepositorySnapshot,
    queries: list[GoldenQuery],
    *,
    provider: str,
    model: str | None,
) -> dict[str, Any]:
    sample = [queries[i] for i in (0, 5, 7, 10, 12, 15, 17, 19)]
    chat = ChatApplication(snapshot, provider=provider, model=model)
    responses: list[dict[str, Any]] = []
    latencies: list[float] = []
    valid_responses = 0
    total_citations = 0
    valid_citations = 0

    for index, item in enumerate(sample):
        started = time.perf_counter()
        try:
            answer = chat.reply("benchmark-e2e", item.question)
            error = None
        except Exception as exc:
            answer = ""
            error = str(exc)
        latency_ms = (time.perf_counter() - started) * 1000
        latencies.append(latency_ms)
        citations = _citation_spans(answer)
        citation_results = [
            {"path": path, "start_line": start, "end_line": end, "valid": _valid_citation(snapshot, (path, start, end))}
            for path, start, end in citations
        ]
        total_citations += len(citation_results)
        valid_citations += sum(1 for citation in citation_results if citation["valid"])
        response_valid = bool(citation_results) and all(citation["valid"] for citation in citation_results)
        valid_responses += int(response_valid)
        responses.append(
            {
                "query_id": item.query_id,
                "question": item.question,
                "latency_ms": round(latency_ms, 3),
                "citation_valid": response_valid,
                "citations": citation_results,
                "error": error,
                "answer": answer,
            }
        )
        if index + 1 < len(sample):
            time.sleep(E2E_PAUSE_SECONDS)

    return {
        "provider": provider,
        "model": model,
        "query_count": len(sample),
        "pause_between_calls_seconds": E2E_PAUSE_SECONDS,
        "citation_validity_rate": valid_responses / len(sample),
        "valid_responses": valid_responses,
        "responses_with_at_least_one_citation": sum(bool(row["citations"]) for row in responses),
        "valid_citation_fraction": valid_citations / total_citations if total_citations else 0.0,
        "citation_count": total_citations,
        "average_end_to_end_response_latency_ms": statistics.mean(latencies) if latencies else None,
        "responses": responses,
    }


def _markdown_table(report: dict[str, Any]) -> str:
    lines = [
        "| Retrieval mode | Hit Rate@1 | Hit Rate@3 | Hit Rate@5 | MRR | Avg latency (ms) | P95 latency (ms) |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for mode in report["retrieval_modes"]:
        def pct(value: float) -> str:
            return f"{value * 100:.1f}%"

        avg = mode["average_query_latency_ms"]
        p95 = mode["p95_query_latency_ms"]
        avg_text = f"{avg:.2f}" if avg is not None else "—"
        p95_text = f"{p95:.2f}" if p95 is not None else "—"
        lines.append(
            f"| {mode['mode']} | {pct(mode['hit_rate_at_1'])} | {pct(mode['hit_rate_at_3'])} | "
            f"{pct(mode['hit_rate_at_5'])} | {mode['mrr']:.3f} | {avg_text} | {p95_text} |"
        )
    return "\n".join(lines)


def _print_summary(report: dict[str, Any]) -> None:
    print("\n## RepoLens retrieval benchmark")
    print(f"Repository: `{report['repository']}`")
    print(f"Golden queries: {report['golden_query_count']} (5 per category)")
    if report["index_timings"].get("error"):
        print(f"Dense index unavailable: {report['index_timings']['error']}")
    else:
        timing = report["index_timings"]
        print(
            "Index timings: cold build **{:.2f} ms**; warm disk-cache load **{:.2f} ms**".format(
                timing["cold_build_ms"], timing["warm_disk_load_ms"]
            )
        )
    print()
    print(_markdown_table(report))
    if report.get("e2e"):
        e2e = report["e2e"]
        print(
            "\nOptional E2E: citation validity **{:.1f}%** ({}/{} responses); "
            "average response **{:.2f} ms**.".format(
                100 * e2e["citation_validity_rate"],
                e2e["valid_responses"],
                e2e["query_count"],
                e2e["average_end_to_end_response_latency_ms"] or 0.0,
            )
        )
    print(f"\nFull JSON report: `{report['report_path']}`")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", type=Path, default=ROOT, help="Repository to benchmark (default: this repo-investigator project)")
    parser.add_argument("--e2e", action="store_true", help="Also run 8 provider-backed ChatApplication queries (uses API/local model)")
    parser.add_argument("--provider", choices=("gemini", "groq", "ollama"), default="gemini", help="Provider for --e2e (default: gemini)")
    parser.add_argument("--model", help="Optional model name for --e2e")
    parser.add_argument("--output", type=Path, default=ROOT / "artifacts" / "benchmark_report.json", help="JSON report path")
    args = parser.parse_args(argv)

    repository = args.repository.expanduser().resolve()
    output = args.output.expanduser().resolve()
    queries = _golden_queries()
    snapshot = RepositoryLoader().load(repository)
    lexical_tools = RepositoryTools(snapshot)

    report: dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "repository": str(repository),
        "golden_query_count": len(queries),
        "categories": {
            category: sum(item.category == category for item in queries)
            for category in dict.fromkeys(item.category for item in queries)
        },
        "retrieval_configuration": {
            "top_k": TOP_K,
            "hybrid_fusion": "Reciprocal Rank Fusion of lexical RepositoryTools.search_code and dense HybridIndex.search",
            "rrf_constant": RRF_CONSTANT,
            "index_home": "isolated temporary directory; existing user index is not changed",
        },
        "index_timings": {},
        "retrieval_modes": [],
        "e2e": None,
    }

    previous_home = os.environ.get("REPO_INVESTIGATOR_HOME")
    with tempfile.TemporaryDirectory(prefix="repolens-eval-index-") as temp_home:
        os.environ["REPO_INVESTIGATOR_HOME"] = temp_home
        index = HybridIndex(snapshot)
        try:
            started = time.perf_counter()
            index.build(force=True)
            cold_build_ms = (time.perf_counter() - started) * 1000

            warm_index = HybridIndex(snapshot)
            started = time.perf_counter()
            warm_index.load()
            warm_load_ms = (time.perf_counter() - started) * 1000
            report["index_timings"] = {
                "cold_build_ms": cold_build_ms,
                "warm_disk_load_ms": warm_load_ms,
                "note": "Cold build uses a fresh isolated index; embedding weights may already exist in FastEmbed's model cache.",
            }

            lexical = lambda query: lexical_tools.search_code(query, limit=TOP_K)
            vector = lambda query: warm_index.search(query, k=TOP_K)
            report["retrieval_modes"].append(_evaluate_mode("Lexical-Only", lexical, queries))
            report["retrieval_modes"].append(_evaluate_mode("Vector-Only", vector, queries))
            report["retrieval_modes"].append(
                _evaluate_mode(
                    "Hybrid (Lexical + HybridIndex)",
                    lambda query: _hybrid_fusion(lexical(query), vector(query)),
                    queries,
                )
            )
        except Exception as exc:
            report["index_timings"] = {"error": f"{type(exc).__name__}: {exc}"}
            report["retrieval_modes"] = [
                _evaluate_mode("Lexical-Only", lambda query: lexical_tools.search_code(query, limit=TOP_K), queries),
                {
                    "mode": "Vector-Only",
                    "query_count": len(queries),
                    "error": f"Dense index unavailable: {type(exc).__name__}: {exc}",
                    "hit_rate_at_1": 0.0,
                    "hit_rate_at_3": 0.0,
                    "hit_rate_at_5": 0.0,
                    "mrr": 0.0,
                    "average_query_latency_ms": None,
                    "p95_query_latency_ms": None,
                    "errors": [f"{type(exc).__name__}: {exc}"],
                    "queries": [],
                },
                {
                    "mode": "Hybrid (Lexical + HybridIndex)",
                    "query_count": len(queries),
                    "error": f"Dense index unavailable: {type(exc).__name__}: {exc}",
                    "hit_rate_at_1": 0.0,
                    "hit_rate_at_3": 0.0,
                    "hit_rate_at_5": 0.0,
                    "mrr": 0.0,
                    "average_query_latency_ms": None,
                    "p95_query_latency_ms": None,
                    "errors": [f"{type(exc).__name__}: {exc}"],
                    "queries": [],
                },
            ]
        finally:
            if previous_home is None:
                os.environ.pop("REPO_INVESTIGATOR_HOME", None)
            else:
                os.environ["REPO_INVESTIGATOR_HOME"] = previous_home

    if args.e2e:
        previous_home = os.environ.get("REPO_INVESTIGATOR_HOME")
        with tempfile.TemporaryDirectory(prefix="repolens-eval-e2e-index-") as temp_home:
            os.environ["REPO_INVESTIGATOR_HOME"] = temp_home
            try:
                report["e2e"] = _run_e2e(snapshot, queries, provider=args.provider, model=args.model)
            finally:
                if previous_home is None:
                    os.environ.pop("REPO_INVESTIGATOR_HOME", None)
                else:
                    os.environ["REPO_INVESTIGATOR_HOME"] = previous_home

    report["report_path"] = str(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    _print_summary(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
