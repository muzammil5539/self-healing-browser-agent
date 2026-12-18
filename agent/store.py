"""SQLite storage for learned workflows and run history.

The schema is plain SQL, so moving it to Postgres means swapping the
connection, not the design.
"""
import json
import sqlite3
import time
from pathlib import Path

SCHEMA = """
create table if not exists workflows (
    task text primary key,
    version integer not null,
    steps text not null,
    updated_at real not null
);
create table if not exists runs (
    id integer primary key autoincrement,
    task text, site text, mode text, ok integer, items integer,
    llm_calls integer, input_tokens integer, output_tokens integer, cost_usd real,
    heals_rule integer, heals_llm integer, seconds real, error text,
    started_at real
);
"""


class Store:
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def get_workflow(self, task: str):
        row = self.db.execute("select * from workflows where task = ?", (task,)).fetchone()
        if row is None:
            return None
        return {"version": row["version"], "steps": json.loads(row["steps"])}

    def save_workflow(self, task: str, steps: list[dict]) -> int:
        current = self.get_workflow(task)
        version = (current["version"] + 1) if current else 1
        self.db.execute(
            "insert or replace into workflows (task, version, steps, updated_at) values (?, ?, ?, ?)",
            (task, version, json.dumps(steps), time.time()),
        )
        self.db.commit()
        return version

    def record_run(self, **row) -> None:
        cols = ", ".join(row)
        marks = ", ".join("?" for _ in row)
        self.db.execute(f"insert into runs ({cols}) values ({marks})", tuple(row.values()))
        self.db.commit()

    def runs(self, limit=20) -> list[dict]:
        rows = self.db.execute("select * from runs order by id desc limit ?", (limit,)).fetchall()
        return [dict(r) for r in reversed(rows)]
