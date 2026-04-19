"""Tests for database.py — all DB operations run against a temp file so each
connection call gets the same on-disk database (unlike :memory: which creates
an independent database per connection)."""
import pytest
import aiosqlite

import database


@pytest.fixture(autouse=True)
async def isolated_db(tmp_path, monkeypatch):
    """Point DB_PATH at a fresh temp file and initialise schema before each test."""
    db_file = str(tmp_path / "test.db")
    monkeypatch.setattr(database, "DB_PATH", db_file)
    await database.init_db()
    return db_file


# ── Migration system ──────────────────────────────────────────────────────────

async def test_init_creates_all_tables(monkeypatch, tmp_path):
    db_file = str(tmp_path / "fresh.db")
    monkeypatch.setattr(database, "DB_PATH", db_file)
    await database.init_db()

    async with aiosqlite.connect(db_file) as db:
        async with db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        ) as cur:
            tables = {row[0] for row in await cur.fetchall()}

    expected = {"projects", "tasks", "project_phases", "brainstorm_sessions", "schema_migrations"}
    assert expected.issubset(tables)


async def test_migration_version_tracked():
    async with aiosqlite.connect(database.DB_PATH) as db:
        async with db.execute("SELECT version FROM schema_migrations ORDER BY version") as cur:
            versions = [row[0] for row in await cur.fetchall()]
    assert versions == [1]


async def test_init_idempotent():
    """Running init_db a second time must not raise or duplicate migrations."""
    await database.init_db()

    async with aiosqlite.connect(database.DB_PATH) as db:
        async with db.execute("SELECT COUNT(*) FROM schema_migrations") as cur:
            count = (await cur.fetchone())[0]
    assert count == 1


# ── Task CRUD ─────────────────────────────────────────────────────────────────

async def test_add_and_get_task():
    task_id = await database.add_task(
        title="Buy groceries",
        category="Personal",
        effort="low",
        urgency="medium",
        deadline=None,
        is_someday=False,
        raw_input="buy groceries",
    )
    assert isinstance(task_id, int)

    task = await database.get_task(task_id)
    assert task is not None
    assert task["title"] == "Buy groceries"
    assert task["category"] == "Personal"
    assert task["effort"] == "low"
    assert task["urgency"] == "medium"
    assert task["is_someday"] == 0
    assert task["status"] == "pending"


async def test_get_task_missing_returns_none():
    result = await database.get_task(99999)
    assert result is None


async def test_get_pending_tasks_urgency_ordering():
    await database.add_task("Low task", "Work", "low", "low", None, False, "low task")
    await database.add_task("High task", "Work", "low", "high", None, False, "high task")
    await database.add_task("Medium task", "Work", "low", "medium", None, False, "medium task")

    tasks = await database.get_pending_tasks()
    urgencies = [t["urgency"] for t in tasks]
    assert urgencies.index("high") < urgencies.index("medium")
    assert urgencies.index("medium") < urgencies.index("low")


async def test_get_pending_tasks_excludes_someday_by_default():
    await database.add_task("Someday task", "Personal", "low", "low", None, True, "someday task")
    await database.add_task("Normal task", "Work", "low", "medium", None, False, "normal task")

    tasks = await database.get_pending_tasks()
    titles = [t["title"] for t in tasks]
    assert "Normal task" in titles
    assert "Someday task" not in titles


async def test_get_pending_tasks_include_someday():
    await database.add_task("Someday task", "Personal", "low", "low", None, True, "someday task")

    tasks = await database.get_pending_tasks(exclude_someday=False)
    titles = [t["title"] for t in tasks]
    assert "Someday task" in titles


async def test_get_someday_tasks():
    await database.add_task("Learn Rust", "Learning", "high", "low", None, True, "someday learn rust")
    await database.add_task("Fix tap", "Home", "low", "medium", None, False, "fix tap")

    someday = await database.get_someday_tasks()
    titles = [t["title"] for t in someday]
    assert "Learn Rust" in titles
    assert "Fix tap" not in titles


async def test_mark_task_done():
    task_id = await database.add_task("Task A", "Work", "low", "medium", None, False, "task a")
    await database.mark_task_done(task_id)

    task = await database.get_task(task_id)
    assert task["status"] == "done"
    assert task["completed_at"] is not None


async def test_mark_task_done_with_effort():
    task_id = await database.add_task("Task B", "Work", "medium", "high", None, False, "task b")
    await database.mark_task_done(task_id, effort_minutes=45)

    task = await database.get_task(task_id)
    assert task["status"] == "done"
    assert task["actual_effort_minutes"] == 45


async def test_mark_task_done_excluded_from_pending():
    task_id = await database.add_task("Task C", "Work", "low", "low", None, False, "task c")
    await database.mark_task_done(task_id)

    pending = await database.get_pending_tasks()
    ids = [t["id"] for t in pending]
    assert task_id not in ids


async def test_update_task_fields():
    task_id = await database.add_task("Old title", "Personal", "low", "low", None, False, "old")
    await database.update_task(task_id, title="New title", urgency="high")

    task = await database.get_task(task_id)
    assert task["title"] == "New title"
    assert task["urgency"] == "high"
    assert task["effort"] == "low"  # unchanged


async def test_update_task_ignores_unknown_fields():
    task_id = await database.add_task("Task", "Work", "low", "low", None, False, "task")
    # Should not raise even with unrecognised field name
    await database.update_task(task_id, nonexistent_field="value")
    task = await database.get_task(task_id)
    assert task["title"] == "Task"


async def test_snooze_tasks_updates_last_surfaced():
    id1 = await database.add_task("T1", "Work", "low", "low", None, False, "t1")
    id2 = await database.add_task("T2", "Work", "low", "low", None, False, "t2")

    await database.snooze_tasks([id1, id2])

    t1 = await database.get_task(id1)
    t2 = await database.get_task(id2)
    assert t1["last_surfaced_at"] is not None
    assert t2["last_surfaced_at"] is not None


async def test_snooze_tasks_empty_list_is_noop():
    await database.snooze_tasks([])  # must not raise


async def test_update_task_surfaced():
    task_id = await database.add_task("Task", "Work", "low", "low", None, False, "task")
    await database.update_task_surfaced(task_id)

    task = await database.get_task(task_id)
    assert task["last_surfaced_at"] is not None


# ── Unsurfaced tasks float to the top ────────────────────────────────────────

async def test_unsurfaced_tasks_precede_surfaced():
    id_surfaced = await database.add_task("Surfaced", "Work", "low", "medium", None, False, "s")
    id_fresh = await database.add_task("Fresh", "Work", "low", "medium", None, False, "f")

    await database.update_task_surfaced(id_surfaced)

    tasks = await database.get_pending_tasks()
    ids = [t["id"] for t in tasks]
    assert ids.index(id_fresh) < ids.index(id_surfaced)


# ── Projects ──────────────────────────────────────────────────────────────────

async def test_create_project():
    project_id = await database.create_project("Home Server", "Set up a home server")
    assert isinstance(project_id, int)


async def test_add_project_phase():
    project_id = await database.create_project("Home Server", "desc")
    phase_id = await database.add_project_phase(project_id, "Hardware setup", 1)
    assert isinstance(phase_id, int)


async def test_task_linked_to_project():
    project_id = await database.create_project("Proj", "desc")
    task_id = await database.add_task(
        "Phase 1 task", "Work", "medium", "high", None, False, "raw", project_id=project_id
    )
    task = await database.get_task(task_id)
    assert task["project_id"] == project_id


# ── Counts ────────────────────────────────────────────────────────────────────

async def test_count_pending_tasks():
    assert await database.count_pending_tasks() == 0

    await database.add_task("T1", "Work", "low", "low", None, False, "t1")
    await database.add_task("T2", "Work", "low", "low", None, False, "t2")
    await database.add_task("Someday", "Personal", "low", "low", None, True, "s")

    assert await database.count_pending_tasks() == 2  # someday excluded


async def test_count_pending_tasks_excludes_done():
    task_id = await database.add_task("T1", "Work", "low", "low", None, False, "t1")
    assert await database.count_pending_tasks() == 1

    await database.mark_task_done(task_id)
    assert await database.count_pending_tasks() == 0
