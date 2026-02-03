import sqlite3
from datetime import datetime
from typing import Optional
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]

DB_PATH = BASE_DIR / "data" / "db" / "events.db"


# ---------- Hilfsfunktionen ----------

def parse_ts(ts: Optional[str]) -> Optional[datetime]:
    if ts is None:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


def seconds_between(a: datetime, b: datetime) -> float:
    return (a - b).total_seconds()


# ---------- Schema-Erweiterung ----------

SCHEMA_UPDATES = [
    # production_steps
    "ALTER TABLE production_steps ADD COLUMN t0_step TEXT",
    "ALTER TABLE production_steps ADD COLUMN dt_from_t0 REAL",
    "ALTER TABLE production_steps ADD COLUMN dt_from_prev REAL",
    "ALTER TABLE production_steps ADD COLUMN duration REAL",
    "ALTER TABLE production_steps ADD COLUMN dt_end_to_start REAL",

    # orders
    "ALTER TABLE orders ADD COLUMN t0_step TEXT",
    "ALTER TABLE orders ADD COLUMN offset_order_to_step REAL",
]


def ensure_schema(conn: sqlite3.Connection):
    cur = conn.cursor()
    for stmt in SCHEMA_UPDATES:
        try:
            cur.execute(stmt)
        except sqlite3.OperationalError:
            # Spalte existiert bereits → ignorieren
            pass
    conn.commit()


# ---------- Hauptlogik ----------

def normalize_times(conn: sqlite3.Connection):
    cur = conn.cursor()

    # Alle Orders holen
    cur.execute("""
        SELECT DISTINCT ps.orderId, ps.event_id, o.startedAt
        FROM production_steps ps
        JOIN orders o ON o.orderId = ps.orderId
    """)
    order_events = cur.fetchall()

    for order_id, event_id, order_started_at in order_events:

        cur.execute("""
            SELECT id, step_index, startedAt, stoppedAt
            FROM production_steps
            WHERE orderId = ?
              AND event_id = ?
            ORDER BY step_index ASC
        """, (order_id, event_id))
        steps = cur.fetchall()

        step_start_times = [
            parse_ts(row[2]) for row in steps if row[2] is not None
        ]

        if not step_start_times:
            continue

        t0_step = min(step_start_times)

        order_started_dt = parse_ts(order_started_at)
        offset_order = None
        if order_started_dt is not None:
            offset_order = seconds_between(t0_step, order_started_dt)

        # Order nur einmal füllen (optional: nur wenn NULL)
        cur.execute("""
            UPDATE orders
            SET t0_step = COALESCE(t0_step, ?),
                offset_order_to_step = COALESCE(offset_order_to_step, ?)
            WHERE orderId = ?
        """, (
            t0_step.isoformat(),
            offset_order,
            order_id
        ))

        prev_step_start = None
        prev_step_stop = None

        for step_id, step_index, started_at, stopped_at in steps:
            step_started_dt = parse_ts(started_at)
            step_stopped_dt = parse_ts(stopped_at)

            if step_started_dt is None:
                continue

            dt_from_t0 = seconds_between(step_started_dt, t0_step)

            dt_from_prev = None
            dt_end_to_start = None

            if prev_step_start is not None:
                dt_from_prev = seconds_between(step_started_dt, prev_step_start)

            if prev_step_stop is not None:
                dt_end_to_start = seconds_between(step_started_dt, prev_step_stop)

            duration = None
            if step_stopped_dt is not None:
                duration = seconds_between(step_stopped_dt, step_started_dt)

            cur.execute("""
                UPDATE production_steps
                SET
                    t0_step = ?,
                    dt_from_t0 = ?,
                    dt_from_prev = ?,
                    dt_end_to_start = ?,
                    duration = ?
                WHERE id = ?
            """, (
                t0_step.isoformat(),
                dt_from_t0,
                dt_from_prev,
                dt_end_to_start,
                duration,
                step_id
            ))

            prev_step_start = step_started_dt
            prev_step_stop = step_stopped_dt


    conn.commit()



# ---------- Entry Point ----------

def main():
    conn = sqlite3.connect(DB_PATH)
    try:
        ensure_schema(conn)
        normalize_times(conn)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
