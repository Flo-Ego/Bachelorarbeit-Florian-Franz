import pandas as pd
import json 
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]

eingabe = BASE_DIR / "data" / "csv" / "ftagile_cleaned.csv"
ausgabe = BASE_DIR / "data" / "csv" / "ftagile_parsed.csv"

eingabe = 'ftagile_cleaned.csv' 
ausgabe = 'ftagile_parsed.csv' 
parsed_rows = [] 

with open(eingabe, 'r', encoding='utf-8') as f: 
    for line in f: 
        line = line.strip("\n") 
        # 1) Ersten beiden Kommata finden 
        # Format: timestamp,topic,{json} 


        try: 
            first_comma = line.index(',') 
            second_comma = line.index(',', first_comma + 1) 
        except ValueError: # Zeile unvollständig oder kaputt → überspringen 
            continue 

    
        timestamp = line[:first_comma] 
        topic = line[first_comma+1 : second_comma] 
        payload_str = line[second_comma+1 :] # 2) JSON parsen (falls möglich) 
        try: 
            payload = json.loads(payload_str) 
        except json.JSONDecodeError: 
            payload = None 
        
        parsed_rows.append({ "timestamp": timestamp, "topic": topic, "payload_raw": payload_str, "payload": payload }) # 3) DataFrame bauen 
    
    df = pd.DataFrame(parsed_rows) # 4) Speichern 
    df.to_csv(ausgabe, index=False) 
    print(f"FERTIG! Parsed Datei gespeichert als {ausgabe}") 
    print(df.head())