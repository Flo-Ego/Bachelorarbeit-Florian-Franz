from pathlib import Path
import json
import sqlite3

BASE_DIR = Path(__file__).resolve().parents[2]

# Pfade
ORDERS_DIR = BASE_DIR / "data" / "json" / "orders"   # <-- Ordner mit order_*.json
DB_FILE = BASE_DIR / "data" / "db" / "events.db"


def save_to_sqlite():
    # 1️⃣ alle order_*.json Dateien laden
    order_files = sorted(ORDERS_DIR.glob("order_*.json"))
    if not order_files:
        raise FileNotFoundError(f"Keine order_*.json gefunden in: {ORDERS_DIR}")

    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    cur.execute("PRAGMA foreign_keys = ON;")

    # 2️⃣ Dateien nacheinander importieren
    for input_file in order_files:
        with input_file.open(encoding="utf-8") as f:
            events = json.load(f)

        print(f"Importiere {input_file.name} ({len(events)} Events)")
    # 4️⃣ Events speichern
        for e in events:

            ts = e.get("timestamp_abruf")
            topic = e.get("topic")
            payload = e.get("payload_fixed_v3")


            # 1) Event speichern
            cur.execute("""
                INSERT INTO events(timestamp_abruf, topic)
                VALUES (?, ?)
            """, (ts, topic))
            event_id = cur.lastrowid

            # ---------------------------------------------------------------------
            # ORDER ACTIVE
            # ---------------------------------------------------------------------
            if topic.startswith("ccu/order/") and isinstance(payload, list):

                for orderObj in payload:

                    orderId = orderObj.get("orderId")

                    # Order-Stammdaten speichern
                    cur.execute("""
                            INSERT INTO orders(orderId, orderType, colorType, timestamp, startedAt)
                            VALUES (?, ?, ?, ?, ?)
                            ON CONFLICT(orderId) DO UPDATE SET
                                orderType = COALESCE(orders.orderType, excluded.orderType),
                                colorType = COALESCE(orders.colorType, excluded.colorType),
                                timestamp = COALESCE(orders.timestamp, excluded.timestamp),
                                startedAt = COALESCE(orders.startedAt, excluded.startedAt)
                        """, (
                            orderId,
                            orderObj.get("orderType"),
                            orderObj.get("type"),
                            orderObj.get("timestamp"),
                            orderObj.get("startedAt"),
                        ))


                    # Production Steps speichern
                    for idx, step in enumerate(orderObj.get("productionSteps", [])):
                        cur.execute("""
                            INSERT INTO production_steps(
                                orderId, stepId, step_index, type, command,
                                moduleType, state, dependentActionId, serialNumber,
                                startedAt, stoppedAt, source, target, event_id
                            )
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """, (
                            orderId,
                            step.get("id"),
                            idx,
                            step.get("type"),
                            step.get("command"),
                            step.get("moduleType"),
                            step.get("state"),
                            step.get("dependentActionId"),
                            step.get("serialNumber"),
                            step.get("startedAt"),
                            step.get("stoppedAt"),
                            step.get("source"),
                            step.get("target"),
                            event_id
                        ))

            # ---------------------------------------------------------------------
            # ORDER UPDATE / MODULE / fts topology
            # ---------------------------------------------------------------------
            elif isinstance(payload, dict) and ("/order" in topic or topic.startswith("fts/")):
                orderId = payload.get("orderId")
                # Wenn orderId vorhanden: sicherstellen, dass die Order-Row existiert (verhindert FK-Fehler)
                if orderId:
                    cur.execute("INSERT OR IGNORE INTO orders(orderId) VALUES (?)", (orderId,))

                # Insert order update meta
                # Verwende order_updates Tabelle (achte auf deine Spalten: id AUTOINC, orderId, orderUpdateId, timestamp, serialNumber, source_topic, raw, event_id)
                cur.execute("""
                    INSERT INTO order_update(orderUpdateId, orderId, timestamp, serialNumber, event_id)
                    VALUES (?, ?, ?, ?, ?)
                """, (
                    payload.get("orderUpdateId"),
                    orderId,
                    payload.get("timestamp"),
                    payload.get("serialNumber"),
                    event_id
                ))

                order_update_self_id = cur.lastrowid

                # nodes -> topology_nodes
                for node in payload.get("nodes", []):
                    cur.execute("""
                        INSERT OR REPLACE INTO topology_nodes(
                            id, linkedEdges, actionId, actionType, orderId
                        ) VALUES (?, ?, ?, ?, ?)
                    """, (
                        node.get("id"),
                        json.dumps(node.get("linkedEdges") or []),
                        node.get("action", {}).get("id"),
                        node.get("action", {}).get("type"),
                        order_update_self_id
                    ))


                # edges -> topology_edges
                for edge in payload.get("edges", []):
                    cur.execute("""
                        INSERT OR REPLACE INTO topology_edges(
                            id, linkedNodes, length, orderId
                        ) VALUES (?, ?, ?, ?)
                    """, (
                        edge.get("id"),
                        json.dumps(edge.get("linkedNodes") or []),
                        edge.get("length"),
                        order_update_self_id
                    ))

                # action inside module message -> module_actions
                a = payload.get("action") or payload.get("action", {})
                if isinstance(a, dict) and a.get("id"):
                    cur.execute("""
                        INSERT OR REPLACE INTO module_actions(actionId, command, metadata, orderUpdateID)
                        VALUES (?, ?, ?, ?)
                    """, (
                        a.get("id"),
                        a.get("command") or a.get("type") or None,
                        json.dumps(a.get("metadata") or {}, ensure_ascii=False),
                        order_update_self_id
                    ))

            # 4) state-messages -> module_states (+ actionState entries)
            elif isinstance(payload, dict) and topic.endswith("/state"):
                # wenn orderId vorhanden: sicherstellen, dass order existiert
                orderId = payload.get("orderId")
                if orderId:
                    cur.execute("INSERT OR IGNORE INTO orders(orderId) VALUES (?)", (orderId,))

                # Module state speichern (raw)
                # Achte auf vorhandene Felder: headerId, serialNumber, timestamp, actionState, errors, orderUpdateId
                cur.execute("""
                    INSERT INTO module_states(
                        headerId, loadType, timestamp, orderId, orderUpdateId, serialNumber,
                        error, paused, event_id, metadata
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?,  ?)
                """, (
                    payload.get("headerId"),
                    # loadType can be inside loads array — take first.loadType when present
                    (payload.get("loads") and payload.get("loads")[0].get("loadType")) if payload.get("loads") else None,
                    payload.get("timestamp"),
                    orderId,
                    payload.get("orderUpdateId"),
                    payload.get("serialNumber"),
                    json.dumps(payload.get("errors") or [], ensure_ascii=False),
                    json.dumps(payload.get("paused")) if "paused" in payload else None,
                    event_id,
                    json.dumps(payload.get("metadata") or {}, ensure_ascii=False)
                ))

                self_id = cur.lastrowid
                # falls actionState vorhanden -> separate Tabelle actionState (falls definiert)
                action = payload.get("actionState") or payload.get("actionStates")  # NodeRed kann array haben
                if isinstance(action, dict) and action.get("id"):
                    cur.execute("""
                        INSERT OR REPLACE INTO actionState(id, command, state, headerID)
                        VALUES (?, ?, ?, ?)
                    """, (
                        action.get("id"),
                        action.get("command"),
                        action.get("state"),
                        self_id
                    ))
                elif isinstance(action, list):
                    for act in action:
                        if act.get("id"):
                            cur.execute("""
                                INSERT OR REPLACE INTO actionState(id, command, state, headerID)
                                VALUES (?, ?, ?, ?)
                            """, (act.get("id"), act.get("command"), act.get("state"), act.get("headerID")))


            elif isinstance(payload, dict) and topic.startswith("fts/") and topic.endswith("/state"):

            # ---------------------------
            # 1) Order ggf. anlegen
            # ---------------------------
                orderId = payload.get("orderId")
                if orderId:
                    cur.execute("INSERT OR IGNORE INTO orders(orderId) VALUES (?)", (orderId,))

                # ---------------------------
                # 2) module_states speichern
                # ---------------------------
                cur.execute("""
                    INSERT INTO module_states(
                        headerId,
                        loadType,
                        timestamp,
                        orderId,
                        orderUpdateId,
                        serialNumber,
                        error,
                        paused,
                        metadata,
                        event_id
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    payload.get("headerId"),
                    (payload.get("load") and payload["load"][0].get("loadType")) if payload.get("load") else None,
                    payload.get("timestamp"),
                    orderId,
                    payload.get("orderUpdateId"),
                    payload.get("serialNumber"),
                    json.dumps(payload.get("errors") or [], ensure_ascii=False),
                    json.dumps(payload.get("paused")) if "paused" in payload else None,
                    json.dumps({
                        "batteryState": payload.get("batteryState"),
                        "driving": payload.get("driving"),
                        "edgeStates": payload.get("edgeStates"),
                        "lastNodeId": payload.get("lastNodeId"),
                        "waitingForLoadHandling": payload.get("waitingForLoadHandling"),
                        "lastCode": payload.get("lastCode"),
                        "load": payload.get("load"),
                    }, ensure_ascii=False),
                    event_id
                ))

                module_state_id = cur.lastrowid

                # ---------------------------
                # 3) actionState speichern
                # ---------------------------

                # Einzelnes actionState-Objekt
                if isinstance(payload.get("actionState"), dict):
                    a = payload["actionState"]
                    if a.get("id"):
                        cur.execute("""
                            INSERT OR REPLACE INTO actionState(id, command, state, headerID)
                            VALUES (?, ?, ?, ?)
                        """, (
                            a.get("id"),
                            a.get("command"),
                            a.get("state"),
                            module_state_id
                        ))

                # Mehrere actionStates
                if isinstance(payload.get("actionStates"), list):
                    for a in payload["actionStates"]:
                        if a.get("id"):
                            cur.execute("""
                                INSERT OR REPLACE INTO actionState(id, command, state, headerID)
                                VALUES (?, ?, ?, ?)
                            """, (
                                a.get("id"),
                                a.get("command"),
                                a.get("state"),
                                module_state_id
                            ))


            # andere topics: optional behandeln (z.B. NodeRed/state that contains actionStates array)
            else:
                # einfache fallback: falls payload hat orderId -> ensure order exists
                if isinstance(payload, dict) and payload.get("orderId"):
                    cur.execute("INSERT OR IGNORE INTO orders(orderId) VALUES (?)", (payload.get("orderId"),))

    conn.commit()
    conn.close()
    print("Import abgeschlossen.")

if __name__ == "__main__":
   save_to_sqlite()
