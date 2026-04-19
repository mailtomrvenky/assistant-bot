"""Tests for project visibility: stats, task drill-down, name search, project badge."""
import pytest

import database
from handlers.tasks import _progress_bar, _render_task_line, _render_grouped


@pytest.fixture(autouse=True)
async def isolated_db(tmp_path, monkeypatch):
    db_file = str(tmp_path / "test.db")
    monkeypatch.setattr(database, "DB_PATH", db_file)
    await database.init_db()


# ── Helper to build a project with tasks ───────────────────────────���─────────

async def _make_project(title: str, tasks: list[dict]) -> int:
    project_id = await database.create_project(title, f"Description for {title}")
    for t in tasks:
        await database.add_task(
            title=t["title"],
            category=t.get("category", "Work"),
            effort=t.get("effort", "medium"),
            urgency=t.get("urgency", "medium"),
            deadline=t.get("deadline"),
            is_someday=False,
            raw_input=t["title"],
            project_id=project_id,
        )
    return project_id


# ── get_projects_with_stats ───────────────────────────────────────────────────

async def test_projects_with_stats_no_projects():
    result = await database.get_projects_with_stats()
    assert result == []


async def test_projects_with_stats_counts():
    pid = await _make_project("Home Server", [
        {"title": "Buy hardware"},
        {"title": "Install OS"},
        {"title": "Configure network"},
    ])
    # Mark one done
    tasks = await database.get_project_tasks(pid)
    done_id = tasks["pending"][0]["id"]
    await database.mark_task_done(done_id)

    stats = await database.get_projects_with_stats()
    assert len(stats) == 1
    s = stats[0]
    assert s["title"] == "Home Server"
    assert s["total_tasks"] == 3
    assert s["done_tasks"] == 1
    assert s["pending_tasks"] == 2


async def test_projects_with_stats_zero_tasks():
    await database.create_project("Empty Project", "no tasks yet")
    stats = await database.get_projects_with_stats()
    assert len(stats) == 1
    assert stats[0]["total_tasks"] == 0
    assert stats[0]["done_tasks"] == 0
    assert stats[0]["pending_tasks"] == 0


async def test_projects_with_stats_multiple_projects():
    await _make_project("Project A", [{"title": "A1"}, {"title": "A2"}])
    await _make_project("Project B", [{"title": "B1"}])
    stats = await database.get_projects_with_stats()
    assert len(stats) == 2
    titles = {s["title"] for s in stats}
    assert titles == {"Project A", "Project B"}


# ── get_project_tasks ─────────────────────────────────────────────────────────

async def test_get_project_tasks_structure():
    pid = await _make_project("Renovation", [
        {"title": "Buy paint", "urgency": "high"},
        {"title": "Hire contractor", "urgency": "medium"},
    ])
    data = await database.get_project_tasks(pid)
    assert data is not None
    assert data["project"]["title"] == "Renovation"
    assert data["total"] == 2
    assert data["done_count"] == 0
    assert len(data["pending"]) == 2
    assert len(data["done"]) == 0


async def test_get_project_tasks_splits_done_pending():
    pid = await _make_project("Fitness", [
        {"title": "Run 5K"},
        {"title": "Meal prep"},
        {"title": "Buy shoes"},
    ])
    all_tasks = await database.get_project_tasks(pid)
    task_id = all_tasks["pending"][0]["id"]
    await database.mark_task_done(task_id)

    data = await database.get_project_tasks(pid)
    assert data["done_count"] == 1
    assert len(data["pending"]) == 2
    assert len(data["done"]) == 1
    assert data["total"] == 3


async def test_get_project_tasks_urgency_ordering():
    pid = await _make_project("Work", [
        {"title": "Low task", "urgency": "low"},
        {"title": "High task", "urgency": "high"},
        {"title": "Med task", "urgency": "medium"},
    ])
    data = await database.get_project_tasks(pid)
    pending = data["pending"]
    urgencies = [t["urgency"] for t in pending]
    assert urgencies.index("high") < urgencies.index("medium")
    assert urgencies.index("medium") < urgencies.index("low")


async def test_get_project_tasks_nonexistent():
    result = await database.get_project_tasks(99999)
    assert result is None


# ── find_project_by_name ──────────────────────────────────────────────────────

async def test_find_project_exact_match():
    await database.create_project("Home Server Setup", "desc")
    result = await database.find_project_by_name("Home Server Setup")
    assert result is not None
    assert result["title"] == "Home Server Setup"


async def test_find_project_case_insensitive():
    await database.create_project("Home Server Setup", "desc")
    result = await database.find_project_by_name("home server setup")
    assert result is not None


async def test_find_project_partial_match():
    await database.create_project("Home Server Setup", "desc")
    result = await database.find_project_by_name("Home Server")
    assert result is not None
    assert result["title"] == "Home Server Setup"


async def test_find_project_partial_match_case_insensitive():
    await database.create_project("Kitchen Renovation", "desc")
    result = await database.find_project_by_name("kitchen")
    assert result is not None


async def test_find_project_no_match():
    await database.create_project("Home Server", "desc")
    result = await database.find_project_by_name("Fitness Plan")
    assert result is None


async def test_find_project_exact_wins_over_partial():
    await database.create_project("Server", "desc1")
    await database.create_project("Home Server Setup", "desc2")
    result = await database.find_project_by_name("Server")
    assert result["title"] == "Server"


# ── get_pending_tasks includes project_title ─────────────────────────────────

async def test_pending_tasks_have_project_title():
    pid = await _make_project("My Project", [{"title": "Task inside project"}])
    tasks = await database.get_pending_tasks()
    project_tasks = [t for t in tasks if t.get("project_title") == "My Project"]
    assert len(project_tasks) == 1


async def test_pending_tasks_without_project_have_null_project_title():
    await database.add_task("Standalone", "Work", "low", "low", None, False, "standalone")
    tasks = await database.get_pending_tasks()
    standalone = [t for t in tasks if t["title"] == "Standalone"]
    assert len(standalone) == 1
    assert standalone[0]["project_title"] is None


# ── _progress_bar ─────────────────────────────────────────────────────────────

def test_progress_bar_zero():
    bar = _progress_bar(0, 10)
    assert bar == "░░░░░░░░░░"
    assert len(bar) == 10


def test_progress_bar_full():
    bar = _progress_bar(10, 10)
    assert bar == "██████████"


def test_progress_bar_half():
    bar = _progress_bar(5, 10)
    assert bar.count("█") == 5
    assert bar.count("░") == 5


def test_progress_bar_no_tasks():
    bar = _progress_bar(0, 0)
    assert "░" in bar


def test_progress_bar_partial():
    bar = _progress_bar(2, 8)
    # 2/8 = 25% → 2-3 filled out of 10
    filled = bar.count("█")
    assert 2 <= filled <= 3


# ── _render_task_line with project badge ─────────────────────────────────────

def test_render_task_line_shows_project_badge():
    task = {"title": "Config", "category": "Work", "deadline": None,
            "urgency": "medium", "project_title": "Home Server"}
    line = _render_task_line(task, show_project=True)
    assert "🔖 Home Server" in line


def test_render_task_line_hides_badge_when_flag_false():
    task = {"title": "Config", "category": "Work", "deadline": None,
            "urgency": "medium", "project_title": "Home Server"}
    line = _render_task_line(task, show_project=False)
    assert "🔖" not in line


def test_render_task_line_no_badge_when_no_project():
    task = {"title": "Buy milk", "category": "Personal", "deadline": None,
            "urgency": "low", "project_title": None}
    line = _render_task_line(task, show_project=True)
    assert "🔖" not in line


def test_render_grouped_shows_project_badge():
    tasks = [
        {"title": "A", "urgency": "high", "category": "Work",
         "deadline": None, "project_title": "Big Project"},
        {"title": "B", "urgency": "low", "category": "Work",
         "deadline": None, "project_title": None},
    ]
    output = _render_grouped(tasks, "Header", show_project=True)
    assert "🔖 Big Project" in output
    assert output.count("🔖") == 1
