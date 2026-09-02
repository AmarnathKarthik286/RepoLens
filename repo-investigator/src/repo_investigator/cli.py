from __future__ import annotations

import argparse
import json
import sys

from .agent import ask
from .analysis import RepositoryTools
from .doctor import run_doctor
from .errors import RepoInvestigatorError
from .indexing import HybridIndex
from .repository import RepositoryLoader


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="repo-investigator", description="Simple evidence-first AI repository investigator")
    sub = parser.add_subparsers(dest="command", required=True)

    scan = sub.add_parser("scan", help="Safely scan and structurally inspect a repository")
    scan.add_argument("repository")
    scan.add_argument("--json", action="store_true")

    index = sub.add_parser("index", help="Build/rebuild the local hybrid Qdrant index")
    index.add_argument("repository")
    index.add_argument("--force", action="store_true")

    ask_p = sub.add_parser("ask", help="Ask the LangChain agent a repository question")
    ask_p.add_argument("repository")
    ask_p.add_argument("question")
    ask_p.add_argument("--provider", choices=["groq", "ollama"], default="groq")
    ask_p.add_argument("--model")

    tool_p = sub.add_parser("tool", help="Run one deterministic analysis tool directly")
    tool_p.add_argument("repository")
    tool_p.add_argument("tool", choices=["summary", "search", "symbol", "complexity", "security", "read"])
    tool_p.add_argument("value", nargs="?", default="")
    tool_p.add_argument("--start", type=int, default=1)
    tool_p.add_argument("--end", type=int, default=200)

    sub.add_parser("doctor", help="Check optional dependencies/providers")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "doctor":
            print(json.dumps(run_doctor(), indent=2))
            return 0
        snapshot = RepositoryLoader().load(args.repository)
        if args.command == "scan":
            payload = RepositoryTools(snapshot).summary() | {"errors": snapshot.scan.errors[:10]}
            if args.json:
                print(json.dumps(payload, indent=2))
            else:
                print(f"Repository: {snapshot.scan.root}")
                print(f"Files: {payload['files']} | Symbols: {payload['symbols']} | Scan errors: {payload['scan_errors']}")
                print("Languages:", ", ".join(f"{k}={v}" for k, v in payload["languages"].items()) or "none")
            return 0
        if args.command == "index":
            index = HybridIndex(snapshot)
            index.build(force=args.force)
            print(json.dumps({"status": "ready", "index": str(index.base), "chunks": len(snapshot.chunks)}, indent=2))
            return 0
        if args.command == "ask":
            print(ask(snapshot, args.question, provider=args.provider, model=args.model))
            return 0
        if args.command == "tool":
            tools = RepositoryTools(snapshot)
            if args.tool == "summary": result = tools.summary()
            elif args.tool == "search": result = tools.search_code(args.value)
            elif args.tool == "symbol": result = tools.find_symbol(args.value)
            elif args.tool == "complexity": result = tools.complexity()
            elif args.tool == "security": result = tools.security_scan()
            else: result = tools.read_file(args.value, start_line=args.start, end_line=args.end)
            print(json.dumps(result, indent=2, ensure_ascii=False, default=str))
            return 0
        return 2
    except (RepoInvestigatorError, ValueError) as exc:
        print(f"repo-investigator: error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("repo-investigator: cancelled", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
