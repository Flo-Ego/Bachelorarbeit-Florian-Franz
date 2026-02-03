import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]


DB_PATH = BASE_DIR / "data" / "db" / "events.db"

TABLE = "order_steps_canonical"

# States, die als "nicht fertig" gelten sollen
BAD_STATES = ("ENQUEUED", "IN_PROGRESS", "CANCELLED")

# Backup anlegen? (empfohlen)
MAKE_BACKUP_TABLE = True
BACKUP_TABLE = f"{TABLE}_backup_deleted"


def main():
    if not DB_PATH.exists():
        raise FileNotFoundError(f"DB nicht gefunden: {DB_PATH.resolve()}")

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    # 1) Wie viele Zeilen sind aktuell drin?
    cur.execute(f"SELECT COUNT(*) AS n FROM {TABLE}")
    before_rows = cur.fetchone()["n"]

    # 2) Betroffene orders bestimmen
    cur.execute(f"""
        SELECT orderId
        FROM {TABLE}
        GROUP BY orderId
        HAVING SUM(CASE WHEN state IN (?, ?, ?) THEN 1 ELSE 0 END) > 0
    """, BAD_STATES)
    bad_order_ids = [r["orderId"] for r in cur.fetchall()]

    print(f"Gefundene Orders mit {BAD_STATES}: {len(bad_order_ids)}")

    if not bad_order_ids:
        print("Nichts zu löschen.")
        conn.close()
        return

    # 3) Optional: Backup-Tabelle erstellen und zu löschende Zeilen dort speichern
    if MAKE_BACKUP_TABLE:
        cur.execute(f"""
            CREATE TABLE IF NOT EXISTS {BACKUP_TABLE} AS
            SELECT * FROM {TABLE} WHERE 1=0
        """)
        # Backup nur für diese Löschaktion (nicht duplizieren)
        placeholders = ",".join(["?"] * len(bad_order_ids))
        cur.execute(f"""
            INSERT INTO {BACKUP_TABLE}
            SELECT * FROM {TABLE}
            WHERE orderId IN ({placeholders})
        """, bad_order_ids)
        print(f"Backup geschrieben nach: {BACKUP_TABLE}")

    # 4) Löschen
    placeholders = ",".join(["?"] * len(bad_order_ids))
    cur.execute(f"""
        DELETE FROM {TABLE}
        WHERE orderId IN ({placeholders})
    """, bad_order_ids)

    deleted_rows = cur.rowcount

    # 5) Ergebnis prüfen
    cur.execute(f"SELECT COUNT(*) AS n FROM {TABLE}")
    after_rows = cur.fetchone()["n"]

    conn.commit()
    conn.close()

    print(f"Vorher: {before_rows} Zeilen")
    print(f"Gelöscht: {deleted_rows} Zeilen")
    print(f"Nachher: {after_rows} Zeilen")
    print("Fertig.")


if __name__ == "__main__":
    main()
