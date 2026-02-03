import sqlite3
from pathlib import Path
BASE_DIR = Path(__file__).resolve().parents[2]


DB_PATH = BASE_DIR / "data" / "db" / "events.db"


def ensure_column(cur, table, column, coltype):
    cols = {row["name"] for row in cur.execute(
        f"PRAGMA table_info({table})"
    )}
    if column not in cols:
        cur.execute(
            f"ALTER TABLE {table} ADD COLUMN {column} {coltype}"
        )



def build_order_steps_canonical():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    # ------------------------------------------------------------
    # 1) Zieltabelle anlegen (idempotent)
    # ------------------------------------------------------------
    cur.execute("""
        CREATE TABLE IF NOT EXISTS order_steps_canonical (
            stepId TEXT PRIMARY KEY,
            orderId TEXT NOT NULL,
            step_index INTEGER NOT NULL,
            dependentActionId TEXT,

            type TEXT,
            command TEXT,
            moduleType TEXT,
            state TEXT,
                
            source TEXT,   
            target TEXT,

            startedAt TEXT,
            stoppedAt TEXT,

            dt_from_prev REAL,
            dt_end_to_start REAL,
            duration REAL
        )
    """)

    ensure_column(cur, "order_steps_canonical", "state", "TEXT")
    ensure_column(cur, "order_steps_canonical", "dependentActionId", "TEXT")
    ensure_column(cur, "order_steps_canonical", "dt_end_to_start", "REAL")
    ensure_column(cur, "order_steps_canonical", "source", "TEXT")  
    ensure_column(cur, "order_steps_canonical", "target", "TEXT")  
    # ------------------------------------------------------------
    # 2) Alle Orders bestimmen
    # ------------------------------------------------------------
    cur.execute("""
        SELECT DISTINCT orderId
        FROM production_steps
        WHERE orderId IS NOT NULL
    """)
    orders = [row["orderId"] for row in cur.fetchall()]

    for order_id in orders:
        # --------------------------------------------------------
        # 3) Event mit den meisten Steps auswählen
        # --------------------------------------------------------
        cur.execute("""
            SELECT event_id
            FROM production_steps
            WHERE orderId = ?
            GROUP BY event_id
            ORDER BY COUNT(*) DESC
            LIMIT 1
        """, (order_id,))
        row = cur.fetchone()
        if row is None:
            continue

        event_id = row["event_id"]

        # --------------------------------------------------------
        # 4) Steps dieses Events laden
        # --------------------------------------------------------
        cur.execute("""
            SELECT
                stepId,
                orderId,
                step_index,
                dependentActionId,
                type,
                command,
                moduleType,
                source,   
                target,
                state,
                startedAt,
                stoppedAt,
                dt_from_prev,
                dt_end_to_start,
                duration
            FROM production_steps
            WHERE orderId = ?
              AND event_id = ?
            ORDER BY step_index ASC
        """, (order_id, event_id))

        steps = cur.fetchall()
        if not steps:
            continue

        # --------------------------------------------------------
        # 5) In Canonical-Tabelle schreiben
        # --------------------------------------------------------
        for step in steps:
            cur.execute("""
                INSERT OR REPLACE INTO order_steps_canonical (
                    stepId,
                    orderId,
                    step_index,
                    dependentActionId,
                    type,
                    command,
                    moduleType,
                    source,  
                    target,
                    state,
                    startedAt,
                    stoppedAt,
                    dt_from_prev,
                    dt_end_to_start,
                    duration
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                step["stepId"],
                step["orderId"],
                step["step_index"],
                step["dependentActionId"],
                step["type"],
                step["command"],
                step["moduleType"],
                step["source"],   
                step["target"],
                step["state"],
                step["startedAt"],
                step["stoppedAt"],
                step["dt_from_prev"],
                step["dt_end_to_start"],
                step["duration"]
            ))

    conn.commit()
    conn.close()
    print("order_steps_canonical wurde erfolgreich neu aufgebaut.")


if __name__ == "__main__":
    build_order_steps_canonical()
