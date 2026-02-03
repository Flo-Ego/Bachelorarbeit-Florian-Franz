import pandas as pd
import json
import re
import csv
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]

eingabe = BASE_DIR / "data" / "csv" / "mqtt_raw_merged.csv"
ausgabe = BASE_DIR / "data" / "csv" / "ftagile_parsed_clean_new.csv"



def clean_quotes(s):
    

    if not isinstance(s, str):
        return s

    txt = s.strip()
    txt = txt.rstrip(';')
    txt = re.sub(r'"+', '"', txt)
    txt = txt.replace('"{', '{').replace('}"', '}')
    txt = txt.replace('"[', '[').replace(']"', ']')
    txt = re.sub(r'([,{]\s*)([A-Za-z0-9_]+)(\s*:)', r'\1"\2"\3', txt)
    return txt



def try_parse_json(s):
    """Versucht cleanes JSON zu erzeugen."""
    if not isinstance(s, str):
        return None

    s = s.strip()

    # 2. äußere Quotes entfernen
    if s.startswith('"') and s.endswith('"'):
        s = s[1:-1]

    # 3. doppelte Anführungszeichen reparieren
    s = s.replace('""', '"')

    # 4. illegales Ende entfernen
    s = re.sub(r'[;,"]+$', '', s)

    try:
        return json.loads(s)
    except:
        return None


parsed_rows = []

with open(eingabe, 'r', encoding='utf-8') as f:

    reader = csv.reader(f)

    for row in reader:
        if len(row) < 3:
            continue

        ts = row[0]
        topic = row[1]
        payload_raw = row[2]

        payload_clean = clean_quotes(payload_raw)
        payload_json = try_parse_json(payload_clean)

        parsed_rows.append({
            "timestamp": ts,
            "topic": topic,
            "payload_raw_clean": payload_clean,
            "payload_json": payload_json
        })

df = pd.DataFrame(parsed_rows)
df.to_csv(ausgabe, index=False)

print("FERTIG → gespeichert:", ausgabe)
print(df.head())
