import json
from collections import Counter
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]

FILE = BASE_DIR / "data" / "json" / "order_e60bf16c.json"



topics = []

with open(FILE, "r", encoding="utf-8") as f:
    data = json.load(f)

    # Falls Datei ein Objekt ist
    if isinstance(data, dict) and "topic" in data:
        topics.append(data["topic"])

    # Falls Datei eine Liste ist
    if isinstance(data, list):
        for entry in data:
            if isinstance(entry, dict) and "topic" in entry:
                topics.append(entry["topic"])

# Häufigkeit der Topics bestimmen
topic_counts = Counter(topics)

print("\nGefundene Topics:")
for topic, count in topic_counts.items():
    print(f"{topic}: {count}")

print(f"\nGesamtzahl unterschiedlicher Topics: {len(topic_counts)}")

