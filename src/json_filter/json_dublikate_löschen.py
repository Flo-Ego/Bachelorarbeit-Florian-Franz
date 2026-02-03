import json
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]

INPUT = BASE_DIR / "data" / "json" / "ftagile_fixed_with_topic.json"
OUTPUT = BASE_DIR / "data" / "json" / "ftagile_without_duplicate_payloads.json"

def remove_payload_duplicates(path_in, path_out):
    with open(path_in, "r", encoding="utf-8") as f:
        data = json.load(f)

    seen = set()
    cleaned = []

    for entry in data:
        payload = entry.get("payload_fixed_v3")

        # Falls kein payload_fixed_v3 existiert: behalten
        if payload is None:
            cleaned.append(entry)
            continue

        # JSON zu String → hashbar
        payload_str = json.dumps(payload, sort_keys=True)

        if payload_str not in seen:
            seen.add(payload_str)
            cleaned.append(entry)
        else:
            # duplicate → wird gelöscht
            pass

    with open(path_out, "w", encoding="utf-8") as f:
        json.dump(cleaned, f, indent=2, ensure_ascii=False)

    print(f"Fertig. Original: {len(data)}, ohne Duplikate: {len(cleaned)}")


if __name__ == "__main__":
    remove_payload_duplicates(INPUT, OUTPUT)
