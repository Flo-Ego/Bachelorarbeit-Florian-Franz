import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]
DB_PATH = BASE_DIR / "data" / "db" / "events.db"

def main():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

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

    conn.commit()
    conn.close()
    print("FTS tables created/ensured.")

if __name__ == "__main__":
    main()
