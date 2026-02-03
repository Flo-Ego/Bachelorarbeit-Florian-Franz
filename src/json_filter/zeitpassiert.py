import json
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]

INPUT = BASE_DIR / "data" / "json" / "ftagile_without_duplicate_payloads.json"
OUTPUT =  BASE_DIR / "data" / "json" / "zeitbestimmte.json"

# Zeitfenster definieren
t_min = datetime.fromisoformat("2025-10-17T09:16:37")
t_max = datetime.fromisoformat("2025-10-17T09:23:39")

t_min2 = datetime.fromisoformat("2025-02-12T20:27:22")
t_max2 = datetime.fromisoformat("2025-02-12T20:40:06")
# rekursive Funktion zum Durchsuchen aller Schlüssel
def find_timestamps(obj):
    timestamps = []

    if isinstance(obj, dict):
        for key, value in obj.items():
            # relevante Schlüssel
            if key.lower() in ("timestamp"): #, "startedat", "stoppedat", "receivedat"):
                try:
                    timestamps.append(datetime.fromisoformat(value.replace("Z", "")))
                except:
                    pass
            # tiefer rein
            timestamps.extend(find_timestamps(value))

    elif isinstance(obj, list):
        for item in obj:
            timestamps.extend(find_timestamps(item))

    return timestamps


def filter_json(input_file, output_file):
    with open(input_file, "r", encoding="utf-8") as f:
        data = json.load(f)

    filtered = [] 
    for event in data:
        times = find_timestamps(event)

        # wenn irgendein Timestamp im Fenster liegt → übernehmen
        in_window_1 = any(t_min <= t <= t_max for t in times)
        in_window_2 = any(t_min2 <= t <= t_max2 for t in times)

        if in_window_1 or in_window_2:
            filtered.append(event)

    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(filtered, f, indent=2, ensure_ascii=False)

    print(f"FERTIG – {len(filtered)} passende Events gespeichert in {output_file}")


if __name__ == "__main__":
    filter_json(INPUT, OUTPUT)
