"""Tests for pure helper functions that require no DB or API calls."""
from datetime import datetime, timezone, timedelta

from handlers.completion import _parse_duration, _time_since
from handlers.coach import _extract_context


# ── _parse_duration ───────────────────────────────────────────────────────────

def test_parse_duration_hours():
    assert _parse_duration("took me 2 hours") == 120

def test_parse_duration_single_hour():
    assert _parse_duration("1 hour") == 60

def test_parse_duration_minutes():
    assert _parse_duration("45 mins") == 45

def test_parse_duration_minutes_spelled_out():
    assert _parse_duration("took about 30 minutes") == 30

def test_parse_duration_half_hour():
    assert _parse_duration("half hour") == 30

def test_parse_duration_half_hour_hyphen():
    assert _parse_duration("half-hour") == 30

def test_parse_duration_quick():
    assert _parse_duration("quick") == 5

def test_parse_duration_shorthand_hours():
    assert _parse_duration("3h") == 180

def test_parse_duration_unknown_returns_none():
    assert _parse_duration("no idea") is None

def test_parse_duration_empty_returns_none():
    assert _parse_duration("") is None


# ── _time_since ───────────────────────────────────────────────────────────────

def _iso(days_ago: int) -> str:
    dt = datetime.now(timezone.utc) - timedelta(days=days_ago)
    return dt.isoformat()

def test_time_since_today():
    assert _time_since(_iso(0)) == "added today"

def test_time_since_yesterday():
    assert _time_since(_iso(1)) == "added yesterday"

def test_time_since_days():
    assert _time_since(_iso(4)) == "added 4 days ago"

def test_time_since_one_week():
    assert _time_since(_iso(7)) == "added 1 week ago"

def test_time_since_multiple_weeks():
    assert _time_since(_iso(14)) == "added 2 weeks ago"

def test_time_since_invalid_returns_empty():
    assert _time_since("not-a-date") == ""


# ── _extract_context ──────────────────────────────────────────────────────────

def test_extract_context_time_hours():
    ctx = _extract_context("I have 2 hours free")
    assert ctx["time"] == "2 hours"

def test_extract_context_time_single_hour():
    ctx = _extract_context("1 hour available")
    assert ctx["time"] == "1 hour"

def test_extract_context_time_minutes():
    ctx = _extract_context("only 30 mins")
    assert ctx["time"] == "30 minutes"

def test_extract_context_time_half_hour():
    ctx = _extract_context("half hour break")
    assert ctx["time"] == "30 minutes"

def test_extract_context_time_all_day():
    ctx = _extract_context("free all day today")
    assert ctx["time"] == "all day"

def test_extract_context_energy_low():
    ctx = _extract_context("feeling low energy today")
    assert ctx["energy"] == "low"

def test_extract_context_energy_tired():
    ctx = _extract_context("I'm exhausted")
    assert ctx["energy"] == "low"

def test_extract_context_energy_high():
    ctx = _extract_context("feeling very energized and motivated")
    assert ctx["energy"] == "high"

def test_extract_context_energy_medium_ok():
    ctx = _extract_context("feeling okay")
    assert ctx["energy"] == "medium"

def test_extract_context_defaults():
    ctx = _extract_context("what should I do")
    assert ctx["time"] == "unknown"
    assert ctx["energy"] == "medium"

def test_extract_context_combined():
    ctx = _extract_context("2 hours, low energy")
    assert ctx["time"] == "2 hours"
    assert ctx["energy"] == "low"
