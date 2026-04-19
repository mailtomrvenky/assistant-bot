"""Tests for detect_intent — keyword path runs with no API calls;
the Claude fallback path uses a mock."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

import services.claude_service as svc


# ── Keyword path (no Claude call needed) ─────────────────────────────────────

async def test_intent_coach_what_should_i():
    assert await svc.detect_intent("what should I do today") == "coach"

async def test_intent_coach_what_next():
    assert await svc.detect_intent("what next") == "coach"

async def test_intent_coach_recommend():
    assert await svc.detect_intent("can you recommend something") == "coach"

async def test_intent_coach_low_energy():
    assert await svc.detect_intent("low energy today") == "coach"

async def test_intent_project_help_me_plan():
    assert await svc.detect_intent("help me plan a home server setup") == "project"

async def test_intent_project_lets_plan():
    assert await svc.detect_intent("lets plan the kitchen renovation") == "project"

async def test_intent_project_help_me_build():
    assert await svc.detect_intent("help me build a personal website") == "project"

async def test_intent_completion_done():
    assert await svc.detect_intent("done") == "completion"

async def test_intent_completion_finished():
    assert await svc.detect_intent("finished the report") == "completion"

async def test_intent_completion_completed():
    assert await svc.detect_intent("completed") == "completion"

async def test_intent_someday_list():
    assert await svc.detect_intent("show my someday list") == "someday"

async def test_intent_someday_keyword():
    # "someday I want to" also matches the project "i want to" keyword, so use
    # a message that unambiguously triggers only the someday path.
    assert await svc.detect_intent("someday I'll learn Rust") == "someday"


# ── Claude fallback path ──────────────────────────────────────────────────────

async def test_intent_fallback_calls_claude_and_returns_result():
    """Ambiguous message falls through to Claude; mock returns 'capture'."""
    mock_block = MagicMock()
    mock_block.type = "text"
    mock_block.text = "capture"
    mock_response = MagicMock()
    mock_response.content = [mock_block]

    with patch.object(svc._client.messages, "create", new=AsyncMock(return_value=mock_response)):
        result = await svc.detect_intent("xyzzy random nonsense 12345")

    assert result == "capture"


async def test_intent_fallback_unknown_claude_response_defaults_to_capture():
    """If Claude returns an unrecognised label, fall back to 'capture'."""
    mock_block = MagicMock()
    mock_block.type = "text"
    mock_block.text = "gibberish_label"
    mock_response = MagicMock()
    mock_response.content = [mock_block]

    with patch.object(svc._client.messages, "create", new=AsyncMock(return_value=mock_response)):
        result = await svc.detect_intent("something totally ambiguous xyz")

    assert result == "capture"


async def test_intent_fallback_valid_claude_intents():
    """Verify all valid intent labels pass through from Claude fallback."""
    for label in ("coach", "project", "completion", "someday", "unknown"):
        mock_block = MagicMock()
        mock_block.type = "text"
        mock_block.text = label
        mock_response = MagicMock()
        mock_response.content = [mock_block]

        with patch.object(svc._client.messages, "create", new=AsyncMock(return_value=mock_response)):
            result = await svc.detect_intent("totally ambiguous input xyz123")

        assert result == label
