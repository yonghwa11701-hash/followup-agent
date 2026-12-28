import subprocess
import urllib.error

import claret_adapter
import followup

THREAD = {"id": "T1", "contact": "Priya Shah", "company": "Northgate", "subject": "Growth capital",
          "messages": [{"from": "them", "date": "2026-12-10", "text": "What are your terms?"}]}
STYLE = {"tone": "warm", "greeting": "Hi", "sign_off": "Best"}
PRED = {"status": "live", "action": "reply", "reason": "They asked a question."}


def _http_401(*args, **kwargs):
    raise urllib.error.HTTPError("https://example.invalid", 401, "Unauthorized", {}, None)


def _no_cli(*args, **kwargs):
    raise FileNotFoundError("claude")


def _use_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-do-not-print")
    monkeypatch.setattr(followup.urllib.request, "urlopen", _http_401)
    monkeypatch.setattr(subprocess, "run", _no_cli)


def test_api_failure_is_shown_and_key_is_not(monkeypatch, capsys):
    _use_key(monkeypatch)
    text, engine = followup.draft(THREAD, "We owe a reply", "Reply", offline=False)
    assert text == followup.template(THREAD, "We owe a reply")
    assert engine == "template (model unavailable: HTTP 401)"
    err = capsys.readouterr().err
    assert "T1" in err and "HTTP 401" in err and "test-key" not in err


def test_missing_cli_is_shown(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setattr(subprocess, "run", _no_cli)
    _, engine = followup.draft(THREAD, "We owe a reply", "Reply", offline=False)
    assert engine == "template (model unavailable: claude command not found)"


def test_claret_draft_is_not_labelled_claude_when_claude_failed(monkeypatch):
    _use_key(monkeypatch)
    thread = {**THREAD, "_owner": "Eleanor Whitcombe"}
    text, engine = claret_adapter._claude_draft(thread, PRED, STYLE, "base draft")
    assert text == "base draft"
    assert engine == "template (model unavailable: API: HTTP 401; CLI: claude command not found)"
