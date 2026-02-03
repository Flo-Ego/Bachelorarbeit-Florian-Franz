import sqlite3
from pathlib import Path
from datetime import datetime, timedelta, timezone
import uuid
import math
import random


DB_PATH = (Path(__file__).resolve().parents[2] / "data" / "db" / "events.db")

SOURCE_ORDER_ID = ["e60bf16c-d15e-402c-bc3b-5a46f56e54b6", "07f98b75-ab44-4dd3-8de8-33a8e2985902", "d719c41c-fd12-4dec-95ad-2f4f68df4525",]
SOURCE_TABLE = "order_steps_canonical"
TARGET_TABLE = "order_steps_canonical_synth"


SOURCE_WEIGHTS = {
    "e60bf16c-d15e-402c-bc3b-5a46f56e54b6": 2.0,
    "07f98b75-ab44-4dd3-8de8-33a8e2985902": 1.0,  
    "d719c41c-fd12-4dec-95ad-2f4f68df4525": 1.0,
    
}
N_ORDERS = 159
REL_SIGMA = 0.15
MIN_SIGMA = 0.2
CLIP_LOW = 0.2
CLIP_HIGH_MULT = 3.0

BASE_START_ISO = None
RANDOM_START_OFFSET_RANGE = (0, 3600)  # Sekunden


def parse_iso_z(s: str) -> datetime | None:
    if s is None:
        return None
    s = s.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    return datetime.fromisoformat(s)

def to_iso_z(dt: datetime) -> str:
    dt = dt.astimezone(timezone.utc)
    return dt.isoformat(timespec="milliseconds").replace("+00:00", "Z")

def truncated_normal(mu: float, sigma: float, low: float, high: float) -> float:
    if high <= low:
        return max(low, mu)
    for _ in range(200):
        x = random.gauss(mu, sigma)
        if low <= x <= high:
            return x
    return min(max(mu, low), high)

def sample_gap() -> float:
    """Zufällige Pause (gap) zwischen Steps in Sekunden."""
    mu, sigma, low, high = 0.5, 0.4, 0.0, 5.0
    for _ in range(100):
        g = random.gauss(mu, sigma)
        if low <= g <= high:
            return float(g)
    return float(max(low, min(mu, high)))

def ensure_target_table(cur):
    cur.execute(f"""
    CREATE TABLE IF NOT EXISTS {TARGET_TABLE} (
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
    );
    """)

def fetch_source_steps(cur, order_id: str):
    cur.execute(f"""
        SELECT
            stepId, orderId, step_index, dependentActionId,
            type, command, moduleType, state, source, target,
            startedAt, stoppedAt, dt_from_prev, dt_end_to_start, duration
        FROM {SOURCE_TABLE}
        WHERE orderId = ?
        ORDER BY step_index ASC
    """, (order_id,))
    rows = cur.fetchall()
    if not rows:
        raise ValueError(f"Keine Steps gefunden für orderId={order_id} in {SOURCE_TABLE}")
    return rows


def choose_source_order() -> str:
    population = SOURCE_ORDER_ID
    weights = [SOURCE_WEIGHTS.get(oid, 1.0) for oid in population]
    return random.choices(population, weights=weights, k=1)[0]

def main():
    if not DB_PATH.exists():
        raise FileNotFoundError(f"DB nicht gefunden: {DB_PATH.resolve()}")

    random.seed(42)

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    ensure_target_table(cur)

    # --- Basis-Startzeit festlegen (einmalig) ---
    # Wenn BASE_START_ISO gesetzt ist: nutzen.
    # Sonst: nimm startedAt der ersten verfügbaren Source-Order (erste ID aus SOURCE_ORDER_IDS).
    if BASE_START_ISO:
        base_start = parse_iso_z(BASE_START_ISO)
        if base_start is None:
            raise ValueError("BASE_START_ISO konnte nicht geparst werden.")
    else:
        # sichere Basis: nimm die erste source-order als Referenz
        ref_oid = SOURCE_ORDER_ID[0]
        ref_steps = fetch_source_steps(cur, ref_oid)
        base_start = parse_iso_z(ref_steps[0]["startedAt"]) if ref_steps else None
        if base_start is None:
            base_start = datetime.now(timezone.utc)

    inserted_total = 0

    for _ in range(N_ORDERS):
        # --- pro neuer synthetischer Order: Vorlage wählen ---
        src_order_id = choose_source_order()
        src = fetch_source_steps(cur, src_order_id)

        new_order_id = str(uuid.uuid4())

        # Startzeit-Offset für die neue Order
        offset_s = random.uniform(*RANDOM_START_OFFSET_RANGE)
        t0 = base_start + timedelta(seconds=offset_s)

        prev_start = None
        prev_stop = None

        for row in src:
            orig_dur = row["duration"]
            if orig_dur is None or (isinstance(orig_dur, float) and not math.isfinite(orig_dur)) or orig_dur <= 0:
                orig_dur = 1.0

            sigma = max(MIN_SIGMA, REL_SIGMA * orig_dur)
            low = max(CLIP_LOW, 0.2 * orig_dur)
            high = max(low, CLIP_HIGH_MULT * orig_dur)

            new_dur = truncated_normal(orig_dur, sigma, low, high)

            # --- Zeitplanung ---
            if prev_stop is None:
                started_at = t0
                dt_from_prev = None
                dt_end_to_start = None
            else:
                gap = sample_gap()
                started_at = prev_stop + timedelta(seconds=gap)

                # konsistent wie bei echten Daten:
                dt_from_prev = (started_at - prev_start).total_seconds()       # Start - vorheriger Start
                dt_end_to_start = (started_at - prev_stop).total_seconds()     # Start - vorheriger Stop (= gap)

            stopped_at = started_at + timedelta(seconds=new_dur)

            # prevs updaten
            prev_start = started_at
            prev_stop = stopped_at

            # --- INSERT ---
            cur.execute(f"""
                INSERT INTO {TARGET_TABLE} (
                    stepId, orderId, step_index, dependentActionId,
                    type, command, moduleType, state, source, target,
                    startedAt, stoppedAt, dt_from_prev, dt_end_to_start, duration
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                str(uuid.uuid4()),
                new_order_id,
                row["step_index"],
                row["dependentActionId"],
                row["type"],
                row["command"],
                row["moduleType"],
                row["state"],
                row["source"],
                row["target"],
                to_iso_z(started_at),
                to_iso_z(stopped_at),
                None if dt_from_prev is None else float(dt_from_prev),
                None if dt_end_to_start is None else float(dt_end_to_start),
                float(new_dur),
            ))

            inserted_total += 1

    conn.commit()
    conn.close()

    print(f"Fertig. Eingefügt: {inserted_total} Steps in {TARGET_TABLE} ({N_ORDERS} Orders).")


if __name__ == "__main__":
    main()
