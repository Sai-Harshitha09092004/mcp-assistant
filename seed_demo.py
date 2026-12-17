"""Fill assistant.db with sample tasks and events for a demo (dates relative to today)."""
from datetime import date, timedelta

import server as s

t = date.today()
d = lambda n: (t + timedelta(days=n)).isoformat()

for title, prio, due in [
    ("Prepare answers for MCP project interview questions", "high", d(0)),
    ("Update resume with MCP server project", "high", d(1)),
    ("Apply to 5 AI/ML internships", "medium", d(2)),
    ("Submit college assignment", "high", d(-2)),   # overdue on purpose
    ("Buy groceries", "low", None),
]:
    print(s.add_task(title, prio, due))

for title, start, end, loc in [
    ("Team standup", f"{d(0)} 10:00", f"{d(0)} 10:30", "Google Meet"),
    ("Mock interview", f"{d(0)} 15:00", f"{d(0)} 16:00", "Online"),
    ("Evening walk", f"{d(0)} 15:30", f"{d(0)} 16:15", "Necklace Road"),  # clashes on purpose
    ("Gym", f"{d(1)} 18:00", f"{d(1)} 19:00", None),
]:
    print(s.add_event(title, start, end, loc))
