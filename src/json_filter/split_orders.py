import json
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]

# INPUT: deine große JSON mit allen Events
INPUT = BASE_DIR / "data" / "json" / "ftagile_fixed_with_topic_new.json"

# OUTPUT: Ordner für einzelne Order-Dateien
OUT_DIR = BASE_DIR / "data" / "json" / "orders"
OUT_DIR.mkdir(parents=True, exist_ok=True)

def iter_order_ids(events):
    """Sammelt orderIds aus payload_fixed_v3 (dict oder list)."""
    order_ids = set()
    for e in events:
        payload = e.get("payload_fixed_v3")
        if payload is None:
            continue

        if isinstance(payload, dict):
            oid = payload.get("orderId")
            if oid and oid != "0":
                order_ids.add(oid)

        elif isinstance(payload, list):
            for p in payload:
                if isinstance(p, dict):
                    oid = p.get("orderId")
                    if oid and oid != "0":
                        order_ids.add(oid)

    return sorted(order_ids)

def events_for_order(events, order_id):
    """Filtert alle Events, die zu einer orderId gehören."""
    result = []
    for e in events:
        payload = e.get("payload_fixed_v3")
        if payload is None:
            continue

        if isinstance(payload, dict):
            if payload.get("orderId") == order_id:
                result.append(e)

        elif isinstance(payload, list):
            for p in payload:
                if isinstance(p, dict) and p.get("orderId") == order_id:
                    result.append(e)
                    break

    return result

def main():
    with INPUT.open("r", encoding="utf-8") as f:
        events = json.load(f)

    order_ids = iter_order_ids(events)
    print(f"Gefundene orderIds: {len(order_ids)}")

    for oid in order_ids:
        filtered = events_for_order(events, oid)
        out_file = OUT_DIR / f"order_{oid}.json"

        with out_file.open("w", encoding="utf-8") as f:
            json.dump(filtered, f, indent=2, ensure_ascii=False)

        print(f"✓ {oid}: {len(filtered)} Events → {out_file.name}")

    print("Fertig.")

if __name__ == "__main__":
    main()
