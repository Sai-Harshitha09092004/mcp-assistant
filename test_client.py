"""Smoke test: launches server.py over stdio and calls every tool like Claude would."""

import asyncio
import os
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SERVER = Path(__file__).with_name("server.py")


def text(result) -> str:
    return "\n".join(c.text for c in result.content if hasattr(c, "text"))


async def main() -> None:
    db = Path(tempfile.gettempdir()) / "mcp_smoke_test.db"
    db.unlink(missing_ok=True)
    params = StdioServerParameters(
        command=sys.executable,
        args=[str(SERVER)],
        env={**os.environ, "ASSISTANT_DB": str(db)},
    )
    today = date.today()
    tomorrow = today + timedelta(days=1)

    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            tools = await session.list_tools()
            print("TOOLS:", [t.name for t in tools.tools])
            prompts = await session.list_prompts()
            print("PROMPTS:", [p.name for p in prompts.prompts])

            calls = [
                ("add_task", {"title": "Finish MCP README", "priority": "high", "due_date": today.isoformat()}),
                ("add_task", {"title": "Buy groceries", "priority": "low"}),
                ("add_task", {"title": "Old overdue thing", "due_date": "2026-01-01"}),
                ("complete_task", {"task_id": 2}),
                ("list_tasks", {"status": "all"}),
                ("add_event", {"title": "Standup", "start": f"{today} 09:00", "end": f"{today} 09:30"}),
                ("add_event", {"title": "Dentist", "start": f"{today} 09:15", "end": f"{today} 10:00", "location": "Clinic"}),
                ("add_event", {"title": "Gym", "start": f"{tomorrow} 18:00", "end": f"{tomorrow} 19:00"}),
                ("list_events", {}),
                ("daily_briefing", {}),
                ("get_weather", {"city": "Hyderabad", "days": 2}),
                # Error handling checks
                ("add_task", {"title": "Bad", "priority": "urgent"}),
                ("complete_task", {"task_id": 999}),
                ("add_event", {"title": "Backwards", "start": f"{today} 10:00", "end": f"{today} 09:00"}),
                ("get_weather", {"city": "Qzxqzxqzx"}),
            ]
            for name, args in calls:
                r = await session.call_tool(name, args)
                flag = " [ERROR]" if r.is_error else ""
                print(f"\n--- {name}{flag} {args}\n{text(r)}")

            res = await session.read_resource("assistant://stats")
            print("\n--- resource assistant://stats\n" + res.contents[0].text)
            p = await session.get_prompt("plan_my_day", {"city": "Hyderabad"})
            print("\n--- prompt plan_my_day\n" + p.messages[0].content.text)

    db.unlink(missing_ok=True)


asyncio.run(main())
