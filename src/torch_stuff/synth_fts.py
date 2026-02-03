# build_step_features_v2_synth.py
import sqlite3
import math
import random
from pathlib import Path
from datetime import datetime, timezone

BASE_DIR = Path(__file__).resolve().parents[2]
DB_PATH = BASE_DIR / "data" / "db" / "events.db"

SYNTH_TABLE = "order_steps_canonical_synth"
OUT_TABLE = "step_features_v2"

RANDOM_SEED = 42

# Annahmen fürs "FTS Sampling"
SAMPLE_DT_MEAN = 2.0   # seconds between snapshots
SAMPLE_DT_JITTER = 0.6
MIN_SNAPSHOTS = 3
MAX_SNAPSHOTS = 40

# NEW: kleines Rauschen auf fts_span_sec (gegen hartes Leakage)
SPAN_NOISE_SIGMA = 1.0  # Sekunden, 0.0 = kein Noise


def parse_iso_z(s: str):
    if not s:
        return None
    s = s.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def clamp(x, lo, hi):
    return max(lo, min(hi, x))


def ensure_out_table_and_column(cur: sqlite3.Cursor):
    """
    OUT_TABLE existiert bei dir meist schon.
    Wir stellen sicher:
    - Tabelle existiert (Fallback)
    - Spalte fts_span_sec existiert (ALTER TABLE falls nötig)
    """
    cur.executescript(f"""
    CREATE TABLE IF NOT EXISTS {OUT_TABLE} (
      orderId TEXT NOT NULL,
      stepId  TEXT NOT NULL,
      fts_snapshot_count INTEGER,
      node_change_count INTEGER,
      unique_nodes_count INTEGER,
      driving_false_ratio REAL,
      waiting_ratio REAL,
      turn_count INTEGER,
      pass_count INTEGER,
      dock_count INTEGER,
      first_ts_payload TEXT,
      last_ts_payload TEXT,
      first_headerId INTEGER,
      last_headerId INTEGER,
      fts_span_sec REAL,
      PRIMARY KEY(orderId, stepId)
    );
    """)

    # Falls die Tabelle schon existiert, ist fts_span_sec evtl. noch nicht drin -> ALTER
    cols = {row[1] for row in cur.execute(f"PRAGMA table_info({OUT_TABLE})").fetchall()}
    if "fts_span_sec" not in cols:
        cur.execute(f"ALTER TABLE {OUT_TABLE} ADD COLUMN fts_span_sec REAL")


def upsert(cur: sqlite3.Cursor, order_id: str, step_id: str, feat: dict):
    cur.execute(f"""
        INSERT INTO {OUT_TABLE}(
          orderId, stepId,
          fts_snapshot_count,
          node_change_count, unique_nodes_count,
          driving_false_ratio, waiting_ratio,
          turn_count, pass_count, dock_count,
          first_ts_payload, last_ts_payload,
          first_headerId, last_headerId,
          fts_span_sec
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(orderId, stepId) DO UPDATE SET
          fts_snapshot_count = excluded.fts_snapshot_count,
          node_change_count = excluded.node_change_count,
          unique_nodes_count = excluded.unique_nodes_count,
          driving_false_ratio = excluded.driving_false_ratio,
          waiting_ratio = excluded.waiting_ratio,
          turn_count = excluded.turn_count,
          pass_count = excluded.pass_count,
          dock_count = excluded.dock_count,
          first_ts_payload = excluded.first_ts_payload,
          last_ts_payload = excluded.last_ts_payload,
          first_headerId = excluded.first_headerId,
          last_headerId = excluded.last_headerId,
          fts_span_sec = excluded.fts_span_sec
    """, (
        order_id, step_id,
        feat["fts_snapshot_count"],
        feat["node_change_count"], feat["unique_nodes_count"],
        feat["driving_false_ratio"], feat["waiting_ratio"],
        feat["turn_count"], feat["pass_count"], feat["dock_count"],
        feat["first_ts_payload"], feat["last_ts_payload"],
        feat["first_headerId"], feat["last_headerId"],
        feat["fts_span_sec"],
    ))


def main():
    if not DB_PATH.exists():
        raise FileNotFoundError(f"DB not found: {DB_PATH}")

    random.seed(RANDOM_SEED)

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    ensure_out_table_and_column(cur)

    # Hol alle synthetischen Steps
    cur.execute(f"""
        SELECT orderId, stepId, step_index, type, startedAt, stoppedAt, duration
        FROM {SYNTH_TABLE}
        WHERE orderId IS NOT NULL AND stepId IS NOT NULL
        ORDER BY orderId, step_index
    """)
    rows = cur.fetchall()
    if not rows:
        conn.close()
        print("No synth rows found.")
        return

    processed = 0
    upserts = 0

    for r in rows:
        order_id = r["orderId"]
        step_id = r["stepId"]
        step_type = r["type"]

        started = parse_iso_z(r["startedAt"])
        stopped = parse_iso_z(r["stoppedAt"])

        # wenn Zeit fehlt: skip
        if started is None or stopped is None or stopped <= started:
            continue

        span_sec = (stopped - started).total_seconds()
        span_sec = max(0.0, float(span_sec))

        # NEW: fts_span_sec (mit optionalem Rauschen)
        if SPAN_NOISE_SIGMA > 0.0:
            span_sec_noisy = max(0.0, span_sec + random.gauss(0.0, SPAN_NOISE_SIGMA))
        else:
            span_sec_noisy = span_sec

        # default: keine FTS Daten für non-navigation
        if step_type != "NAVIGATION":
            feat = {
                "fts_snapshot_count": 0,
                "node_change_count": 0,
                "unique_nodes_count": 0,
                "driving_false_ratio": 0.0,
                "waiting_ratio": 0.0,
                "turn_count": 0,
                "pass_count": 0,
                "dock_count": 0,
                "first_ts_payload": None,
                "last_ts_payload": None,
                "first_headerId": None,
                "last_headerId": None,
                "fts_span_sec": 0.0,  # NEW
            }
            upsert(cur, order_id, step_id, feat)
            upserts += 1
            processed += 1
            continue

        # --- NAVIGATION: synthetische FTS Features ---
        # Snapshots ~ span / dt
        dt = max(0.5, random.gauss(SAMPLE_DT_MEAN, SAMPLE_DT_JITTER))
        n_snap = int(round(span_sec / dt)) + 1
        n_snap = int(clamp(n_snap, MIN_SNAPSHOTS, MAX_SNAPSHOTS))

        # node changes: steigt leicht mit Länge, aber klein halten
        lam = 0.15 + 0.03 * math.log1p(span_sec)  # Poisson-ähnlich
        node_changes = 0
        for _ in range(10):
            if random.random() < min(0.8, lam):
                node_changes += 1
        node_changes = int(clamp(node_changes, 0, 5))

        unique_nodes = int(clamp(node_changes + 1 + (1 if random.random() < 0.3 else 0), 1, 8))

        # driving/waiting: plausible ratios
        driving_false_ratio = clamp(random.uniform(0.05, 0.45), 0.0, 1.0)
        waiting_ratio = clamp(random.uniform(0.0, 0.35), 0.0, 1.0)

        # action counts: TURN/PASS grob gekoppelt an node_changes
        turn_count = int(clamp(round(node_changes * random.uniform(0.5, 2.0)), 0, 10))
        pass_count = int(clamp(round(node_changes * random.uniform(0.2, 1.2)), 0, 10))

        # dock: oft 0 oder 2
        dock_count = 2 if random.random() < 0.6 else 0

        feat = {
            "fts_snapshot_count": n_snap,
            "node_change_count": node_changes,
            "unique_nodes_count": unique_nodes,
            "driving_false_ratio": float(driving_false_ratio),
            "waiting_ratio": float(waiting_ratio),
            "turn_count": int(turn_count),
            "pass_count": int(pass_count),
            "dock_count": int(dock_count),
            "first_ts_payload": started.isoformat(),
            "last_ts_payload": stopped.isoformat(),
            "first_headerId": None,
            "last_headerId": None,
            "fts_span_sec": float(span_sec_noisy),  # NEW
        }

        upsert(cur, order_id, step_id, feat)
        upserts += 1
        processed += 1

        if processed % 1000 == 0:
            conn.commit()
            print("processed", processed)

    conn.commit()
    conn.close()
    print(f"Done. processed={processed}, upserts={upserts} into {OUT_TABLE}")


if __name__ == "__main__":
    main()
