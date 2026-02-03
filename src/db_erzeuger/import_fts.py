from pathlib import Path
import json
import sqlite3

BASE_DIR = Path(__file__).resolve().parents[2]
DB_PATH = BASE_DIR / "data" / "db" / "events.db"
ORDERS_DIR = BASE_DIR / "data" / "json" / "orders"  # anpassen falls nötig

def to_int_bool(v):
    if v is None:
        return None
    return 1 if bool(v) else 0

def main():
    files = sorted(ORDERS_DIR.glob("order_*.json"))
    if not files:
        raise FileNotFoundError(f"Keine order_*.json in {ORDERS_DIR}")

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    # ensure tables exist (falls du create_fts_tables.py nicht laufen lässt)
    cur.executescript("""
    CREATE TABLE IF NOT EXISTS fts_state_events (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      event_id INTEGER,
      orderId TEXT,
      serialNumber TEXT NOT NULL,
      headerId INTEGER NOT NULL,
      ts_payload TEXT,
      ts_abruf TEXT,
      lastNodeId TEXT,
      driving INTEGER,
      waitingForLoadHandling INTEGER,
      orderUpdateId INTEGER,
      lastNodeSequenceId INTEGER,
      paused INTEGER,
      battery_percentage REAL,
      battery_currentVoltage REAL,
      raw_json TEXT,
      UNIQUE(serialNumber, headerId)
    );

    CREATE TABLE IF NOT EXISTS fts_action_state_events (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      fts_state_id INTEGER NOT NULL,
      orderId TEXT,
      action_id TEXT,
      command TEXT,
      state TEXT,
      ts_action TEXT,
      UNIQUE(fts_state_id, action_id),
      FOREIGN KEY(fts_state_id) REFERENCES fts_state_events(id)
    );
    """)

    inserted_states = 0
    skipped_states = 0
    inserted_actions = 0

    for f in files:
        with f.open(encoding="utf-8") as fh:
            events = json.load(fh)

        for e in events:
            topic = e.get("topic")
            if not (isinstance(topic, str) and topic.startswith("fts/") and topic.endswith("/state")):
                continue

            ts_abruf = e.get("timestamp_abruf")
            payload = e.get("payload_fixed_v3") or {}
            if not isinstance(payload, dict):
                continue

            serial = payload.get("serialNumber")
            header = payload.get("headerId")
            if serial is None or header is None:
                continue

            orderId = payload.get("orderId")
            ts_payload = payload.get("timestamp")

            battery = payload.get("batteryState") or {}
            battery_pct = battery.get("percentage")
            battery_v = battery.get("currentVoltage")

            cur.execute("""
                INSERT OR IGNORE INTO fts_state_events(
                  orderId, serialNumber, headerId, ts_payload, ts_abruf,
                  lastNodeId, driving, waitingForLoadHandling,
                  orderUpdateId, lastNodeSequenceId, paused,
                  battery_percentage, battery_currentVoltage, raw_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                orderId, serial, int(header), ts_payload, ts_abruf,
                payload.get("lastNodeId"),
                to_int_bool(payload.get("driving")),
                to_int_bool(payload.get("waitingForLoadHandling")),
                payload.get("orderUpdateId"),
                payload.get("lastNodeSequenceId"),
                to_int_bool(payload.get("paused")),
                battery_pct, battery_v,
                json.dumps(payload, ensure_ascii=False),
            ))

            if cur.rowcount == 0:
                skipped_states += 1
                continue

            inserted_states += 1
            fts_state_id = cur.lastrowid

            action_states = payload.get("actionStates")
            if isinstance(action_states, list):
                for a in action_states:
                    if not isinstance(a, dict):
                        continue
                    aid = a.get("id")
                    if not aid:
                        continue
                    cur.execute("""
                        INSERT OR IGNORE INTO fts_action_state_events(
                          fts_state_id, orderId, action_id, command, state, ts_action
                        ) VALUES (?, ?, ?, ?, ?, ?)
                    """, (
                        fts_state_id, orderId, aid,
                        a.get("command"), a.get("state"), a.get("timestamp"),
                    ))
                    inserted_actions += cur.rowcount

    conn.commit()
    conn.close()

    print(f"fts_state_events inserted={inserted_states}, skipped(dup)={skipped_states}")
    print(f"fts_action_state_events inserted={inserted_actions}")

if __name__ == "__main__":
    main()
