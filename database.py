from __future__ import annotations

import aiosqlite
from config import DB_PATH

# Each tuple is (version: int, sql: str).
# Migration 1 is the initial schema — use CREATE TABLE IF NOT EXISTS so it is
# safe to apply against an existing database that predates the migration system.
# Future additions go here as new numbered entries:
#   (2, "ALTER TABLE tasks ADD COLUMN notes TEXT;"),
_MIGRATIONS: list[tuple[int, str]] = [
    (1, """
    CREATE TABLE IF NOT EXISTS projects (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        description TEXT,
        status TEXT DEFAULT 'active',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS tasks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        raw_input TEXT,
        title TEXT NOT NULL,
        category TEXT,
        effort TEXT CHECK(effort IN ('low', 'medium', 'high')),
        urgency TEXT CHECK(urgency IN ('low', 'medium', 'high')),
        deadline TEXT,
        is_someday BOOLEAN DEFAULT 0,
        status TEXT DEFAULT 'pending' CHECK(status IN ('pending', 'done', 'snoozed')),
        project_id INTEGER REFERENCES projects(id),
        actual_effort_minutes INTEGER,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        last_surfaced_at TIMESTAMP,
        completed_at TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS project_phases (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        project_id INTEGER REFERENCES projects(id),
        title TEXT NOT NULL,
        order_index INTEGER,
        status TEXT DEFAULT 'pending'
    );

    CREATE TABLE IF NOT EXISTS brainstorm_sessions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        raw_conversation TEXT,
        status TEXT DEFAULT 'active' CHECK(status IN ('active', 'saved', 'discarded')),
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """),
]


async def _run_migrations(db: aiosqlite.Connection) -> None:
    await db.execute("""
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version  INTEGER PRIMARY KEY,
            applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    await db.commit()

    async with db.execute("SELECT COALESCE(MAX(version), 0) FROM schema_migrations") as cur:
        row = await cur.fetchone()
        current_version: int = row[0]

    for version, sql in _MIGRATIONS:
        if version > current_version:
            # executescript issues an implicit COMMIT before running the script
            await db.executescript(sql)
            await db.execute(
                "INSERT INTO schema_migrations (version) VALUES (?)", (version,)
            )
            await db.commit()


async def init_db() -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await _run_migrations(db)


async def add_task(
    title: str,
    category: str,
    effort: str,
    urgency: str,
    deadline: str | None,
    is_someday: bool,
    raw_input: str,
    project_id: int | None = None,
) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """INSERT INTO tasks
               (title, category, effort, urgency, deadline, is_someday, raw_input, project_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (title, category, effort, urgency, deadline, 1 if is_someday else 0, raw_input, project_id),
        )
        await db.commit()
        return cursor.lastrowid


async def get_task(task_id: int) -> dict | None:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)) as cur:
            row = await cur.fetchone()
            return dict(row) if row else None


async def get_pending_tasks(limit: int = 20, exclude_someday: bool = True) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        someday_filter = "AND t.is_someday = 0" if exclude_someday else ""
        async with db.execute(
            f"""SELECT t.*, p.title as project_title
                FROM tasks t
                LEFT JOIN projects p ON t.project_id = p.id
                WHERE t.status = 'pending' {someday_filter}
                ORDER BY
                    CASE t.urgency WHEN 'high' THEN 3 WHEN 'medium' THEN 2 ELSE 1 END DESC,
                    CASE WHEN t.last_surfaced_at IS NULL THEN 0 ELSE 1 END ASC,
                    t.created_at ASC
                LIMIT ?""",
            (limit,),
        ) as cur:
            rows = await cur.fetchall()
            return [dict(r) for r in rows]


async def get_someday_tasks() -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT * FROM tasks WHERE is_someday = 1 AND status = 'pending' ORDER BY created_at ASC"
        ) as cur:
            rows = await cur.fetchall()
            return [dict(r) for r in rows]


async def mark_task_done(task_id: int, effort_minutes: int | None = None):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """UPDATE tasks
               SET status = 'done', completed_at = CURRENT_TIMESTAMP,
                   actual_effort_minutes = COALESCE(?, actual_effort_minutes)
               WHERE id = ?""",
            (effort_minutes, task_id),
        )
        await db.commit()


async def update_task_surfaced(task_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE tasks SET last_surfaced_at = CURRENT_TIMESTAMP WHERE id = ?",
            (task_id,),
        )
        await db.commit()


async def snooze_tasks(task_ids: list[int]):
    """Bump last_surfaced_at to now so tasks sink in priority ordering."""
    if not task_ids:
        return
    placeholders = ",".join("?" * len(task_ids))
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            f"UPDATE tasks SET last_surfaced_at = CURRENT_TIMESTAMP WHERE id IN ({placeholders})",
            task_ids,
        )
        await db.commit()


async def update_task(task_id: int, **fields):
    allowed = {"title", "category", "effort", "urgency", "deadline", "is_someday"}
    updates = {k: v for k, v in fields.items() if k in allowed}
    if not updates:
        return
    set_clause = ", ".join(f"{k} = ?" for k in updates)
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            f"UPDATE tasks SET {set_clause} WHERE id = ?",
            (*updates.values(), task_id),
        )
        await db.commit()


async def create_project(title: str, description: str) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "INSERT INTO projects (title, description) VALUES (?, ?)",
            (title, description),
        )
        await db.commit()
        return cursor.lastrowid


async def add_project_phase(project_id: int, title: str, order_index: int) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "INSERT INTO project_phases (project_id, title, order_index) VALUES (?, ?, ?)",
            (project_id, title, order_index),
        )
        await db.commit()
        return cursor.lastrowid


async def create_brainstorm_session() -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "INSERT INTO brainstorm_sessions (raw_conversation) VALUES ('')"
        )
        await db.commit()
        return cursor.lastrowid


async def update_brainstorm_session(session_id: int, raw_conversation: str, status: str = "active"):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE brainstorm_sessions SET raw_conversation = ?, status = ? WHERE id = ?",
            (raw_conversation, status, session_id),
        )
        await db.commit()


async def search_tasks(query: str, limit: int = 20) -> list[dict]:
    pattern = f"%{query}%"
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            """SELECT t.*, p.title as project_title
               FROM tasks t
               LEFT JOIN projects p ON t.project_id = p.id
               WHERE t.status = 'pending'
                 AND (t.title LIKE ? OR t.raw_input LIKE ? OR t.category LIKE ?)
               ORDER BY
                   CASE t.urgency WHEN 'high' THEN 3 WHEN 'medium' THEN 2 ELSE 1 END DESC,
                   t.created_at ASC
               LIMIT ?""",
            (pattern, pattern, pattern, limit),
        ) as cur:
            rows = await cur.fetchall()
            return [dict(r) for r in rows]


async def get_tasks_by_category(category: str) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            """SELECT t.*, p.title as project_title
               FROM tasks t
               LEFT JOIN projects p ON t.project_id = p.id
               WHERE t.status = 'pending' AND t.is_someday = 0
                 AND LOWER(t.category) = LOWER(?)
               ORDER BY
                   CASE t.urgency WHEN 'high' THEN 3 WHEN 'medium' THEN 2 ELSE 1 END DESC,
                   t.created_at ASC""",
            (category,),
        ) as cur:
            rows = await cur.fetchall()
            return [dict(r) for r in rows]


async def get_projects_with_stats() -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            """SELECT
                   p.id, p.title, p.description, p.created_at,
                   COUNT(t.id)                                          AS total_tasks,
                   SUM(CASE WHEN t.status = 'done'    THEN 1 ELSE 0 END) AS done_tasks,
                   SUM(CASE WHEN t.status = 'pending' THEN 1 ELSE 0 END) AS pending_tasks
               FROM projects p
               LEFT JOIN tasks t ON t.project_id = p.id
               WHERE p.status = 'active'
               GROUP BY p.id
               ORDER BY p.created_at DESC"""
        ) as cur:
            rows = await cur.fetchall()
            result = []
            for row in rows:
                d = dict(row)
                d["done_tasks"] = d["done_tasks"] or 0
                d["pending_tasks"] = d["pending_tasks"] or 0
                d["total_tasks"] = d["total_tasks"] or 0
                result.append(d)
            return result


async def get_project_tasks(project_id: int) -> dict | None:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row

        async with db.execute("SELECT * FROM projects WHERE id = ?", (project_id,)) as cur:
            project_row = await cur.fetchone()
        if not project_row:
            return None

        async with db.execute(
            """SELECT * FROM tasks WHERE project_id = ?
               ORDER BY
                   CASE status WHEN 'pending' THEN 0 ELSE 1 END ASC,
                   CASE urgency WHEN 'high' THEN 3 WHEN 'medium' THEN 2 ELSE 1 END DESC,
                   created_at ASC""",
            (project_id,),
        ) as cur:
            task_rows = await cur.fetchall()

        all_tasks = [dict(r) for r in task_rows]
        pending = [t for t in all_tasks if t["status"] == "pending"]
        done = [t for t in all_tasks if t["status"] == "done"]
        return {
            "project": dict(project_row),
            "pending": pending,
            "done": done,
            "total": len(all_tasks),
            "done_count": len(done),
        }


async def find_project_by_name(name: str) -> dict | None:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        # Exact match first
        async with db.execute(
            "SELECT * FROM projects WHERE LOWER(title) = LOWER(?) AND status = 'active'",
            (name,),
        ) as cur:
            row = await cur.fetchone()
            if row:
                return dict(row)
        # Partial match
        async with db.execute(
            "SELECT * FROM projects WHERE LOWER(title) LIKE LOWER(?) AND status = 'active' LIMIT 1",
            (f"%{name}%",),
        ) as cur:
            row = await cur.fetchone()
            return dict(row) if row else None


async def get_distinct_categories() -> list[str]:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            """SELECT DISTINCT category FROM tasks
               WHERE status = 'pending' AND is_someday = 0 AND category IS NOT NULL
               ORDER BY category"""
        ) as cur:
            rows = await cur.fetchall()
            return [row[0] for row in rows]


async def count_pending_tasks() -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT COUNT(*) FROM tasks WHERE status = 'pending' AND is_someday = 0") as cur:
            row = await cur.fetchone()
            return row[0] if row else 0
