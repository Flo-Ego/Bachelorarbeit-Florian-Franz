import json
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]

INPUT = BASE_DIR / "data" / "json" / "ftagile_without_duplicate_payloads.json"
OUTPUT = BASE_DIR / "data" / "json" / "orders" / "order_165327ea-b0f9-47e3-a706-2da912941eac.json"


TARGET_ORDER_ID = "165327ea-b0f9-47e3-a706-2da912941eac"


def extract_events_with_order(input_file, output_file, order_id):
    with open(input_file, "r", encoding="utf-8") as f:
        data = json.load(f)

    result = []

    for event in data:
        payload = event.get("payload_fixed_v3")

        if payload is None:
            continue

        # Fälle:
        # 1. payload_fixed_v3 ist ein Objekt
        # 2. payload_fixed_v3 ist eine Liste (z. B. bei ccu/order/completed)
        if isinstance(payload, dict):
            if payload.get("orderId") == order_id:
                result.append(event)

        elif isinstance(payload, list):
            for p in payload:
                if isinstance(p, dict) and p.get("orderId") == order_id:
                    result.append(event)
                    break  # Ein Treffer reicht für dieses Event

    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)

    print(f"FERTIG – {len(result)} Events mit orderId {order_id} gespeichert in {output_file}")


if __name__ == "__main__":
    extract_events_with_order(INPUT, OUTPUT, TARGET_ORDER_ID)
