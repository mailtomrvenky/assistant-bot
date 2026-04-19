import re
from telegram import Update
from telegram.ext import ContextTypes

import database

_URGENCY_LABEL = {"high": "🔴 High", "medium": "🟡 Medium", "low": "🟢 Low"}
_URGENCY_ORDER = ["high", "medium", "low"]


def _progress_bar(done: int, total: int, width: int = 10) -> str:
    if total == 0:
        return "░" * width
    filled = round(done / total * width)
    return "█" * filled + "░" * (width - filled)


def _render_task_line(t: dict, show_project: bool = False) -> str:
    deadline = f" ⏰ {t['deadline']}" if t.get("deadline") else ""
    project = f" 🔖 {t['project_title']}" if show_project and t.get("project_title") else ""
    return f"• {t['title']} [{t['category']}]{deadline}{project}"


def _group_by_urgency(tasks: list[dict]) -> dict[str, list[dict]]:
    groups: dict[str, list[dict]] = {u: [] for u in _URGENCY_ORDER}
    for t in tasks:
        groups.setdefault(t.get("urgency", "medium"), []).append(t)
    return groups


def _render_grouped(tasks: list[dict], header: str, show_project: bool = False) -> str:
    groups = _group_by_urgency(tasks)
    lines = [header, ""]
    for urgency in _URGENCY_ORDER:
        bucket = groups[urgency]
        if not bucket:
            continue
        lines.append(f"{_URGENCY_LABEL[urgency]}")
        for t in bucket:
            lines.append(_render_task_line(t, show_project=show_project))
        lines.append("")
    return "\n".join(lines).rstrip()


# ── /tasks [category] ─────────────────────────────────────────────────────────

async def handle_tasks_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    args = context.args
    if args:
        await _show_by_category(update, " ".join(args))
    else:
        await _show_all(update)


async def _show_all(update: Update):
    tasks = await database.get_pending_tasks(limit=100)
    if not tasks:
        await update.message.reply_text("No pending tasks! 🎉 Add some by describing them.")
        return

    # Show project badge only if at least one task has a project
    has_projects = any(t.get("project_title") for t in tasks)

    categories = await database.get_distinct_categories()
    cat_hint = ""
    if categories:
        cat_list = " · ".join(f"/tasks {c.lower()}" for c in categories[:6])
        cat_hint = f"\n\n💡 Filter: {cat_list}"

    header = f"📋 {len(tasks)} pending task{'s' if len(tasks) != 1 else ''}"
    body = _render_grouped(tasks, header, show_project=has_projects)
    msg = body + cat_hint + "\n\n🔍 /find <keyword>   🏗 /projects"

    if len(msg) > 4000:
        msg = msg[:3950] + "\n\n…(truncated — use /find or /projects to narrow down)"

    await update.message.reply_text(msg)


async def _show_by_category(update: Update, category: str):
    tasks = await database.get_tasks_by_category(category)
    if not tasks:
        categories = await database.get_distinct_categories()
        hint = ("\n\nKnown categories: " + ", ".join(categories)) if categories else ""
        await update.message.reply_text(f"No pending tasks in \"{category}\".{hint}")
        return

    has_projects = any(t.get("project_title") for t in tasks)
    header = f"📋 {len(tasks)} task{'s' if len(tasks) != 1 else ''} in {category.title()}"
    await update.message.reply_text(_render_grouped(tasks, header, show_project=has_projects))


# ── /projects ────────────────────────────────────────────────────────────────

async def handle_projects_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    projects = await database.get_projects_with_stats()
    if not projects:
        await update.message.reply_text(
            "No active projects yet.\n\n"
            "Start one by saying: \"help me plan <project name>\""
        )
        return

    lines = [f"🏗 Active Projects ({len(projects)})\n"]
    for p in projects:
        total = p["total_tasks"]
        done = p["done_tasks"]
        pending = p["pending_tasks"]
        bar = _progress_bar(done, total)
        progress = f"{bar}  {done}/{total} done"
        lines.append(f"📁 {p['title']}")
        lines.append(f"   {progress}  ·  {pending} pending")
        lines.append("")

    lines.append("Use /project <name> to see tasks")
    await update.message.reply_text("\n".join(lines))


# ── /project <name> ───────────────────────────────────────────────────────────

async def handle_project_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    args = context.args
    if not args:
        await update.message.reply_text(
            "Usage: /project <name>  e.g. /project home server\n\n"
            "Use /projects to list all active projects."
        )
        return

    name = " ".join(args)
    project_row = await database.find_project_by_name(name)
    if not project_row:
        await update.message.reply_text(
            f"No active project matching \"{name}\".\n\nUse /projects to see all projects."
        )
        return

    await _show_project_detail(update, project_row["id"])


async def _show_project_detail(update: Update, project_id: int):
    data = await database.get_project_tasks(project_id)
    if not data:
        await update.message.reply_text("Project not found.")
        return

    p = data["project"]
    total = data["total"]
    done_count = data["done_count"]
    pending = data["pending"]
    done = data["done"]

    bar = _progress_bar(done_count, total)
    lines = [
        f"📁 {p['title']}",
        f"{bar}  {done_count}/{total} tasks done",
    ]

    if p.get("description"):
        lines += ["", p["description"]]

    if pending:
        lines += ["", f"⏳ Pending ({len(pending)})"]
        groups = _group_by_urgency(pending)
        for urgency in _URGENCY_ORDER:
            bucket = groups[urgency]
            if not bucket:
                continue
            lines.append(f"\n{_URGENCY_LABEL[urgency]}")
            for t in bucket:
                deadline = f" ⏰ {t['deadline']}" if t.get("deadline") else ""
                lines.append(f"  • {t['title']}{deadline}")

    if done:
        lines += ["", f"✅ Done ({len(done)})"]
        for t in done:
            lines.append(f"  ✓ {t['title']}")

    await update.message.reply_text("\n".join(lines))


# ── /find <keyword> ───────────────────────────────────────────────────────────

async def handle_find_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    args = context.args
    if not args:
        await update.message.reply_text("Usage: /find <keyword>  e.g. /find dentist")
        return
    await _do_find(update, " ".join(args))


async def handle_find_natural(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    query = re.sub(
        r"^(find tasks?|search tasks?|search for|find my|look for|show tasks? about|tasks? about|tasks? with)\s*",
        "",
        text,
        flags=re.IGNORECASE,
    ).strip()

    if not query:
        await update.message.reply_text(
            "What would you like to search for? e.g. \"find tasks about work\""
        )
        return

    await _do_find(update, query)


async def _do_find(update: Update, query: str):
    tasks = await database.search_tasks(query)
    if not tasks:
        await update.message.reply_text(f"No tasks matching \"{query}\".")
        return

    lines = [f"🔍 {len(tasks)} task{'s' if len(tasks) != 1 else ''} matching \"{query}\"\n"]
    for t in tasks:
        dot = {"high": "🔴", "medium": "🟡", "low": "🟢"}.get(t.get("urgency", "medium"), "⚪")
        deadline = f" ⏰ {t['deadline']}" if t.get("deadline") else ""
        project = f" 🔖 {t['project_title']}" if t.get("project_title") else ""
        lines.append(f"{dot} {t['title']} [{t['category']}]{deadline}{project}")

    await update.message.reply_text("\n".join(lines))
