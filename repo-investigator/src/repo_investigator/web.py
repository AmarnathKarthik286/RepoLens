from __future__ import annotations

import argparse
import json
import re
import threading
import traceback
import uuid
import webbrowser
from collections import OrderedDict
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from .agent import ask
from .errors import RepoInvestigatorError
from .indexing import HybridIndex
from .repository import RepositoryLoader, RepositorySnapshot

_UI = Path(__file__).with_name("web_ui") / "index.html"
_MAX_BODY = 16_000
_HISTORY_LIMITS = {
    "gemini": (8, 3_000),
    "ollama": (8, 3_000),
    "groq": (4, 1_200),
}
_DEFAULT_HISTORY_LIMITS = (8, 3_000)
_MAX_RECENT_FILES = 5
_FILE_PATH_RE = re.compile(
    r"(?<![\w.-])(?:[\w@+-]+[\\/])*[\w@+-]+\.(?:py|html?|toml|md|json|ya?ml|txt|js|ts)\b",
    re.IGNORECASE,
)


@dataclass
class _SessionState:
    history: list[tuple[str, str]] = field(default_factory=list)
    recent_files: OrderedDict[str, str] = field(default_factory=OrderedDict)
    lock: threading.Lock = field(default_factory=threading.Lock)


class ChatApplication:
    def __init__(self, snapshot: RepositorySnapshot, provider: str, model: str | None) -> None:
        self.snapshot = snapshot
        self.provider = provider
        self.model = model
        self.sessions: dict[str, _SessionState] = {}
        self.lock = threading.Lock()
        self.history_limit, self.message_limit = _HISTORY_LIMITS.get(
            provider.strip().lower(), _DEFAULT_HISTORY_LIMITS
        )

    def _state_for(self, session_id: str) -> _SessionState:
        with self.lock:
            return self.sessions.setdefault(session_id, _SessionState())

    def reset_session(self, session_id: str) -> None:
        state = self._state_for(session_id)
        with state.lock:
            state.history.clear()
            state.recent_files.clear()

    def _remember_files(self, state: _SessionState, text: str) -> None:
        for match in _FILE_PATH_RE.finditer(text):
            path = match.group(0).replace("\\", "/")
            key = path.casefold()
            state.recent_files.pop(key, None)
            state.recent_files[key] = path
            while len(state.recent_files) > _MAX_RECENT_FILES:
                state.recent_files.popitem(last=False)

    def _trim_message(self, text: str) -> str:
        if len(text) <= self.message_limit:
            return text
        return text[: self.message_limit - 1] + "…"

    def reply(self, session_id: str, message: str) -> str:
        state = self._state_for(session_id)
        # Serialize turns within one session while allowing separate sessions
        # to call the model concurrently.
        with state.lock:
            prompt = message
            context_parts = []
            if state.history:
                context_lines = [f"{role}: {text}" for role, text in state.history]
                context_parts.append(
                    "Earlier conversation context (use only to resolve references; "
                    "answer the latest question using repository tools and current evidence):\n"
                    + "\n".join(context_lines)
                )
            if state.recent_files:
                paths = ", ".join(state.recent_files.values())
                context_parts.append(
                    "Passive background context (only use if the user refers back to earlier turns; "
                    "always prioritize the user's current question and any newly mentioned files first): "
                    f"recently discussed files include {paths}."
                )
            if context_parts:
                prompt = "\n\n".join(context_parts) + f"\n\nLatest question:\n{message}"

            try:
                answer = ask(self.snapshot, prompt, provider=self.provider, model=self.model)
            except Exception:
                # The user turn still happened even if the model/provider failed.
                self._remember_files(state, message)
                raise
            state.history.extend(
                (("User", self._trim_message(message)), ("Assistant", self._trim_message(answer)))
            )
            del state.history[:-self.history_limit]
            self._remember_files(state, message)
            self._remember_files(state, answer)
            return answer


def make_handler(app: ChatApplication):
    class Handler(BaseHTTPRequestHandler):
        server_version = "RepoLensWeb/1.0"

        def log_message(self, fmt: str, *args: object) -> None:
            print(f"[web] {self.address_string()} - {fmt % args}")

        def _json(self, status: int, payload: dict[str, object]) -> None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            route = urlparse(self.path).path
            if route == "/favicon.ico":
                self.send_response(204)
                self.end_headers()
                return
            if route == "/api/health":
                self._json(200, {"status": "ready", "repository": str(app.snapshot.scan.root)})
                return
            if route not in {"/", "/index.html"}:
                self._json(404, {"error": "Page not found."})
                return
            try:
                data = _UI.read_bytes()
            except OSError:
                self._json(500, {"error": "The chat page could not be loaded."})
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self) -> None:
            route = urlparse(self.path).path
            if route == "/api/session/reset":
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    if length <= 0 or length > _MAX_BODY:
                        self._json(413, {"error": "Invalid session reset request."})
                        return
                    payload = json.loads(self.rfile.read(length))
                    if not isinstance(payload, dict):
                        self._json(400, {"error": "A valid session_id is required."})
                        return
                    try:
                        session_id = str(uuid.UUID(payload.get("session_id", "")))
                    except (ValueError, TypeError, AttributeError):
                        self._json(400, {"error": "A valid session_id is required."})
                        return
                    app.reset_session(session_id)
                    self._json(200, {"session_id": session_id, "reset": True})
                except (json.JSONDecodeError, UnicodeDecodeError):
                    self._json(400, {"error": "The request was not valid JSON."})
                return
            if route != "/api/chat":
                self._json(404, {"error": "Endpoint not found."})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length <= 0 or length > _MAX_BODY:
                    self._json(413, {"error": "Message is too large. Please shorten it and try again."})
                    return
                payload = json.loads(self.rfile.read(length))
                message = payload.get("message", "")
                raw_session = payload.get("session_id", "")
                if not isinstance(message, str) or not message.strip():
                    self._json(400, {"error": "Type a question before sending."})
                    return
                if len(message) > 8_000:
                    self._json(413, {"error": "Please keep each message under 8,000 characters."})
                    return
                try:
                    session_id = str(uuid.UUID(raw_session))
                except (ValueError, TypeError, AttributeError):
                    session_id = str(uuid.uuid4())
                answer = app.reply(session_id, message.strip())
                self._json(200, {"session_id": session_id, "answer": answer})
            except (json.JSONDecodeError, UnicodeDecodeError):
                traceback.print_exc()
                self._json(400, {"error": "The message was not valid JSON. Please try again."})
            except (RepoInvestigatorError, ValueError) as exc:
                traceback.print_exc()
                self._json(400, {"error": str(exc)})
            except Exception as exc:
                traceback.print_exc()
                self._json(500, {"error": str(exc) or exc.__class__.__name__})

    return Handler


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="repo-investigator-web", description="Start the RepoLens browser chat")
    parser.add_argument("repository", nargs="?", default=".", help="Repository to inspect (default: current directory)")
    parser.add_argument("--host", default="127.0.0.1", help="Local address to bind (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--provider", choices=["gemini", "groq", "ollama"], default="gemini")
    parser.add_argument("--model")
    parser.add_argument("--open", action="store_true", help="Open the chat URL in your browser")
    args = parser.parse_args(argv)

    try:
        snapshot = RepositoryLoader().load(args.repository)
    except (RepoInvestigatorError, ValueError) as exc:
        parser.error(str(exc))
    # build() loads an existing matching index, refreshes a stale one, or creates a missing one.
    # Keep the chat available if embeddings cannot initialize; retrieval has its own fallback.
    try:
        HybridIndex(snapshot).build()
        print("Repository index is ready.", flush=True)
    except Exception as exc:
        traceback.print_exc()
        print(f"Repository index could not be prepared; fallback tools remain available: {exc}", flush=True)
    app = ChatApplication(snapshot, args.provider, args.model)
    server = ThreadingHTTPServer((args.host, args.port), make_handler(app))
    url = f"http://{args.host}:{server.server_port}/"
    print(f"RepoLens is ready for: {snapshot.scan.root}")
    print(f"Open {url} in your browser (press Ctrl+C to stop).", flush=True)
    if args.open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping RepoLens web chat.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
