import json

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]

INPUT = BASE_DIR / "data" / "json" / "order_e60bf16c.json"
OUTPUT = BASE_DIR / "data" / "json" / "order_e60bf16c_filtert.json"


# Topics, die GELÖSCHT werden sollen
BLOCKLIST = {
    "ccu/order/response",
    "ccu/order/completed",
    "ccu/order/active"
}



def filter_topics(input_file, output_file):
    # ganze Datei laden (Liste von Events)
    with open(input_file, "r", encoding="utf-8") as f:
        data = json.load(f)

    # nur Events behalten, deren Topic NICHT in der Blockliste steht
    filtered = [event for event in data if event.get("topic") not in BLOCKLIST] # and not str(event.get("timestamp","")).startswith("2025-10-17T09") and not str(event.get("timestamp","")).startswith ("2025-10-24")]

    # zurückschreiben
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(filtered, f, indent=2, ensure_ascii=False)

    print(f"Fertig! {len(filtered)} Events gespeichert in: {output_file}")


if __name__ == "__main__":
    filter_topics(INPUT, OUTPUT)
