"""
Personal Assistant MCP Server
=============================
Connects Claude to three kinds of backends:
  1. Database     -> a SQLite task list (add / list / complete / delete)
  2. Calendar     -> local events stored in the same SQLite file
  3. External API -> live weather from Open-Meteo (free, no API key)

Runs over stdio so Claude Desktop / Claude Code can launch it directly.
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx
from mcp.server.mcpserver import MCPServer  # MCP Python SDK v2 (was FastMCP in v1)
from mcp.server.mcpserver.exceptions import ToolError  # message is shown to Claude

# Data file lives next to this script unless overridden.
DB_PATH = Path(os.environ.get("ASSISTANT_DB", Path(__file__).with_name("assistant.db")))

mcp = MCPServer(
    "personal-assistant",
    instructions="Personal assistant: manage a to-do list, a local calendar, and check the weather.",
)


# ---------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------
def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with closing(get_conn()) as conn, conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS tasks (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                title      TEXT NOT NULL,
                priority   TEXT NOT NULL DEFAULT 'medium'
                           CHECK (priority IN ('low', 'medium', 'high')),
                due_date   TEXT,               -- YYYY-MM-DD, optional
                done       INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS events (
                id       INTEGER PRIMARY KEY AUTOINCREMENT,
                title    TEXT NOT NULL,
                start    TEXT NOT NULL,        -- YYYY-MM-DD HH:MM
                end      TEXT NOT NULL,        -- YYYY-MM-DD HH:MM
                location TEXT
            );
            """
        )


def parse_date(value: str) -> str:
    """Validate YYYY-MM-DD and return it normalised."""
    try:
        return datetime.strptime(value, "%Y-%m-%d").date().isoformat()
    except ValueError as exc:
        raise ToolError(f"Invalid date '{value}'. Use YYYY-MM-DD.") from exc


def parse_dt(value: str) -> datetime:
    try:
        return datetime.strptime(value, "%Y-%m-%d %H:%M")
    except ValueError as exc:
        raise ToolError(f"Invalid date-time '{value}'. Use 'YYYY-MM-DD HH:MM'.") from exc


# ---------------------------------------------------------------------------
# 1. DATABASE: task tools
# ---------------------------------------------------------------------------
@mcp.tool()
def add_task(title: str, priority: str = "medium", due_date: str | None = None) -> str:
    """Add a task to the to-do list.

    Args:
        title: What needs doing.
        priority: 'low', 'medium' or 'high'.
        due_date: Optional due date as YYYY-MM-DD.
    """
    title = title.strip()
    if not title:
        raise ToolError("Task title cannot be empty.")
    priority = priority.lower()
    if priority not in ("low", "medium", "high"):
        raise ToolError("Priority must be 'low', 'medium' or 'high'.")
    due = parse_date(due_date) if due_date else None

    with closing(get_conn()) as conn, conn:
        cur = conn.execute(
            "INSERT INTO tasks (title, priority, due_date, created_at) VALUES (?, ?, ?, ?)",
            (title, priority, due, datetime.now().isoformat(timespec="seconds")),
        )
    return f"Added task #{cur.lastrowid}: {title} (priority {priority}{', due ' + due if due else ''})"


@mcp.tool()
def list_tasks(status: str = "open") -> str:
    """List tasks.

    Args:
        status: 'open' (default), 'done' or 'all'.
    """
    filters = {"open": "WHERE done = 0", "done": "WHERE done = 1", "all": ""}
    if status not in filters:
        raise ToolError("Status must be 'open', 'done' or 'all'.")

    order = (
        "ORDER BY done, CASE priority WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, "
        "due_date IS NULL, due_date, id"
    )
    with closing(get_conn()) as conn:
        rows = conn.execute(f"SELECT * FROM tasks {filters[status]} {order}").fetchall()

    if not rows:
        return f"No {status} tasks."
    today = date.today().isoformat()
    lines = []
    for r in rows:
        mark = "x" if r["done"] else " "
        due = ""
        if r["due_date"]:
            overdue = not r["done"] and r["due_date"] < today
            due = f" | due {r['due_date']}{' (OVERDUE)' if overdue else ''}"
        lines.append(f"[{mark}] #{r['id']} {r['title']} | {r['priority']}{due}")
    return "\n".join(lines)


@mcp.tool()
def complete_task(task_id: int) -> str:
    """Mark a task as done by its id."""
    with closing(get_conn()) as conn, conn:
        cur = conn.execute("UPDATE tasks SET done = 1 WHERE id = ?", (task_id,))
    if cur.rowcount == 0:
        raise ToolError(f"No task with id {task_id}.")
    return f"Task #{task_id} marked done."


@mcp.tool()
def delete_task(task_id: int) -> str:
    """Delete a task permanently by its id."""
    with closing(get_conn()) as conn, conn:
        cur = conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
    if cur.rowcount == 0:
        raise ToolError(f"No task with id {task_id}.")
    return f"Task #{task_id} deleted."


# ---------------------------------------------------------------------------
# 2. CALENDAR: event tools
# ---------------------------------------------------------------------------
@mcp.tool()
def add_event(title: str, start: str, end: str, location: str | None = None) -> str:
    """Add a calendar event. Warns if it overlaps an existing event.

    Args:
        title: Event name.
        start: Start as 'YYYY-MM-DD HH:MM' (24-hour).
        end: End as 'YYYY-MM-DD HH:MM' (24-hour).
        location: Optional place.
    """
    s, e = parse_dt(start), parse_dt(end)
    if e <= s:
        raise ToolError("Event end must be after its start.")
    s_txt, e_txt = s.strftime("%Y-%m-%d %H:%M"), e.strftime("%Y-%m-%d %H:%M")

    with closing(get_conn()) as conn, conn:
        clashes = conn.execute(
            "SELECT title, start, end FROM events WHERE start < ? AND end > ?",
            (e_txt, s_txt),
        ).fetchall()
        cur = conn.execute(
            "INSERT INTO events (title, start, end, location) VALUES (?, ?, ?, ?)",
            (title.strip(), s_txt, e_txt, location),
        )

    msg = f"Added event #{cur.lastrowid}: {title} {s_txt} -> {e_txt}"
    if clashes:
        names = ", ".join(f"'{c['title']}' ({c['start']}-{c['end'][-5:]})" for c in clashes)
        msg += f"\nWarning: overlaps with {names}"
    return msg


@mcp.tool()
def list_events(start_date: str | None = None, days: int = 7) -> str:
    """List calendar events in a date range.

    Args:
        start_date: First day as YYYY-MM-DD (default: today).
        days: How many days to include (default 7, max 90).
    """
    first = date.fromisoformat(parse_date(start_date)) if start_date else date.today()
    days = max(1, min(days, 90))
    last = first + timedelta(days=days)

    with closing(get_conn()) as conn:
        rows = conn.execute(
            "SELECT * FROM events WHERE start >= ? AND start < ? ORDER BY start",
            (first.isoformat(), last.isoformat()),
        ).fetchall()

    if not rows:
        return f"No events from {first} to {last - timedelta(days=1)}."
    return "\n".join(
        f"#{r['id']} {r['start']} - {r['end'][-5:]} | {r['title']}"
        + (f" @ {r['location']}" if r["location"] else "")
        for r in rows
    )


@mcp.tool()
def delete_event(event_id: int) -> str:
    """Delete a calendar event by its id."""
    with closing(get_conn()) as conn, conn:
        cur = conn.execute("DELETE FROM events WHERE id = ?", (event_id,))
    if cur.rowcount == 0:
        raise ToolError(f"No event with id {event_id}.")
    return f"Event #{event_id} deleted."


# ---------------------------------------------------------------------------
# 3. EXTERNAL API: weather (Open-Meteo, no key needed)
# ---------------------------------------------------------------------------
WEATHER_CODES = {
    0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "overcast",
    45: "fog", 48: "freezing fog", 51: "light drizzle", 53: "drizzle",
    55: "heavy drizzle", 61: "light rain", 63: "rain", 65: "heavy rain",
    71: "light snow", 73: "snow", 75: "heavy snow", 80: "rain showers",
    81: "heavy showers", 82: "violent showers", 95: "thunderstorm",
    96: "thunderstorm with hail", 99: "severe thunderstorm with hail",
}


@mcp.tool()
async def get_weather(city: str, days: int = 3) -> str:
    """Get current weather and a short daily forecast for a city.

    Args:
        city: City name, e.g. 'Hyderabad' or 'London'.
        days: Forecast days, 1-7 (default 3).
    """
    days = max(1, min(days, 7))
    try:
        place, data = await _fetch_weather(city, days)
    except httpx.HTTPError as exc:
        raise ToolError(f"Weather service unavailable right now ({type(exc).__name__}). Try again later.") from exc

    cur = data["current"]
    name = ", ".join(p for p in (place.get("name"), place.get("country")) if p)
    lines = [
        f"Weather for {name}",
        f"Now: {cur['temperature_2m']}°C, {WEATHER_CODES.get(cur['weather_code'], 'unknown')}, "
        f"humidity {cur['relative_humidity_2m']}%, wind {cur['wind_speed_10m']} km/h",
        "Forecast:",
    ]
    d = data["daily"]
    for i, day in enumerate(d["time"]):
        lines.append(
            f"  {day}: {d['temperature_2m_min'][i]}–{d['temperature_2m_max'][i]}°C, "
            f"{WEATHER_CODES.get(d['weather_code'][i], 'unknown')}, "
            f"rain chance {d['precipitation_probability_max'][i]}%"
        )
    return "\n".join(lines)


async def _fetch_weather(city: str, days: int) -> tuple[dict, dict]:
    """Geocode the city, then fetch its forecast from Open-Meteo."""
    async with httpx.AsyncClient(timeout=15) as client:
        geo = await client.get(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": city, "count": 1},
        )
        geo.raise_for_status()
        results = geo.json().get("results")
        if not results:
            raise ToolError(f"Could not find a city called '{city}'.")
        place = results[0]

        fc = await client.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": place["latitude"],
                "longitude": place["longitude"],
                "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,weather_code",
                "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code",
                "timezone": "auto",
                "forecast_days": days,
            },
        )
        fc.raise_for_status()
        return place, fc.json()


# ---------------------------------------------------------------------------
# Combined tool + resource + prompt (shows the other MCP primitives)
# ---------------------------------------------------------------------------
@mcp.tool()
def daily_briefing() -> str:
    """Today's agenda: events today plus open tasks that are due or overdue."""
    today = date.today().isoformat()
    with closing(get_conn()) as conn:
        events = conn.execute(
            "SELECT * FROM events WHERE start LIKE ? ORDER BY start", (f"{today}%",)
        ).fetchall()
        tasks = conn.execute(
            "SELECT * FROM tasks WHERE done = 0 AND due_date IS NOT NULL AND due_date <= ? "
            "ORDER BY due_date",
            (today,),
        ).fetchall()

    out = [f"Briefing for {today}", "", "Events today:"]
    out += [f"  {e['start'][-5:]}-{e['end'][-5:]} {e['title']}" for e in events] or ["  none"]
    out += ["", "Tasks due or overdue:"]
    out += [
        f"  #{t['id']} {t['title']} ({t['priority']}, due {t['due_date']})" for t in tasks
    ] or ["  none"]
    return "\n".join(out)


@mcp.resource("assistant://stats")
def stats() -> str:
    """Quick counts of tasks and upcoming events."""
    with closing(get_conn()) as conn:
        open_t = conn.execute("SELECT COUNT(*) FROM tasks WHERE done = 0").fetchone()[0]
        done_t = conn.execute("SELECT COUNT(*) FROM tasks WHERE done = 1").fetchone()[0]
        upcoming = conn.execute(
            "SELECT COUNT(*) FROM events WHERE start >= ?",
            (datetime.now().strftime("%Y-%m-%d %H:%M"),),
        ).fetchone()[0]
    return f"Open tasks: {open_t}\nCompleted tasks: {done_t}\nUpcoming events: {upcoming}"


@mcp.prompt()
def plan_my_day(city: str) -> str:
    """Ask Claude to plan the day using tasks, calendar and weather."""
    return (
        f"Use daily_briefing, list_tasks and get_weather for {city}. "
        "Then suggest a realistic schedule for today: fit the high-priority tasks "
        "around my events, and flag anything outdoors if the weather looks bad."
    )


init_db()

if __name__ == "__main__":
    mcp.run()  # stdio transport
