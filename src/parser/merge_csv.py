import csv
from pathlib import Path

# Basisordner mit allen Archiv-CSVs
BASE_DIR = Path("data/csv/Archiv")

# Ausgabe
OUTPUT_FILE = Path("mqtt_raw_merged.csv")

# Optional: Kamera-Topics überspringen
SKIP_CAM_TOPICS = False  # True, wenn du /cam direkt rauswerfen willst

def is_valid_mqtt_csv(header):
    """Prüft, ob CSV mindestens timestamp/topic/payload hat."""
    required = {"timestamp", "topic", "payload"}
    return header is not None and required.issubset(set(header))

def main():
    csv_files = sorted(BASE_DIR.rglob("*.csv"))
    if not csv_files:
        raise SystemExit(f"Keine CSVs gefunden unter: {BASE_DIR.resolve()}")

    print(f"Gefundene CSV-Dateien: {len(csv_files)}")
    print(f"Schreibe nach: {OUTPUT_FILE.resolve()}")

    with OUTPUT_FILE.open("w", newline="", encoding="utf-8") as fout:
        writer = csv.writer(fout)
        writer.writerow(["timestamp", "topic", "payload"])

        total_rows = 0
        used_files = 0
        skipped_files = 0

        for f in csv_files:
            with f.open("r", newline="", encoding="utf-8", errors="ignore") as fin:
                reader = csv.DictReader(fin)

                if not is_valid_mqtt_csv(reader.fieldnames):
                    skipped_files += 1
                    continue

                used_files += 1
                for row in reader:
                    ts = row.get("timestamp", "")
                    topic = row.get("topic", "")
                    payload = row.get("payload", "")

                    if SKIP_CAM_TOPICS and "/cam" in topic:
                        continue

                    writer.writerow([ts, topic, payload])
                    total_rows += 1

    print(f"Verwendete CSVs: {used_files}")
    print(f"Übersprungene CSVs (falsches Schema): {skipped_files}")
    print(f"Geschriebene Zeilen: {total_rows}")
    print("Fertig.")

if __name__ == "__main__":
    main()

