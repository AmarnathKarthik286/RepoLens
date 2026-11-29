from __future__ import annotations

import pytest

from repo_investigator import web
from repo_investigator.web import ChatApplication


@pytest.mark.parametrize(
    ("provider", "expected_messages", "expected_chars"),
    [
        ("gemini", 8, 3_000),
        ("ollama", 8, 3_000),
        ("groq", 4, 1_200),
    ],
)
def test_provider_history_window_and_message_truncation(
    provider, expected_messages, expected_chars, monkeypatch
):
    monkeypatch.setattr(web, "ask", lambda *args, **kwargs: "r" * (expected_chars + 500))
    app = ChatApplication(snapshot=None, provider=provider, model=None)

    for _ in range(6):
        app.reply("session-a", "u" * (expected_chars + 500))

    history = app.sessions["session-a"].history
    assert len(history) == expected_messages
    assert all(len(message) == expected_chars for _, message in history)
    assert all(message.endswith("…") for _, message in history)


def test_recent_files_are_lru_bounded_and_passive(monkeypatch):
    prompts = []

    def answer(_snapshot, prompt, **_kwargs):
        prompts.append(prompt)
        return "Noted."

    monkeypatch.setattr(web, "ask", answer)
    app = ChatApplication(snapshot=None, provider="gemini", model=None)
    for path in ("src/a.py", "src/b.html", "config/c.toml", "docs/d.md", "data/e.json"):
        app.reply("session-a", f"Please inspect {path}")
    app.reply("session-a", "Revisit src/a.py")
    app.reply("session-a", "Now open src/f.yaml")

    state = app.sessions["session-a"]
    assert list(state.recent_files.values()) == [
        "config/c.toml", "docs/d.md", "data/e.json", "src/a.py", "src/f.yaml"
    ]
    assert "src/a.py" in state.recent_files.values()
    assert "src/b.html" in prompts[-1]
    assert "Passive background context" in prompts[-1]
    assert "only use if the user refers back" in prompts[-1]
    assert "always prioritize the user's current question" in prompts[-1]
    assert prompts[-1].endswith("Latest question:\nNow open src/f.yaml")


def test_recent_files_include_paths_from_assistant_answers(monkeypatch):
    monkeypatch.setattr(web, "ask", lambda *_args, **_kwargs: "See src/result.ts for details.")
    app = ChatApplication(snapshot=None, provider="ollama", model=None)

    app.reply("session-a", "Summarize this component")

    assert list(app.sessions["session-a"].recent_files.values()) == ["src/result.ts"]


def test_reset_clears_history_and_recent_files_without_affecting_other_sessions(monkeypatch):
    prompts = []

    def answer(_snapshot, prompt, **_kwargs):
        prompts.append(prompt)
        return "The result is in src/result.py."

    monkeypatch.setattr(web, "ask", answer)
    app = ChatApplication(snapshot=None, provider="gemini", model=None)
    app.reply("session-a", "Review src/input.py")
    app.reply("session-b", "Review src/other.py")

    app.reset_session("session-a")
    assert app.sessions["session-a"].history == []
    assert not app.sessions["session-a"].recent_files
    assert app.sessions["session-b"].history
    assert app.sessions["session-b"].recent_files

    app.reply("session-a", "Start a new topic")
    assert prompts[-1] == "Start a new topic"

