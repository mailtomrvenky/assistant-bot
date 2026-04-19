"""Tests for the task lookup features: search, category filter, grouped view."""
import pytest

import database
from handlers.tasks import _group_by_urgency, _render_grouped, _render_task_line


@pytest.fixture(autouse=True)
async def isolated_db(tmp_path, monkeypatch):
    db_file = str(tmp_path / "test.db")
    monkeypatch.setattr(database, "DB_PATH", db_file)
    await database.init_db()


# ── database.search_tasks ─────────────────────────────────────────────────────

async def test_search_by_title():
    await database.add_task("Fix bathroom tap", "Home", "low", "medium", None, False, "fix tap")
    await database.add_task("Buy groceries", "Personal", "low", "low", None, False, "buy groceries")

    results = await database.search_tasks("bathroom")
    assert len(results) == 1
    assert results[0]["title"] == "Fix bathroom tap"


async def test_search_by_raw_input():
    await database.add_task("Tap repair", "Home", "low", "medium", None, False, "fix the leaky faucet")

    results = await database.search_tasks("leaky")
    assert len(results) == 1
    assert results[0]["title"] == "Tap repair"


async def test_search_by_category():
    await database.add_task("Task A", "Work", "low", "medium", None, False, "task a")
    await database.add_task("Task B", "Personal", "low", "low", None, False, "task b")

    results = await database.search_tasks("Work")
    assert any(t["title"] == "Task A" for t in results)


async def test_search_case_insensitive():
    await database.add_task("Doctor appointment", "Health", "low", "high", None, False, "doctor")

    assert len(await database.search_tasks("DOCTOR")) == 1
    assert len(await database.search_tasks("doctor")) == 1
    assert len(await database.search_tasks("Doctor")) == 1


async def test_search_no_match_returns_empty():
    await database.add_task("Some task", "Work", "low", "low", None, False, "some task")
    assert await database.search_tasks("zzznomatch") == []


async def test_search_excludes_done_tasks():
    task_id = await database.add_task("Done task", "Work", "low", "low", None, False, "done task")
    await database.mark_task_done(task_id)

    results = await database.search_tasks("done task")
    assert all(t["status"] == "pending" for t in results)


async def test_search_urgency_ordering():
    await database.add_task("Low match", "Work", "low", "low", None, False, "match thing")
    await database.add_task("High match", "Work", "low", "high", None, False, "match thing")

    results = await database.search_tasks("match")
    urgencies = [t["urgency"] for t in results]
    assert urgencies.index("high") < urgencies.index("low")


# ── database.get_tasks_by_category ───────────────────────────────────────────

async def test_get_tasks_by_category():
    await database.add_task("Work task", "Work", "low", "medium", None, False, "work")
    await database.add_task("Personal task", "Personal", "low", "low", None, False, "personal")

    results = await database.get_tasks_by_category("Work")
    assert len(results) == 1
    assert results[0]["title"] == "Work task"


async def test_get_tasks_by_category_case_insensitive():
    await database.add_task("Work task", "Work", "low", "medium", None, False, "work")

    assert len(await database.get_tasks_by_category("work")) == 1
    assert len(await database.get_tasks_by_category("WORK")) == 1


async def test_get_tasks_by_category_excludes_someday():
    await database.add_task("Work someday", "Work", "low", "low", None, True, "work someday")
    await database.add_task("Work now", "Work", "low", "medium", None, False, "work now")

    results = await database.get_tasks_by_category("Work")
    titles = [t["title"] for t in results]
    assert "Work now" in titles
    assert "Work someday" not in titles


async def test_get_tasks_by_category_unknown_returns_empty():
    await database.add_task("Some task", "Work", "low", "low", None, False, "some")
    assert await database.get_tasks_by_category("Nonexistent") == []


# ── database.get_distinct_categories ─────────────────────────────────────────

async def test_get_distinct_categories():
    await database.add_task("T1", "Work", "low", "low", None, False, "t1")
    await database.add_task("T2", "Work", "low", "low", None, False, "t2")
    await database.add_task("T3", "Personal", "low", "low", None, False, "t3")

    cats = await database.get_distinct_categories()
    assert set(cats) == {"Work", "Personal"}


async def test_get_distinct_categories_excludes_done():
    task_id = await database.add_task("Done", "Finance", "low", "low", None, False, "d")
    await database.mark_task_done(task_id)
    await database.add_task("Active", "Work", "low", "low", None, False, "a")

    cats = await database.get_distinct_categories()
    assert "Finance" not in cats
    assert "Work" in cats


# ── handlers/tasks.py pure helpers ───────────────────────────────────────────

def _make_task(title, urgency, category="Work", deadline=None):
    return {"title": title, "urgency": urgency, "category": category, "deadline": deadline}


def test_group_by_urgency_buckets():
    tasks = [
        _make_task("A", "high"),
        _make_task("B", "low"),
        _make_task("C", "medium"),
        _make_task("D", "high"),
    ]
    groups = _group_by_urgency(tasks)
    assert len(groups["high"]) == 2
    assert len(groups["medium"]) == 1
    assert len(groups["low"]) == 1


def test_render_task_line_with_deadline():
    task = _make_task("Fix tap", "medium", deadline="2026-05-01")
    line = _render_task_line(task)
    assert "Fix tap" in line
    assert "2026-05-01" in line


def test_render_task_line_without_deadline():
    task = _make_task("Buy milk", "low")
    line = _render_task_line(task)
    assert "Buy milk" in line
    assert "⏰" not in line


def test_render_grouped_contains_urgency_headers():
    tasks = [_make_task("A", "high"), _make_task("B", "low")]
    output = _render_grouped(tasks, "📋 2 tasks")
    assert "🔴 High" in output
    assert "🟢 Low" in output
    assert "🟡 Medium" not in output  # no medium tasks


def test_render_grouped_skips_empty_buckets():
    tasks = [_make_task("Only medium", "medium")]
    output = _render_grouped(tasks, "Header")
    assert "🔴 High" not in output
    assert "🟢 Low" not in output
    assert "🟡 Medium" in output
