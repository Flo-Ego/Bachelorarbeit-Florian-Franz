# build_step_features_v2.py
# ---------------------------------------------
# Baut Step-Features aus FTS-State Snapshots, OHNE Step-Zeitfenster.
# Idee:
#   - Für jeden canonical step (order_steps_canonical.stepId)
#   - finde alle fts_state_events (Snapshots) derselben order,
#     bei denen die *Hauptaktion* payload.actionState.id == stepId
#     (Fallback: stepId kommt in payload.actionStates[] vor)
#   - Aggregiere daraus robuste Features:
#       waiting_ratio, driving_false_ratio, node_change_count, unique_nodes_count
#       turn_count, pass_count, dock_count (aus payload.actionStates[], dedupliziert)
#
# Voraussetzung:
#   events.db enthält Tabellen:
#     - order_steps_canonical (orderId, stepId, step_index, type, ...)
#     - fts_state_events (..., orderId, ts_payload, headerId, lastNodeId, driving, waitingForLoadHandling, raw_json)
#     - raw_json ist JSON string mit payload_fixed_v3
#
# Output:
#   - step_features_v2 (orderId, stepId, ...)

import json
import sqlite3
from pathlib import Path
from datetime import datetime, timezone
from typing import Optional, Dict, List, Tuple, Any


# ---------------------------
# Konfiguration
# ---------------------------
BASE_DIR = Path(__file__).resolve().parents[2]
DB_PATH = BASE_DIR / "data" / "db" / "events.db"

STEPS_TABLE = "order_steps_canonical"  # Trainingsquelle
OUT_TABLE = "step_features_v2"

# Optional: Nur NAVIGATION Steps? (empfohlen, wenn du erstmal testen willst)
ONLY_TYPES = None  # z.B. {"NAVIGATION"}

# Optional: Nur eine Order zum Debuggen
ONLY_ORDER_ID = None  # z.B. "07f98b75-ab44-4dd3-8de8-33a8e2985902"

# Wenn du dedup strenger willst (z.B. gleiche actionStates werden in vielen Snapshots wiederholt),
# dann zählt jedes (id, command, state, timestamp) nur einmal.
DEDUP_ACTION_EVENTS = True


# ---------------------------
# Utils
# ---------------------------
def parse_iso_any(s: Optional[str]) -> Optional[datetime]:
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


def to_int_bool(v: Any) -> Optional[int]:
    if v is None:
        return None
    return 1 if bool(v) else 0


def safe_json_loads(s: Optional[str]) -> Optional[dict]:
    if not s:
        return None
    try:
        obj = json.loads(s)
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


# ---------------------------
# Schema
# ---------------------------
def ensure_out_table(cur: sqlite3.Cursor):
    cur.executescript(f"""
    CREATE TABLE IF NOT EXISTS {OUT_TABLE} (
      orderId TEXT NOT NULL,
      stepId  TEXT NOT NULL,

      -- wie viele FTS Snapshots wir dem Step zugeordnet haben
      fts_snapshot_count INTEGER,

      -- Zustands-Aggregate aus den Snapshots
      node_change_count INTEGER,
      unique_nodes_count INTEGER,
      driving_false_ratio REAL,
      waiting_ratio REAL,

      -- Action-Aggregate (aus payload.actionStates in den zugeordneten Snapshots)
      turn_count INTEGER,
      pass_count INTEGER,
      dock_count INTEGER,

      -- Debug/Transparenz:
      first_ts_payload TEXT,
      last_ts_payload TEXT,
      first_headerId INTEGER,
      last_headerId INTEGER,

      PRIMARY KEY(orderId, stepId)
    );
    """)


# ---------------------------
# Daten laden
# ---------------------------
def fetch_steps(cur: sqlite3.Cursor) -> List[Dict[str, str]]:
    where = []
    params: List[Any] = []

    if ONLY_ORDER_ID:
        where.append("orderId = ?")
        params.append(ONLY_ORDER_ID)

    if ONLY_TYPES:
        placeholders = ",".join(["?"] * len(ONLY_TYPES))
        where.append(f"type IN ({placeholders})")
        params.extend(list(ONLY_TYPES))

    where.append("orderId IS NOT NULL")
    where.append("stepId IS NOT NULL")

    where_sql = "WHERE " + " AND ".join(where)

    cur.execute(f"""
        SELECT orderId, stepId, type
        FROM {STEPS_TABLE}
        {where_sql}
        GROUP BY orderId, stepId
        ORDER BY orderId
    """, params)

    return [{"orderId": r["orderId"], "stepId": r["stepId"], "type": r["type"]} for r in cur.fetchall()]


def fetch_fts_events_for_order(cur: sqlite3.Cursor, order_id: str) -> List[Dict]:
    # Wir holen alles, was wir brauchen; raw_json enthält actionState/actionStates.
    cur.execute("""
        SELECT id, orderId, serialNumber, headerId, ts_payload, lastNodeId, driving, waitingForLoadHandling, raw_json
        FROM fts_state_events
        WHERE orderId = ?
          AND raw_json IS NOT NULL
    """, (order_id,))
    out = []
    for r in cur.fetchall():
        out.append({
            "row_id": r["id"],
            "headerId": r["headerId"],
            "ts_payload": r["ts_payload"],
            "ts": parse_iso_any(r["ts_payload"]),
            "lastNodeId": r["lastNodeId"],
            "driving": r["driving"],
            "waiting": r["waitingForLoadHandling"],
            "raw_json": r["raw_json"],
        })
    # Sortierung: zuerst Zeit, dann headerId
    out.sort(key=lambda x: ((x["ts"] or datetime.min.replace(tzinfo=timezone.utc)), x["headerId"] or -1))
    return out


def snapshot_matches_step(payload: dict, step_id: str) -> bool:
    a = payload.get("actionState")
    return isinstance(a, dict) and a.get("id") == step_id



def compute_features_for_step(fts_events: List[Dict], step_id: str) -> Dict[str, Any]:
    matched: List[Dict] = []

    # Filter: nur Snapshots, in denen dieser step_id als actionState.id (oder fallback in actionStates) vorkommt
    for ev in fts_events:
        payload = safe_json_loads(ev["raw_json"])
        if not payload:
            continue
        if snapshot_matches_step(payload, step_id):
            ev2 = dict(ev)
            ev2["payload"] = payload
            matched.append(ev2)

    if not matched:
        return {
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
        }

    # --- node stats ---
    unique_nodes = set()
    node_change = 0
    prev_node = None
    for ev in matched:
        node = ev.get("lastNodeId")
        if node is not None:
            unique_nodes.add(node)
        if prev_node is None:
            prev_node = node
        else:
            if node is not None and prev_node is not None and node != prev_node:
                node_change += 1
            prev_node = node

    # --- ratios ---
    denom = 0
    driving_false = 0
    waiting_true = 0
    for ev in matched:
        d = ev.get("driving")
        w = ev.get("waiting")
        if d is None and w is None:
            continue
        denom += 1
        if d in (0, False):
            driving_false += 1
        if w in (1, True):
            waiting_true += 1

    driving_false_ratio = (driving_false / denom) if denom > 0 else 0.0
    waiting_ratio = (waiting_true / denom) if denom > 0 else 0.0

 # --- debug time range (MUSS vor action counts kommen) ---
    times = [ev["ts"] for ev in matched if ev.get("ts") is not None]
    first_ts = min(times) if times else None
    last_ts = max(times) if times else None

    headers = [ev["headerId"] for ev in matched if ev.get("headerId") is not None]
    first_h = min(headers) if headers else None
    last_h = max(headers) if headers else None

    # --- action counts ---
    # TURN/PASS/DOCK aus payload.actionStates über alle matched Snapshots,
    # aber NUR wenn action.timestamp im [first_ts, last_ts] liegt.
    action_event_keys = set()
    turn = pass_ = dock = 0

    for ev in matched:
        payload = ev.get("payload") or {}
        lst = payload.get("actionStates")
        if not isinstance(lst, list):
            continue

        for a in lst:
            if not isinstance(a, dict):
                continue

            ts_a = parse_iso_any(a.get("timestamp"))
            if ts_a is None:
                continue

            # Check 3: Zeitfensterfilter
            if first_ts and last_ts:
                if not (first_ts <= ts_a <= last_ts):
                    continue

            aid = a.get("id")
            cmd = a.get("command")
            st = a.get("state")
            ts_raw = a.get("timestamp")

            if DEDUP_ACTION_EVENTS:
                key = (str(aid), str(cmd), str(st), str(ts_raw))
                if key in action_event_keys:
                    continue
                action_event_keys.add(key)

            if cmd == "TURN":
                turn += 1
            elif cmd == "PASS":
                pass_ += 1
            elif cmd == "DOCK":
                dock += 1
    if first_ts and last_ts:
        fts_span_sec = (last_ts - first_ts).total_seconds()
    else:
        fts_span_sec = 0.0

    return {
        "fts_snapshot_count": len(matched),
        "node_change_count": int(node_change),
        "unique_nodes_count": int(len(unique_nodes)),
        "driving_false_ratio": float(driving_false_ratio),
        "waiting_ratio": float(waiting_ratio),
        "turn_count": int(turn),
        "pass_count": int(pass_),
        "dock_count": int(dock),
        "fts_span_sec": float(fts_span_sec),
        "first_ts_payload": first_ts.isoformat() if first_ts else None,
        "last_ts_payload": last_ts.isoformat() if last_ts else None,
        "first_headerId": int(first_h) if first_h is not None else None,
        "last_headerId": int(last_h) if last_h is not None else None,
    }


def upsert(cur: sqlite3.Cursor, order_id: str, step_id: str, feat: Dict[str, Any]):
    cur.execute(f"""
        INSERT INTO {OUT_TABLE}(
          orderId, stepId,
          fts_snapshot_count,
          node_change_count, unique_nodes_count,
          driving_false_ratio, waiting_ratio,
          turn_count, pass_count, dock_count,
          first_ts_payload, last_ts_payload, first_headerId, last_headerId
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
          last_headerId = excluded.last_headerId
    """, (
        order_id, step_id,
        feat["fts_snapshot_count"],
        feat["node_change_count"], feat["unique_nodes_count"],
        feat["driving_false_ratio"], feat["waiting_ratio"],
        feat["turn_count"], feat["pass_count"], feat["dock_count"],
        feat["first_ts_payload"], feat["last_ts_payload"],
        feat["first_headerId"], feat["last_headerId"],
    ))


def main():
    if not DB_PATH.exists():
        raise FileNotFoundError(f"DB nicht gefunden: {DB_PATH}")

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    ensure_out_table(cur)
# benötigte Tabellen existieren?
    cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
    tables = {r["name"] for r in cur.fetchall()}
    needed = {STEPS_TABLE, "fts_state_events"}
    missing = needed - tables
    if missing:
        conn.close()
        raise RuntimeError(f"Fehlende Tabellen in DB: {sorted(missing)}")

    steps = fetch_steps(cur)
    print(f"Loaded canonical steps: {len(steps)}")

    # FTS Events pro Order cachen (sonst wird es langsam)
    fts_cache: Dict[str, List[Dict]] = {}

    processed = 0
    nonzero = 0

    for s in steps:
        order_id = s["orderId"]
        step_id = s["stepId"]

        if order_id not in fts_cache:
            fts_cache[order_id] = fetch_fts_events_for_order(cur, order_id)

        fts_events = fts_cache[order_id]
        feat = compute_features_for_step(fts_events, step_id)
        upsert(cur, order_id, step_id, feat)

        processed += 1
        if feat["fts_snapshot_count"] > 0:
            nonzero += 1

        if processed % 200 == 0:
            conn.commit()
            print(f"processed {processed}...")

    conn.commit()
    conn.close()

    print(f"Done. processed={processed}, steps_with_matched_snapshots={nonzero}")
    print(f"Output table: {OUT_TABLE}")


if __name__ == "__main__":
    main()
