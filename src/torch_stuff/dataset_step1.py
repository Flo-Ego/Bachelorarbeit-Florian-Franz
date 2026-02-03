import sqlite3
from typing import List
from torch.utils.data import Dataset


class OrderStepsDataset(Dataset):
    def __init__(self, db_path: str):
        self.db_path = db_path
        self.order_ids = self._load_order_ids()

    def _connect(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _load_order_ids(self) -> List[str]:
        conn = self._connect()
        try:
            cur = conn.cursor()
            cur.execute("""
                SELECT DISTINCT orderId
                FROM order_steps_canonical
                WHERE orderId IS NOT NULL

                UNION

                SELECT DISTINCT orderId
                FROM order_steps_canonical_backup_deleted
                WHERE orderId IS NOT NULL

                UNION

                SELECT DISTINCT orderId
                FROM order_steps_canonical_synth
                WHERE orderId IS NOT NULL

                ORDER BY orderId
            """)
            return [row["orderId"] for row in cur.fetchall()]
        finally:
            conn.close()

    def __len__(self) -> int:
        return len(self.order_ids)

    def __getitem__(self, idx: int):
        order_id = self.order_ids[idx]

        conn = self._connect()
        try:
            cur = conn.cursor()

            # NOTE: step_features_v2 ist optional – per COALESCE wird 0 gesetzt, wenn es keine Daten gibt.
            cur.execute("""
                WITH steps AS (
                    SELECT *, 'canonical' AS src FROM order_steps_canonical
                    UNION ALL
                    SELECT *, 'backup_deleted' AS src FROM order_steps_canonical_backup_deleted
                    UNION ALL
                    SELECT *, 'synth' AS src FROM order_steps_canonical_synth
                )
                SELECT
                    steps.*,

                    -- NEW: FTS Features
                    COALESCE(f.fts_snapshot_count, 0)     AS fts_snapshot_count,
                    COALESCE(f.node_change_count, 0)      AS fts_node_change_count,
                    COALESCE(f.unique_nodes_count, 0)     AS fts_unique_nodes_count,
                    COALESCE(f.fts_span_sec, 0.0)         AS fts_span_sec,
                    COALESCE(f.driving_false_ratio, 0.0)  AS fts_driving_false_ratio,
                    COALESCE(f.waiting_ratio, 0.0)        AS fts_waiting_ratio,
                    COALESCE(f.turn_count, 0)             AS fts_turn_count,
                    COALESCE(f.pass_count, 0)             AS fts_pass_count,
                    COALESCE(f.dock_count, 0)             AS fts_dock_count

                FROM steps
                LEFT JOIN step_features_v2 f
                  ON f.orderId = steps.orderId AND f.stepId = steps.stepId
                WHERE steps.orderId = ?
                ORDER BY steps.step_index ASC
            """, (order_id,))

            steps = [dict(row) for row in cur.fetchall()]
        finally:
            conn.close()

        # Sonderlogik nur für backup_deleted
        if steps and steps[0].get("src") == "backup_deleted":
            steps[-1]["state"] = "FINISHED"
            steps[-1]["_force_finished"] = True

        return {"orderId": order_id, "steps": steps}


if __name__ == "__main__":
    ds = OrderStepsDataset("events.db")
    print("Anzahl Orders:", len(ds))

    sample = ds[0]
    print("OrderId:", sample["orderId"])
    print("Anzahl Steps:", len(sample["steps"]))
    print("Erster Step:", sample["steps"][0])
