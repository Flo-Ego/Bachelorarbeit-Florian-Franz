import json
from collections import Counter
from pathlib import Path

# Projektwurzel bestimmen
BASE_DIR = Path(__file__).resolve().parents[2]
JSON_DIR = BASE_DIR / "data" / "json"

INPUT = JSON_DIR / "ftagile_filtered.json"

# rekursive Funktion, um ALLE workpieceId in einem Objekt zu finden
def find_workpiece_ids(obj, result):
    if isinstance(obj, dict):
        for key, value in obj.items():
            # Sobald ein Key "workpieceId" heißt → Wert speichern
            if key == "workpieceId":
                result.append(value)
            # Rekursion für alle Werte
            find_workpiece_ids(value, result)

    elif isinstance(obj, list):
        for item in obj:
            find_workpiece_ids(item, result)


def count_workpieces(json_file):
    # Datei laden
    with open(json_file, "r", encoding="utf-8") as f:
        data = json.load(f)

    # Ergebnisliste
    workpieces = []

    # komplette Datei durchsuchen
    for event in data:
        find_workpiece_ids(event, workpieces)

    # zählen
    counts = Counter(workpieces)

    # sortiert ausgeben
    print("\n=== Workpiece Counts ===")
    for wp, count in counts.most_common():
        print(f"{wp}: {count}")

    return counts


if __name__ == "__main__":
    count_workpieces(INPUT)
