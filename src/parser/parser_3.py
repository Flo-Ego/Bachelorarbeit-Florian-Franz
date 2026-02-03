import pandas as pd
import json
import re
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]

eingabe = BASE_DIR / "data" / "csv" / "ftagile_parsed_clean_new.csv"
ausgabe = BASE_DIR / "data" / "json" / "ftagile_fixed_with_topic_new.json"



def clean_timestamp(ts):
    ts = str(ts).strip()
    ts = ts.strip('"')
    ts = ts.strip('"')   
    return ts

def convert_python_dict_string_to_json(s):
    """Konvertiert {'a': True} → {"a": true}"""
    if not isinstance(s, str) or not s.strip():
        return None

    txt = s.strip()

    # Single-Quotes → Double-Quotes
    txt = txt.replace("'", '"')

    # True/False → true/false
    txt = re.sub(r'\bTrue\b', 'true', txt)
    txt = re.sub(r'\bFalse\b', 'false', txt)

    # None → null
    txt = re.sub(r'\bNone\b', 'null', txt)

    try:
        return json.loads(txt)
    except Exception as e:
        print("Fehler beim Parsen:", e)
        print("Problematischer Inhalt:", txt)
        return None


df = pd.read_csv(eingabe)

result = []

for _, row in df.iterrows():
    payload_fixed = convert_python_dict_string_to_json(row["payload_json"])

    result.append({
        "timestamp_abruf": clean_timestamp(row["timestamp"]),
        "topic": row["topic"],
        "payload_fixed_v3": payload_fixed
    })

with open(ausgabe, "w", encoding="utf-8") as f:
    json.dump(result, f, indent=2, ensure_ascii=False)

print("FERTIG → gespeichert:", ausgabe)
