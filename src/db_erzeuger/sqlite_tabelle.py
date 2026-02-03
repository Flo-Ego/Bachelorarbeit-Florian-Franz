import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]
DB_DIR = BASE_DIR / "data" / "db"
DB_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = DB_DIR / "events.db"

def create_schema(db_path=DB_PATH):
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

   
    cur.executescript("""
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp_abruf TEXT,
            topic TEXT
        );

        CREATE TABLE IF NOT EXISTS orders (
            orderId TEXT PRIMARY KEY,
            orderType TEXT,
            colorType TEXT,
            timestamp TEXT,
            startedAt TEXT
        );

        CREATE TABLE IF NOT EXISTS production_steps (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            orderId TEXT NOT NULL,
            stepId TEXT,
            step_index INTEGER,
            type TEXT,
            command TEXT,
            moduleType TEXT,
            state TEXT,
            dependentActionId TEXT,
            serialNumber TEXT,
            startedAt TEXT,
            stoppedAt TEXT,
            source TEXT,
            target TEXT,
            event_id INTEGER,
            FOREIGN KEY(orderId) REFERENCES orders(orderId),
            FOREIGN KEY(event_id) REFERENCES events(id)
        );

        CREATE TABLE IF NOT EXISTS order_update (
            self_id INTEGER PRIMARY KEY AUTOINCREMENT,
            orderUpdateId TEXT,
            orderId TEXT,  -- Füge orderId hinzu
            timestamp TEXT,
            serialNumber TEXT,
            event_id INTEGER,         
            FOREIGN KEY(orderId) REFERENCES orders(orderId),
            FOREIGN KEY(event_id) REFERENCES events(id)
        );

        CREATE TABLE IF NOT EXISTS module_actions (
            actionId TEXT PRIMARY KEY,
            command TEXT,
            metadata JSON,
            orderUpdateId TEXT,
            FOREIGN KEY(orderUpdateId) REFERENCES order_update(self_id)
        );

        CREATE TABLE IF NOT EXISTS module_states (
            self_id INTEGER PRIMARY KEY AUTOINCREMENT,
            headerId INTEGER,
            loadType TEXT,
            timestamp TEXT,
            orderId TEXT,
            orderUpdateId INTEGER,
            serialNumber TEXT,
            error JSON,
            paused TEXT,
            metadata JSON, 
            event_id INTEGER,
            FOREIGN KEY(orderId) REFERENCES orders(orderId),
            FOREIGN KEY(event_id) REFERENCES events(id)
        );

        CREATE TABLE IF NOT EXISTS actionState (
            id TEXT PRIMARY KEY,
            command TEXT,
            state TEXT,
            headerID INTEGER,
            FOREIGN KEY(headerID) REFERENCES module_states(self_id)
        );

        CREATE TABLE IF NOT EXISTS topology_nodes (
            self_id INTEGER PRIMARY KEY AUTOINCREMENT,
            id TEXT,
            linkedEdges JSON,
            actionId TEXT,
            actionType TEXT,
            orderId TEXT,
            FOREIGN KEY(orderId) REFERENCES order_update(self_id)
        );

        CREATE TABLE IF NOT EXISTS topology_edges (
            self_id INTEGER PRIMARY KEY AUTOINCREMENT,
            id TEXT,
            linkedNodes JSON,
            length TEXT,
            orderId TEXT,
            FOREIGN KEY(orderId) REFERENCES order_update(self_id)
        );
    """)

    conn.commit()
    conn.close()


if __name__ == "__main__":
    create_schema()
