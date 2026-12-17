# Personal Assistant MCP Server

![Claude using this MCP server to read my tasks, calendar and the weather, then plan my day](demo.gif)

*Claude Desktop calling this server's `daily_briefing` and `get_weather` tools: it finds a calendar clash and an overdue task, then builds a schedule (sped up 1.5×).*

An [MCP](https://modelcontextprotocol.io) server that connects Claude to a **database**, a **calendar**, and an **external API**, so you can say things like:

> "Add a high-priority task to finish my resume by Friday, book a gym session tomorrow 6–7pm, and tell me if it'll rain."

```
Claude (Desktop / Code) ──► MCP server (this repo) ──► SQLite tasks DB
                                                   ├─► SQLite calendar
                                                   └─► Open-Meteo weather API
```

No API key and no paid API usage: Claude Desktop or Claude Code runs the model, and this server only supplies the tools.

## Features

| MCP primitive | Name | What it does |
|---|---|---|
| Tool | `add_task`, `list_tasks`, `complete_task`, `delete_task` | To-do list with priorities, due dates and overdue flags |
| Tool | `add_event`, `list_events`, `delete_event` | Local calendar with overlap detection |
| Tool | `get_weather` | Live weather and forecast for any city (Open-Meteo, free, no key) |
| Tool | `daily_briefing` | Today's events, plus tasks that are due or overdue |
| Resource | `assistant://stats` | Counts of open and completed tasks and upcoming events |
| Prompt | `plan_my_day` | Template that has Claude plan the day from tasks, calendar and weather |

Design notes:
- Input is validated (dates, priorities, ids), and expected failures raise `ToolError`, so Claude gets a readable message it can recover from instead of a crash.
- SQL is parameterized throughout (no injection).
- Data is stored in `assistant.db` next to `server.py`. Set the `ASSISTANT_DB` environment variable to store it somewhere else.

## Setup (Windows)

Requires Python 3.10+. Keep the folder at a **short path** such as `D:\mcp-assistant`, because Windows can fail to install packages under very long paths.

```powershell
cd D:\mcp-assistant
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe test_client.py   # smoke test: calls every tool
.\.venv\Scripts\python.exe seed_demo.py     # optional: sample tasks and events for a demo
```

## Connect to Claude Desktop

1. In Claude Desktop, open **Settings → Developer → Edit Config**. This opens `claude_desktop_config.json`.
2. Add the following, adjusting the paths (in JSON, use double backslashes):

```json
{
  "mcpServers": {
    "personal-assistant": {
      "command": "D:\\mcp-assistant\\.venv\\Scripts\\python.exe",
      "args": ["D:\\mcp-assistant\\server.py"]
    }
  }
}
```

3. Fully quit Claude Desktop (from the system tray too) and reopen it. The tools then show up under the tools/connectors icon in the chat box.

## Connect to Claude Code

```powershell
claude mcp add personal-assistant -- D:\mcp-assistant\.venv\Scripts\python.exe D:\mcp-assistant\server.py
```

## Try it

- "What's on my plate today?"
- "Add 'apply to 5 jobs' as high priority, due 2026-12-20."
- "Schedule a mock interview tomorrow 3–4pm. Does it clash with anything?"
- "What's the weather in Hyderabad this week? Should I move my outdoor run?"
- Use the `plan_my_day` prompt from the prompt picker.

## Debugging

The MCP Inspector lets you click through tools without Claude (needs Node.js):

```powershell
npx @modelcontextprotocol/inspector D:\mcp-assistant\.venv\Scripts\python.exe D:\mcp-assistant\server.py
```

Claude Desktop writes server logs to `%APPDATA%\Claude\logs\mcp-server-personal-assistant.log`.

## Tech

Python 3.10+, [MCP Python SDK v2](https://github.com/modelcontextprotocol/python-sdk) (`MCPServer`), SQLite, httpx, Open-Meteo.

## License

[MIT](LICENSE) © 2026 Sai Harshitha
